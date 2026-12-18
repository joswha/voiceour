"""Build the technical spellings catalog from pinned public snapshots, independent of every benchmark.

Offline by default: it replays benchmarks/data/agentbench/w1/catalog/cache. --download fetches missing
snapshots anonymously and checks their bytes. A source asserts display names ("name") or the lower-case
identifiers of a registry or command set ("id"). Every exact form is kept: a consumer weighs case
variants and ordinary words itself, with sources.tsv. Licence texts stay beside the data in notices/.
"""

import argparse
import hashlib
import io
import json
import re
import tarfile
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from typing import NamedTuple

from lexicon import BASE, FILES
from native import DATA

ROOT = DATA / "w1/catalog"
TERMS_SHA256 = "3456464c469680a39651d5187de9b1c73e94e06d99d45ec8eff3808199ac6b25"
NOTICE = re.compile(r"(?i)(licen[cs]e|copying|notices?|unlicense|readme|disclaimer)[^/]*")
QUALIFIER = re.compile(r"\s*[(\[]([^()\[\]]*)[)\]]$")  # "Kublr (member)", "FLUX.2 [pro]", "Vision Transformer (ViT)"
ABBREVIATION = re.compile(r"(?=(?:[^A-Z]*[A-Z]){2}|\D*\d)\S+")
WORD = r"[\wÀ-ɏ.+#&@/'!:*-]+"  # ASCII and accented Latin: other scripts are not spellings an English request uses
TERM = re.compile(rf"(?=.*[A-Za-z]){WORD}(?: {WORD}){{0,3}}", re.ASCII)
Extract = Callable[[str, str], Iterable[str]]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def rx(pattern: str) -> Extract:
    return lambda path, text: re.findall(pattern, text, re.M)


def fields(*keys: str) -> Extract:
    def walk(node, wanted=False):
        if isinstance(node, str) and wanted:
            yield node
        listed = isinstance(node, list)
        for key, child in node.items() if isinstance(node, dict) else enumerate(node if listed else ()):
            yield from walk(child, wanted and listed or key in keys)

    return lambda path, text: walk(json.loads(text))


def stem(path: str, text: str) -> list[str]:
    return [re.sub(r"(@[\d.]+)?(\.\w+)?$", "", path.rsplit("/", 1)[-1])]


def cspell(path: str, text: str) -> list[str]:
    words = (line.partition("#")[0].strip() for line in text.splitlines())
    return [word for word in words if not re.search(r"^[*+!~]|[*+]$", word)]  # compound affixes are not words


def linguist(path: str, text: str) -> Iterator[str]:
    yield from re.findall(r"^([^\s#].*):$", text, re.M)
    for block in re.findall(r"^  filenames:\n((?:  - .*\n)+)", text, re.M):
        yield from re.findall(r"- (.+)", block)


# The project a list item or table row leads with, after any badges; not a link to another list.
LINKS = rx(r"^\s*(?:[-*+]\s+|\|\s*)(?:\[!\[.*?\)\s+)*\**\[(?!(?i:awesome[ -]))([^\]\[]+)\]\(https?:")
ITEM = rx(r"- item:\s*\n\s+name: (.+)$")
TITLES = r"docs/source/en/_toctree\.yml"


class Source(NamedTuple):
    id: str
    license: str
    credit: str
    files: dict[str, str]  # pinned URL -> SHA-256 of its bytes
    members: str  # full-match regex: paths below an archive's top directory, or a plain file's name
    extract: Extract
    kind: str = "name"


def hub(commit, pin, repo, license, credit=None, members=r"(?i)readme\.md", extract=LINKS, kind="name") -> Source:
    url = f"https://codeload.github.com/{repo}/tar.gz/{commit}"
    return Source(repo, license, credit or f"{repo.split('/')[0]} and contributors", {url: pin}, members, extract, kind)


CSPELL = {f"{BASE}/{'' if name == 'LICENSE' else 'src/'}{name}": pin for name, pin in FILES.items()}
SELFHST = "https://raw.githubusercontent.com/selfhst/icons/16e26c975c6c7f7ef8ac225272d755de9cac0238"
SOURCES = [
    Source("streetsidesoftware/cspell-dicts", "MIT", "Street Side Software", CSPELL, r".*\.txt", cspell),
    Source("selfhst/icons", "CC-BY-4.0", "selfh.st icons contributors",
           {f"{SELFHST}/index.json": "e35bbc08c65b589a25da5c5099927956b858f3c48b04ecc2ed4baf9e1b24982c",
            f"{SELFHST}/LICENSE": "7e7170e3cebf88a9f60c7b8421418323c09304da1af4d5e90f4da1dc1c8a2661"},
           r"index\.json", fields("Name")),
    hub("f2d2ed1f1615f6a07958b923cad9454c6961e352", "e5be18f4a5ceafcc55794216ec913e624684961ecb97649c8ef2f365234724cb",
        "simple-icons/simple-icons", "CC0-1.0", "Simple Icons Collaborators", r"data/simple-icons\.json",
        fields("title", "aka")),
    hub("875d71c5a8e4aa90a33f8b3ea15b8945de9cc183", "34085dfee5d0826d890f74dd3c55e4c7b36db8c3cab2e89bfb39a3ec43ba8a0c",
        "gilbarbara/logos", "CC0-1.0", "Gil Barbara", r"logos\.json", fields("name")),
    hub("ebda35ed17a8c60935e25f0a9845507b1417e479", "c49e31c1b6f1c99a3b3ccb3a693cd2e5dd551f62126a1671120df8e142db8bb3",
        "github-linguist/linguist", "MIT", "GitHub, Inc.", r"lib/linguist/languages\.yml", linguist),
    hub("6907daa55b9e768133bfa610ad317ba04f3965bf", "228fb1a83ecc9cf11952ec1d2f5dda77b968acd2ebe34b9d948471bd49ea6d8b",
        "Homebrew/homebrew-cask", "BSD-2-Clause", "Homebrew contributors", r"Casks/(?!font/).+\.rb",
        rx(r'^  name "(.+)"$')),
    hub("90d400599dad014562357e64d6543dd457c1dbb3", "b4fefd30af214f4734e9c5cb04a6ebb453c077b2ebfb39485b07eaf07896ff35",
        "Homebrew/homebrew-core", "BSD-2-Clause", "Homebrew contributors", r"Formula/.+\.rb|Aliases/.+", stem, "id"),
    hub("f2260533e15e3854ecd524967b1bb43692e96dc6", "99721e53bbd19e888271166582087e15164f0d4c3d1d51b320d2fc84927a84a9",
        "tldr-pages/tldr", "CC-BY-4.0", "tldr-pages team and contributors", r"pages/[^/]+/[^/]+\.md",
        rx(r"\A# (.+)$"), "id"),
    # landscape.yml is Apache-2.0 or CC-BY-4.0; the Crunchbase data of the generated landscapes is not read.
    hub("d90a116a2263315b11e11f950784360db12c30fe", "db2c60691dd2a596f70dcbc6cc0fca01b7f2bc5f22e0e5cb1d7624fa4d73ef83",
        "cncf/landscape", "Apache-2.0", "CNCF landscape contributors", r"landscape\.yml", ITEM),
    hub("4533759ef6bfa450d462fed52c7af57808764bf3", "0f9cc2f410a41cb8e749779364ed20da5d8f210fb29fc5d8fc1dcf9f6b8da556",
        "lfai/lfai-landscape", "Apache-2.0", "LF AI & Data landscape contributors", r"landscape\.yml", ITEM),
    hub("07122e803db64232ec677bddf7824d45dbe30f7e", "83a5f95cc2981f960a56d3da97af1e5168182bd9a0ab1214049628b6ae3ad131",
        "sst/models.dev", "MIT", "models.dev", r"providers/.+\.toml", rx(r'^name = "(?:[^":]+: )?(.+)"$')),
    hub("8f120ea5d311013b272496f5d0bc1b97723f8fcc", "ce054256f71e5a9bbf14ec66f7c09ab583179aff102598e3fb20b3b16d0d5721",
        "huggingface/transformers", "Apache-2.0", "The Hugging Face team", TITLES,
        rx(r"- local: model_doc/\S+\n\s+title: (.+)$")),
    hub("3a37ebf233d96432fbc3b56217059329255f3b06", "322a410e245cc905c1b8d95f1226ea411989575bf000f267cca2d20198b8f221",
        "huggingface/diffusers", "Apache-2.0", "The Hugging Face team", TITLES,
        rx(r"- local: api/pipelines/\S+\n\s+title: (.+)$")),
    hub("119f99b38d5b03b6cae32f3f6f723b715bfcc855", "e89ebcdb306b1a5eb8047df0dd0ee14acacbf726fc949cea825d6de31f3d32d9",
        "huggingface/huggingface.js", "MIT", "Hugging Face", r"packages/tasks/src/[^/]+\.ts",
        rx(r'prettyLabel: "(.+?)"')),
    hub("bdae84a86650e3cd13cbfb33f84a7f2e7780baf7", "a51681d0157b76b8a3ee5a3c603695a2bd5b149003d4b9332314370bd01de5c6",
        "home-assistant/core", "Apache-2.0", "Home Assistant contributors",
        r"homeassistant/generated/integrations\.json", fields("name")),
    hub("4c803bf945eb4dadf6b39e3b417e895027de9fcb", "93862227e4e5905e5f26474263a05eccc52437226e3e6153a25d5bcc6b3e25cd",
        "mdn/browser-compat-data", "CC0-1.0", "MDN contributors", r"(api|javascript/builtins|http/headers)/[^/]+\.json",
        stem),
    hub("6ffcdaf4da016a7d0b442f39bbce3f50ddffbc8a", "2522c529bef44dee22ed94554e3524b40607d077f3a2ff0999af4e55c4bfed63",
        "github/explore", "CC-BY-4.0", "GitHub Explore content authors", r"topics/[^/]+/index\.md",
        rx(r"^display_name: (.+)$")),
    hub("b866c04bb0cf4477486309c62aacec6929de78f9", "447627d65a9eb0db969cdbff6880739cd72ef894a58ad1c8581971bb0f79fbae",
        "sapegin/textlint-rule-terminology", "MIT", "Artem Sapegin and contributors", r"terms\.jsonc",
        rx(r'^\s*(?:\[".*", )?"([^"$]+)"\]?,')),
    hub("ec1d265d724fc54803b90b88a7b62cfc08a2163e", "b9c1909afbe3be28a1b3e501e57f51645566263f3f6bcce0bc87041e784ebb30",
        "errata-ai/Google", "MIT", "Joseph Kato", r"Google/Acronyms\.yml", rx(r"^  - ([A-Z]+)$")),
    hub("f2af461e0d43c89e5999f8c9c4fc3671fe8b0f90", "6c06c3048cdcf71ea8208e0b425e43c7eb84f3c6d6c5c7565d5760ef6700dfc8",
        "vinta/awesome-python", "CC-BY-4.0"),
    hub("4faeab423b9b3b33bcf4af4c1f06f3cb9b5dbd5f", "34c18a648bc5d1de9e50c90aa556d09b7c23557817c2c1d35de680eb81483ab5",
        "avelino/awesome-go", "MIT"),
    hub("b8e1c0c3879544e32dca7d381d8275ceff267e46", "9cb6fbf9927842558adb760ae148c22bd25f591dbfffd622263508d32dbce0e6",
        "sindresorhus/awesome-nodejs", "CC0-1.0"),
    hub("697746ad7b792d498772ca14a1919dde9c6216fe", "0221246e05da110f39c9ddd878d0ea7bbbc9174fa02b3e8edacd07aeab085090",
        "sorrycc/awesome-javascript", "CC0-1.0"),
    hub("8866195a044378790385b7dbcd3a776f9f5ca999", "6188469108c00850b5490afdc44b529db094f3ce29d5024d38cf02c44cec2c6f",
        "fffaraz/awesome-cpp", "MIT"),
    hub("dfff3b828881f991142d7b0eb7e574fcc51d7f71", "c3ffa3bf00cd96cf459c1d5b060025dcacb51a75c23a96e740f0cbcb9dd59963",
        "quozd/awesome-dotnet", "CC0-1.0"),
    hub("2a84423c910d7329ac36be2613a889368df0d5ad", "865282c603f6cda3ca8f27fa8ead66bd3d5135f5ed67d1beca579f9fcc6c94af",
        "ziadoz/awesome-php", "WTFPL"),
    hub("c18cbf89da283178c038b39f7eb402e0b144b9ec", "00b177d02b86b3483ea0d5d49e9eb45e60496ed03d85eec72e23f1eddb478114",
        "matteocrippa/awesome-swift", "CC0-1.0"),
    hub("630ca87d5f93373c8098d42c8dc780e79eb44d12", "d3b44ac6cfc53bae0036e77af92590889f319be491206b25fa6b1fd242896f2b",
        "vsouza/awesome-ios", "MIT"),
    hub("1f85964177eefd08469005b0c47d09c7c729cfd6", "38f5938be875eec8b60ae5d4c0a15df51cdffc4a74e50bb279bcd76092b1d754",
        "agarrharr/awesome-cli-apps", "CC0-1.0"),
    hub("cb355ae98ca6edc2d84de7e6376c7895066a65cb", "df265077fbff39a5270d99e7d8902d616e2b8cd35997ff64c049f902d7f0b30e",
        "alebcay/awesome-shell", "CC0-1.0"),
    hub("9ef9c448a18f3d55da306863d3014b244e64f4c7", "2769fb6ae67f249138600bfac5e813ad4e86ad690bc698705cb6b1ea7b9e8953",
        "analysis-tools-dev/static-analysis", "MIT"),
    # Its LICENSE is CC0-1.0 and its README asks for CC-BY-4.0 credit: the stricter of the two is recorded.
    hub("8d75f933319e84b98bee25c0b1ce6ea36f1af51d", "6fe8525ca0c0ec4c5bbc9dbb37f1a111f73b08de0b4981fb775e150eedbb4ca0",
        "jaywcjlove/awesome-mac", "CC-BY-4.0"),
    hub("e5da4a8f76374f0a6c8a560d87c9c15378bd6b93", "1a2f62e322aaa29c4cf49682a2c9b2da3398c80f4f3bc15571df6c0674656a56",
        "serhii-londar/open-source-mac-os-apps", "CC0-1.0"),
    hub("d82162ab61df94cf7f2d7c8e75eb75e9463235c6", "22ceec2d565998ae77e894330bdd2845d5d2c6e057e093b6ff4fccbd4a1d78b6",
        "luong-komorebi/Awesome-Linux-Software", "CC-BY-4.0"),
    hub("80899cb28ad724e48f9e8d0bd090ae89a28081d7", "5cf0a53e77fa1520c4df2ccc86f560e0a504dc4451e67491b0f71a684a06b848",
        "EthicalML/awesome-production-machine-learning", "MIT"),
    hub("2c63ae9107415f923d0463f92b5dd62ab34ab5ac", "95d898fe860e626230cdcb221a5e05dab967e4950110f501fe5b8d11568789ad",
        "tensorchord/Awesome-LLMOps", "CC0-1.0"),
    hub("9dc6262906b684f3c94c39e2d43e8d903fcc4fba", "e399bdabf9007ad6e7a92a8f89586c7c07f5c50ef19849940ebf4ae2f6b5ec74",
        "kyrolabs/awesome-langchain", "CC0-1.0"),
    hub("d6ef722cfc6b9da8c2011706415a7527ccba4ceb", "228cca526b3c733e35e1db65ee31d7973a41a6725d5c5f3d8a3dfc4155169cff",
        "steven2358/awesome-generative-ai", "CC0-1.0"),
    hub("538eed00fcb05634fd81a68e24397c620fdcd3e8", "c81307947f8ca76fbc2ffed0535f8869f815d6ef5169311ee92ab4d7b48acd44",
        "Hannibal046/Awesome-LLM", "CC0-1.0"),
    hub("23401f1ad4a982307c22eb75a215a935ae844947", "d058dd615e883618f2f34ca2f4e5428ef823ae6f996e20535151f35db06807eb",
        "mfornos/awesome-microservices", "CC0-1.0"),
    hub("51b613c02b8801d23c0d2b8d9dc7b40d15c1b16e", "72a37ee549c2b1bdf9dd9a0b04a0c8a9504873c32844c21ac22aa44c41f15a49",
        "sbilly/awesome-security", "MIT"),
    hub("cf91cac12b21903949f054107a6c7b559765764d", "221cabf7ca29080d687ed10727909f2ef4b5aaa620bc809720db5a77261fc1e0",
        "dhamaniasad/awesome-postgres", "CC0-1.0"),
    hub("7c8f75b824b27f40da545f008cd7026014bd22c4", "fb30b14ac35f929ddf791938d742e4e136b4b3820aec93e50af08afb26d808f2",
        "igorbarinov/awesome-data-engineering", "CC0-1.0"),
    hub("c3e942edb424cc589efcd12b9aefa1e9e2de4814", "e7519eed5dd87d3c8eeff097dae500d7e1e8e6a41d13bdb6f1b633b37747ffbf",
        "veggiemonk/awesome-docker", "Apache-2.0"),
]


def fetch(url: str, pin: str, download: bool) -> bytes:
    path = ROOT / "cache" / re.sub(r"[^\w.@-]+", "_", url.partition("//")[2])
    if not path.exists():
        if not download:
            raise FileNotFoundError(f"missing {path}; use --download to acquire the pinned public snapshot")
        with urllib.request.urlopen(url, timeout=300) as response:  # anonymous: urllib sends no stored credentials
            body = response.read()
        if sha(body) != pin:
            raise ValueError(f"download mismatch: {url}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(body)
    body = path.read_bytes()
    if sha(body) != pin:
        raise ValueError(f"cached snapshot mismatch: {path}")
    return body


def entries(url: str, body: bytes, wanted: Callable[[str], object]) -> Iterator[tuple[str, bytes]]:
    """A plain file under its own name; an archive as the wanted files and links below its top directory."""
    if "tar.gz" not in url:
        name = url.rsplit("/", 1)[-1]
        if wanted(name):
            yield name, body
        return
    with tarfile.open(fileobj=io.BytesIO(body)) as archive:
        for member in archive:
            path = member.name.partition("/")[2]
            if (member.isfile() or member.issym()) and wanted(path):
                yield path, archive.extractfile(member).read() if member.isfile() else b""


def spellings(raw: str) -> list[str]:
    """The exact forms an entry supports: its name without trailing qualifiers, and any bracketed abbreviation."""
    term = unicodedata.normalize("NFC", " ".join(str(raw).replace("\\", "").split()))
    forms = [re.sub(r"^([\"'`]|\*+)(.*)\1$", r"\2", term)]
    while match := QUALIFIER.search(forms[0]):
        forms[0] = forms[0][: match.start()]
        forms += [match[1]] * bool(ABBREVIATION.fullmatch(match[1]))
    return [form for form in forms if 2 <= len(form) <= 40 and TERM.fullmatch(form)]


def harvest(source: Source, download: bool) -> tuple[set[str], dict]:
    terms, files, notices = set(), [], []
    for url, pin in source.files.items():
        body = fetch(url, pin, download)
        files.append({"url": url, "sha256": pin, "bytes": len(body)})
        for path, data in entries(url, body, lambda p: NOTICE.fullmatch(p) or re.fullmatch(source.members, p)):
            if NOTICE.fullmatch(path):
                notices.append(ROOT / "notices" / source.id.replace("/", "__") / path)
                notices[-1].parent.mkdir(parents=True, exist_ok=True)
                notices[-1].write_bytes(data)
            if re.fullmatch(source.members, path):
                terms.update(form for raw in source.extract(path, data.decode()) for form in spellings(raw))
    record = {"id": source.id, "kind": source.kind, "license": source.license, "attribution": source.credit}
    return terms, record | {"files": files, "notices": [str(path) for path in notices], "terms": len(terms)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="fetch snapshots missing from the cache")
    args = parser.parse_args()
    found, records = defaultdict(set), []
    for source in SOURCES:
        terms, record = harvest(source, args.download)
        for term in terms:
            found[term].add(source.id)
        records.append(record)
    alone = Counter(min(ids) for ids in found.values() if len(ids) == 1)
    records = [record | {"only_here": alone[record["id"]]} for record in records]
    listing = "".join(f"{term}\n" for term in sorted(found)).encode()
    table = "".join(f"{term}\t{','.join(sorted(found[term]))}\n" for term in sorted(found)).encode()
    summary = {"terms": len(found), "terms_sha256": sha(listing), "sources_tsv_sha256": sha(table)}
    print(json.dumps(summary))
    if summary["terms_sha256"] != TERMS_SHA256:
        raise SystemExit(f"catalog differs from the pinned {TERMS_SHA256}; nothing written")
    (ROOT / "terms.txt").write_bytes(listing)
    (ROOT / "sources.tsv").write_bytes(table)
    provenance = json.dumps(summary | {"sources": records}, indent=1, ensure_ascii=False)
    (ROOT / "provenance.json").write_text(provenance + "\n")


if __name__ == "__main__":
    main()
