// cuts.cpp: see cuts.h.
#include "cuts.h"

#include <algorithm>
#include <cmath>

namespace pair {

std::pair<size_t, size_t> range(size_t rest, size_t most) { return {most / 2, std::min(most, rest - most / 4)}; }

Quiet quietest(const float *pcm, size_t from, size_t to, size_t pause) {
    constexpr size_t STEP = RATE / 100;
    const size_t steps = (to - from) / STEP, wide = pause / STEP;
    std::vector<double> sum(steps + 1), square(steps + 1);
    for (size_t k = 0; k < steps; k++) {
        double a = 0, b = 0;
        for (size_t i = 0; i < STEP; i++) { const double v = pcm[from + k * STEP + i]; a += v, b += v * v; }
        sum[k + 1] = sum[k] + a, square[k + 1] = square[k] + b;
    }
    const double n = static_cast<double>(wide * STEP);
    Quiet best;
    for (size_t k = 0; k + wide <= steps; k++) {
        const double a = (sum[k + wide] - sum[k]) / n, power = std::max(0., (square[k + wide] - square[k]) / n - a * a);
        if (!k || power < best.power) best = {from + (k + wide / 2) * STEP, power};
    }
    return best;
}

Cut cut(const float *pcm, size_t from, size_t to, size_t pause, const std::vector<std::pair<size_t, size_t>> &ends) {
    const Quiet still = quietest(pcm, from, to, pause);
    const double mean = quietest(pcm, from, to, (to - from) / RATE * RATE).power;  // the whole range, but for a part of a second
    Quiet best;
    bool found = false;
    for (auto [a, b] : ends) {
        a = std::max(a, from), b = std::min(b, to);
        if (b < a + pause) continue;
        const Quiet here = quietest(pcm, a, b, pause);
        if (here.power * here.power <= still.power * mean && (!found || here.power < best.power)) best = here, found = true;
    }
    return found ? Cut{best.middle, true} : Cut{still.middle, false};
}

}  // namespace pair
