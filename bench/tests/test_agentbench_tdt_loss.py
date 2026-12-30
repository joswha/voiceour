"""Check the sparse loss against all legal paths, including zero-duration labels and empty speech."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

TOOLS = Path(__file__).resolve().parents[1] / 'agentbench'
sys.path.insert(0, str(TOOLS))
torch = pytest.importorskip('torch')
import tdt_loss  # noqa: E402


@pytest.fixture(scope='module')
def solve(tmp_path_factory):
    lib = tmp_path_factory.mktemp('tdt') / 'posterior.so'
    subprocess.run(['c++', '-std=c++17', '-O3', '-ffp-contract=off', '-fPIC', '-shared', '-Wall', '-Wextra', '-Werror',
                    TOOLS / 'tdt_posterior.cpp', '-o', lib], check=True)
    return tdt_loss.Kernel(lib)


@pytest.fixture
def model():
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(20261230)
        net = SimpleNamespace(config=SimpleNamespace(blank_token_id=3), decoder=torch.nn.Embedding(4, 8),
                              joint=SimpleNamespace(head=torch.nn.Linear(8, 9)))
        return net, torch.randn(3, 4, 8, requires_grad=True)


def exhaustive(net, enc, labels):
    """Autograd through a sum of path probabilities, not through the posterior kernel."""
    blank = net.config.blank_token_id
    history = net.decoder(torch.tensor([blank, *labels]))
    logits = net.joint.head(torch.relu(enc[:, None] + history)).double()
    token = logits[..., :blank + 1].softmax(-1)
    jump = logits[..., blank + 1:].softmax(-1)

    def paths(frame, step):
        for emit in (False, True):
            if emit and step == len(labels):
                continue
            symbol = labels[step] if emit else blank
            for duration in range(0 if emit else 1, 5):
                prob = token[frame, step, symbol] * jump[frame, step, duration]
                end = frame + duration
                if end < len(enc):
                    for tail in paths(end, step + int(emit)):
                        yield prob * tail
                elif end == len(enc) and not emit and step == len(labels):
                    yield prob

    return -sum(paths(0, 0)).log()


@pytest.mark.parametrize('mixed,drop,atol', [(False, 0., 2e-6), (True, .001, 1e-3)])
def test_unequal_clips_with_repeats_and_silence(solve, model, mixed, drop, atol):
    net, enc = model
    frames, targets = [1, 3, 4], [[1, 1], [1, 0], []]
    expected = sum(exhaustive(net, x[:n], y) for x, n, y in zip(enc, frames, targets, strict=True))
    values = [enc, net.decoder.weight, *net.joint.head.parameters()]
    truth = torch.autograd.grad(expected, values)
    with ThreadPoolExecutor(2) as pool:
        loss, surrogate, stats = tdt_loss.likelihood(net, enc, frames, targets, solve, pool, drop, mixed=mixed)
    assert loss == pytest.approx(expected.item(), rel=1e-5)
    assert stats['lost'] <= drop
    for got, want in zip(torch.autograd.grad(surrogate, values), truth, strict=True):
        torch.testing.assert_close(got, want, rtol=atol, atol=atol)


def test_refuses_overflow_instead_of_skipping_a_training_example(solve, model):
    net, enc = model
    with torch.no_grad():
        enc[0, 0, 0] = 100_000
    with pytest.raises(FloatingPointError):
        tdt_loss.likelihood(net, enc, [1, 1, 1], [[], [0], [1, 1]], solve)


def test_gradient_products_preserve_small_derivatives_and_forward_values():
    with torch.random.fork_rng(devices=[]):
        torch.manual_seed(12)
        layer = torch.nn.Linear(8, 16, bias=False)
        x = torch.randn(4, 3, 8).transpose(0, 1).requires_grad_()
    before = layer(x)
    # A direct FP16 cast would erase this entire gradient.
    incoming = torch.full_like(before, 2 ** -27)
    want = torch.autograd.grad(before, (x, layer.weight), incoming)
    after = tdt_loss.GradientLinear(layer)(x)
    torch.testing.assert_close(after, before, atol=0, rtol=0)
    actual = torch.autograd.grad(after, (x, layer.weight), incoming)
    for a, b in zip(actual, want, strict=True):
        assert (a - b).norm() < .001 * b.norm()


def test_gradient_overflow_stops_the_update():
    layer = torch.nn.Linear(8, 16, bias=False)
    y = tdt_loss.GradientLinear(layer)(torch.ones(2, 8))
    y.backward(torch.full_like(y, 100.))
    with pytest.raises(RuntimeError, match='non-finite'):
        torch.nn.utils.clip_grad_norm_(layer.parameters(), 1., error_if_nonfinite=True)
