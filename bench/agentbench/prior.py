"""Counts how pinned, permissively licensed technical documentation spells its terms: one row per written form.

Independent of every AgentBench manifest, transcript, result and term list: the only inputs are the public
repositories pinned in SOURCES, each read at one commit from its tarball or, for a repository too large to
download whole, from a Git tree listing and the raw files it names. Nothing is cloned and nothing is executed.

A form is counted exactly as written, in prose and inline code. Fenced code, markup, link targets, front
matter, bylines and acknowledgement sections are not text. Capitalisation is evidence only where the writer
chose it, so a word whose single capital opens a sentence, heading, quotation or emphasis is not counted.
`documents` is the number of distinct files a form is counted in. Every single token counted is a row, however
rare. A spaced spelling is a row when a single token used by several documents and publishers has the same
letters, so the counts compete; a capitalised phrase is a row in its own right only when it is the dominant
spelling of its words. Rows carry counters only, never a passage.
"""

import argparse
import hashlib
import html
import json
import re
import tarfile
from collections import Counter
from collections.abc import Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

DATA = Path("benchmarks/data/agentbench/w2/prior")
CACHE = Path(".build/agentbench/w2/prior")
FORMS_SHA256 = "110201fdc6494a7c06fc3e92245660302ca66207a65f932d7dcf5d05c862659b"

MIN_DOCUMENTS, MIN_PUBLISHERS = 5, 2
BRAND_DOCUMENTS, BRAND_PUBLISHERS, BRAND_SHARE = 8, 3, 2 / 3
VARIANT_DOCUMENTS = 2
MAX_BYTES = 512_000
MAX_LENGTH = 40


@dataclass(frozen=True)
class Source:
    repo: str
    commit: str
    licence: str
    notices: tuple[str, ...]
    include: str
    documents: int
    sha256: str
    # None reads the commit's tarball. A path, or "" for the root, lists that Git tree and fetches its files raw.
    tree: str | None = None
    exclude: str = ""
    # Selects documents by their own text, where a repository licenses each file separately.
    require: str = ""

    @property
    def slug(self) -> str:
        return f"{self.repo.replace('/', '--')}-{self.commit}"


# Licences are those the pinned commit states for the documentation counted; each named notice is kept with the output.
SOURCES = (
    Source("huggingface/transformers", "6368664fd8ed7853c222ca878bb3210842a905a2", "Apache-2.0", ("LICENSE",),
           r"^docs/source/en/.*\.md$", 800, "cb6cd501996d12ee20c400cb3c6b902e61cbd3e7263d5e60beb79c2464a98737"),
    Source("huggingface/diffusers", "3a37ebf233d96432fbc3b56217059329255f3b06", "Apache-2.0", ("LICENSE",),
           r"^docs/source/en/.*\.md$", 411, "3288e2185526d24b59484813661aaad5ccad30992b3d9127e9ab7f2ec510458c"),
    Source("huggingface/hub-docs", "4e294e46185442606bab29382e7f063c77198dee", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 372, "1d39e76c842db46ef603862de943bc662db107fe28652e9b56f128c06473c9be", tree="docs"),
    Source("huggingface/course", "8b893f0ede6c781045692a7f892f25a0c92b4805", "Apache-2.0", ("LICENSE",),
           r"^chapters/en/.*\.mdx$", 104, "14b1bdc334b9c86e1a8a6e0e4bbc50eaf3539c6c828aba2b69f11a363913ef2c"),
    Source("huggingface/peft", "30d89ba9b2925fa0c4aa45b3afa0c66651141c9d", "Apache-2.0", ("LICENSE",),
           r"^docs/source/.*\.md$", 83, "5a47e870b9672b3a4d89e0643e35d697d36b04f561397c1e69cf07e310e90005"),
    Source("huggingface/smolagents", "cc3bff97d2454bfaa40dd0f3fc1a9c47aac890e7", "Apache-2.0", ("LICENSE",),
           r"^docs/source/en/.*\.md$", 22, "065b4e18b78814de719b8cdeb6cd372831c15198fb1387d105ea9c34c21c14ed"),
    Source("huggingface/huggingface_hub", "be0facfca4a5ef2237a728ae1a51cdfc7e623465", "Apache-2.0", ("LICENSE",),
           r"^docs/source/en/.*\.md$", 51, "9c250208bb4780bb18d5e7149e66765f6569bbdff8e8df6b50a0d876db365106"),
    Source("huggingface/text-generation-inference", "b4adbf2f6e2e721280bd0ea5f91d70f7d033f5ed",
           "Apache-2.0", ("LICENSE",),
           r"^docs/source/.*\.md$", 41, "ba05aa0396e366e47d94d3a91f3d2412dc89458a241360f26f6053ec548bf70d"),
    Source("kubernetes/website", "11d429727d28a840af686364573c5fee0f3f3b9c", "CC-BY-4.0", ("LICENSE",),
           r"^content/en/docs/.*\.md$", 1784, "9c35d783cc12344e8104a58dae516a31d0ddf5b7550567fda5b0a8b3d8b415e0",
           tree="content/en"),
    Source("astral-sh/uv", "39ee5e032a4043d2346baebc1b7b33d462ec4eac",
           "MIT OR Apache-2.0", ("LICENSE-APACHE", "LICENSE-MIT"),
           r"^docs/.*\.md$", 80, "4a2ecfc4f5f87d71c3a8f3a01d30edee969ca48b959136e75f1b2e97a357db6d"),
    Source("astral-sh/ruff", "f3051cf2d96a4a68fdc71a292b65ef80024927a4", "MIT", ("LICENSE",),
           r"^docs/.*\.md$", 16, "82e975127c308f9e68e2a05f0b2844f5ad6f6f1f41c96f3254e437ccd9a3034c"),
    Source("tldr-pages/tldr", "f2260533e15e3854ecd524967b1bb43692e96dc6", "CC-BY-4.0", ("LICENSE.md",),
           r"^pages/.*\.md$", 7752, "3d6593e4797aea76192446a970ec49bc073c05baf2f3fd0020b49ec3f4bd61bc"),
    Source("python/cpython", "4abc27aee56125fce9161eb40abba7fc8a19c84a", "PSF-2.0", ("LICENSE",),
           r"^Doc/.*\.rst$", 534, "b6bf38d878ce964877e9e9a1c8ed9ffd740a62e805d28a9435740936cdff36de", tree="Doc"),
    Source("python/peps", "28335deee7de38c3aca2e76054e42355fc751917",
           "CC0-1.0 OR public domain, stated in each counted document", (),
           r"^peps/pep-\d+\.rst$", 749, "c6291ba34427cbc9b96f6843a30cd8fce400dbf30b4f3532126e0e6c43bf0e28",
           require=r"placed in the public domain|CC0-1\.0-Universal"),
    Source("django/django", "75c356457b9c742933124e6dc2eb7422135c5c30", "BSD-3-Clause", ("LICENSE",),
           r"^docs/.*\.txt$", 279, "5cb9214e82027ec4e5492991b7db1b94bd08b241cede3dac8e7d3bd24e8733f0"),
    Source("fastapi/fastapi", "be154114d8e42cb8700f6da5e674581ee45acca0", "MIT", ("LICENSE",),
           r"^docs/en/docs/.*\.md$", 157, "70ba5ae41f0994f10b7aa1b11d19ddf588d432759f3ad25434532cdaef6d92d0"),
    Source("pydantic/pydantic", "779f9c03144d2732b0d7ec792b6a6507525ae098", "MIT", ("LICENSE",),
           r"^docs/.*\.md$", 55, "f7f4dbce71983da82d316dd59eb2baefcd1804f631b2e1dab7ffd2e2ec9ed5ba",
           exclude=r"^docs/api/"),
    Source("pytest-dev/pytest", "8b0f186316f578f82ccc844a5202e94817b1a5ae", "MIT", ("LICENSE",),
           r"^doc/en/.*\.rst$", 66, "bbd59293819229325981ffc00a00075d9d025a726241a60e38118499f1021eba",
           exclude=r"/announce/"),
    Source("numpy/numpy", "eb5a552d3e417ce1b838c0986b59442b73fc4a34", "BSD-3-Clause", ("LICENSE.txt",),
           r"^doc/(source|neps)/.*\.rst$", 275, "4df298789c566cddc190add175f56975ccdf9aca5866f7d81194d09b1f83b8a4"),
    Source("scikit-learn/scikit-learn", "6ba62a10e1e43b1ae03cdf6af56486d9b0bd84ad", "BSD-3-Clause", ("COPYING",),
           r"^doc/.*\.rst$", 101, "330110e48bb0e12fa46b243ecec144e03db31d3077edfe99c9ccf48df5400a46"),
    Source("pytorch/pytorch", "3906a8ccdb1d9025eeb22828a60e975531a84f44", "BSD-3-Clause", ("LICENSE",),
           r"^docs/source/.*\.(rst|md)$", 251, "3d96b8a1fada627bace91c6bf37bc151f32c567bd42b521b1385d80c9ff0fcb7",
           tree="docs/source", exclude=r"/_templates/"),
    Source("sqlalchemy/sqlalchemy", "ee6b3f96209770b7f491e0d87604255829d666c9", "MIT", ("LICENSE",),
           r"^doc/build/.*\.rst$", 152, "4768f8224a47896013d0275c5ed18a14c7172fdf1e6f15e6b1986db7f43441ff"),
    Source("pola-rs/polars", "4d5208aa6e71725ce542d64366d66b5ba4a79b12", "MIT", ("LICENSE",),
           r"^docs/source/.*\.md$", 82, "ea3e3da893c780e73086ecd6b6949f055a239b8e9b138c186adacc7520ede518"),
    Source("postgres/postgres", "0052a0b245d5c15a5d68dbd112ef860718ae78f9", "PostgreSQL", ("COPYRIGHT",),
           r"^doc/src/sgml/.*\.sgml$", 424, "fb3d8cbedd0385d7c057a824ff53fa1667804e36f5cc0bc5bf7e7a5abf23901a",
           tree="doc/src/sgml"),
    Source("rust-lang/book", "c976903459e37407cfa6964530ea3469957b3549",
           "MIT OR Apache-2.0", ("LICENSE-APACHE", "LICENSE-MIT"),
           r"^src/.*\.md$", 112, "955d7b08fb5e208d3d4d6f3a9a8a5be3906eacaec1f5e39a1924be87b7985525"),
    Source("rust-lang/cargo", "8c8d85fa0a87d881c3f77a308bbc3781eb46e2ef",
           "MIT OR Apache-2.0", ("LICENSE-APACHE", "LICENSE-MIT"),
           r"^(src/doc|doc/book)/src/.*\.md$", 98, "e95fb6faeae4d5bdab1c9a197aab646f34dce1d0a268abee555b46e9907222ea"),
    Source("rust-lang/rust-by-example", "dcc14f912bf8790792a2df082eddc82ab2539229",
           "MIT OR Apache-2.0", ("LICENSE-APACHE", "LICENSE-MIT"),
           r"^src/.*\.md$", 198, "04851e483e842f4d6074f4d7cc4561c0ff17cc12bef9c6c9800bd18616191aa1"),
    Source("rust-lang/reference", "e88e83147c199adbf35ebf3619278fb20d310037",
           "MIT OR Apache-2.0", ("LICENSE-APACHE", "LICENSE-MIT"),
           r"^src/.*\.md$", 121, "620d19aa279f6ac70596a747e3703ff6653b7d940a2b742b02ca6e3b5c594d2b"),
    Source("google/comprehensive-rust", "ed5081fd890eb89fcf52049925927a411602a6c0",
           "CC-BY-4.0", ("LICENSE", "LICENSE-CC-BY"),
           r"^src/.*\.md$", 953, "1659cdd72ac48473384166649d4a79a0e646d6e75319cf3071f914f49b33dd2d"),
    Source("tokio-rs/website", "71cdb3858fbb943843e8cf0e8baf547fe22180f7", "MIT", ("LICENSE",),
           r"^content/tokio/.*\.md$", 19, "cd60deb741ff9867ac80f19842dc9b3ed87b5c293237abe9e1ba638ef43b034d"),
    Source("golang/website", "e11813daec2acc8a8e929172d3fa0eccbe534f8b", "BSD-3-Clause", ("LICENSE",),
           r"^_content/doc/.*\.md$", 93, "1d959e372dd62776af32437d6a428b64b453409b4bf307822976918613bab008",
           tree="_content"),
    Source("golang/proposal", "83ee2aaf9fdcc1a1cf4bb4d20216fc979635cf04", "BSD-3-Clause", ("LICENSE",),
           r"^design/.*\.md$", 128, "2374ae6cd633eb950f5c23da66a967ca2a3326f902238318042c958aaa1431b5"),
    Source("swiftlang/swift-book", "16a2a4caa408c86fc85bde1e1dfff4745b6e454c", "Apache-2.0", ("LICENSE.txt",),
           r"^TSPL\.docc/.*\.md$", 43, "380b60abb168424e813df9fd2ed1b4b66c839de024a23b0588f5463a1f5d0137"),
    Source("swiftlang/swift-evolution", "3c8384861f424df9d9b5ad27793cfd4a84fddcc9", "Apache-2.0", ("LICENSE.txt",),
           r"^proposals/.*\.md$", 605, "276251f505213f7e9b4d21016aa409c81ae0dfcb8e6797cf90f924e46b0a229e"),
    Source("JetBrains/kotlin-web-site", "df46fbe86d6ae19f55853847a02c4f21ae1ef76b", "Apache-2.0", ("LICENSE",),
           r"^docs/topics/.*\.md$", 270, "541e96704382443b8e0a9ab6b4f59e3d353faa5d7150fbd48a7cb998de699a98",
           tree="docs/topics"),
    Source("dotnet/docs", "2d34b400015cabfe3d235bea13c7bbb4cf009506", "CC-BY-4.0", ("LICENSE",),
           r"^docs/csharp/.*\.md$", 991, "63fab913fae9a65ec27e598daed16983978e4fdf3e6bf5fef74b0913528fbb3c",
           tree="docs/csharp"),
    Source("microsoft/TypeScript-Website", "0f42ac73308b35e5d595f1a6d8c593e59be05054", "CC-BY-4.0", ("LICENSE",),
           r"^packages/documentation/copy/en/.*\.md$", 87,
           "67546a4035894c47c5e33c824b0f712e3defeb56d9f88337ff7d31bc88bc34e8", tree="packages/documentation/copy/en"),
    Source("nodejs/nodejs.org", "0a4bf266f88b4292c16057b19dbc95ffd8e2f80c", "MIT", ("LICENSE",),
           r"^apps/site/pages/en/(learn|about)/.*\.mdx?$", 9,
           "9d4ca9c5ebc979395464e939ceb44edb6b3240c9492118cea8cd537c294262f2"),
    Source("denoland/docs", "3ded386c530356ac203dafe5cc50e3ca50854377", "MIT", ("LICENSE",),
           r"^(runtime|deploy|examples|subhosting)/.*\.mdx?$", 257,
           "0b78f477b6572c1c37775e251eddb59d5651e7b1d28a5983aa51cc75d0556439", tree=""),
    Source("reactjs/react.dev", "3d9862bce9612a3aefb110d6e1f623e907e8bce2", "CC-BY-4.0", ("LICENSE-DOCS.md",),
           r"^src/content/(learn|reference)/.*\.md$", 182,
           "a06ec081cd51712f65c0251820b4392e9c39c85315b60feef3b443bf7f6eb798", tree="src/content"),
    Source("vercel/next.js", "d74d4a0ba582811e6f4e9c051d5be014961d6bb9", "MIT", ("license.md",),
           r"^docs/.*\.mdx?$", 492, "4a0a3ef210582192b8d5a6056424d56d592ecf4e72e49a7db1a3a840bac72703", tree="docs"),
    Source("vuejs/docs", "f66b5825d64a722ea6abc6eaae9974aa09c0c109", "CC-BY-4.0", ("LICENSE",),
           r"^src/(guide|api|style-guide|glossary)/.*\.md$", 87,
           "f9905fee01f82d3065ef4efa060e754a394ffc8726084126b1c01b0417aaf163"),
    Source("sveltejs/svelte", "5ae4b5933d31688bcd449c904ceaabd84404e865", "MIT", ("LICENSE.md",),
           r"^documentation/docs/.*\.md$", 108, "3e530f884e9d0e6f1cebe0d4291fe027bd0a6268ffaf26c19249bbcc976c928b"),
    Source("vitejs/vite", "e89f649086e1fe3b5a8fa73185bffafdae01ed41", "MIT", ("LICENSE",),
           r"^docs/(guide|config)/.*\.md$", 32, "304764c654d95e8bd16a21dbceaec9c9bb873c31fe8e047c78fac391e1dfcc26",
           tree="docs"),
    Source("eslint/eslint", "99f66b76ee36ca12eba694cb5ada361fd0f37ee2", "MIT", ("LICENSE",),
           r"^docs/src/.*\.md$", 406, "796989892ce472bbed787bc1f0d8ae492255d8a1ed98e0b513615d6604255f5e"),
    Source("microsoft/playwright", "cf55fb55de0fd7bfab5d663892a4676229857f9e", "Apache-2.0", ("LICENSE",),
           r"^docs/src/.*\.md$", 179, "1090810dbe07c4dffa34d95bc8c08cd0e8e05195daea9d3bdc08b392916e3d7e",
           tree="docs/src"),
    Source("GoogleChrome/web.dev", "a64d870f59c25431bbedf0ef06aa635072c43a2e", "CC-BY-3.0", ("LICENSE",),
           r"^src/site/content/en/.*\.md$", 641, "1c0bfc81db51a9f50b96421c5c59445d9bf94d79c7ffe57a66d2c21d7a8bf647"),
    Source("microsoft/vscode-docs", "7bfdc58c15ed533348ed2bad8cdc791e25de7bcd", "CC-BY-3.0-US", ("LICENSE.md",),
           r"^docs/.*\.md$", 383, "a115493a9cc186574f868c6e021d2a9387dd16ab59eea510c463c4777c4e07c4", tree="docs"),
    Source("docker/docs", "a472bb78824acb23973c437da8a5d9f32c7c8961", "Apache-2.0", ("LICENSE",),
           r"^content/.*\.md$", 950, "fe471ae45e04cd185c333e324a8ad51ce0f8e540337706e033a5575ac66116e9"),
    Source("docker/cli", "26aa5f8b46f969c746925527ceaf90f0bd0f1c43", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 197, "bfdf8cc401a52e69f023ca2714bb4dc5137c181341897f59a619702bd596107c"),
    Source("docker/compose", "051fa5e1c71ba3e3e97d99b890c2620ef40b4f0c", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 48, "82cdf4e28fea0e7a9ad373db0c989f045da467bb746cc9c3dc008e2b2a802618"),
    Source("helm/helm-www", "2d0f2c5e541affdbffb8c2bc43497e81c8b20902", "MIT", ("LICENSE",),
           r"^docs/.*\.mdx?$", 126, "41cf031dbc9d91d15100eb8ab0c59746c0ce52982df5eec13f01e96728dd8d25", tree="docs"),
    Source("prometheus/docs", "2397028e2a89442aa38efd02d61b3c7cdff32b96", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 69, "4dfd31652eb5e69e3a6332d44d823af1bd6b8bf4965a5bff4490d50a525c22c6", tree="docs"),
    Source("open-telemetry/opentelemetry.io", "13cf8792d303ab921aca5630fd5cd5038449b2bd", "CC-BY-4.0", ("LICENSE",),
           r"^content/en/docs/.*\.md$", 449, "27a6f492a6a0db2f54108e39bf691b97f056b4927c8ad9f8d2263a4c46964608",
           tree="content/en"),
    Source("cncf/glossary", "ef3c8182bbbcd50786707cb013437a5b89b8e40a", "CC-BY-4.0", ("LICENSE", "README.md"),
           r"^content/en/[^/]+\.md$", 93, "9d0a68fb0dedef392dc8f03fb187a6de3ad82dd9cbca16e4100d29c99af62c03",
           tree="content/en"),
    Source("grpc/grpc.io", "93b87d99b516c392bd493c2ebae5e67f41ea1afa", "CC-BY-4.0", ("LICENSE",),
           r"^content/en/docs/.*\.md$", 110, "0a21fcb3670a98a5baeedb86a67156c58cb8909cd3ff5b097faa5f91c9398b22",
           tree="content/en/docs"),
    Source("opencontainers/runtime-spec", "daf62c303ae60555e30974117c51e54a74cc54d7", "Apache-2.0", ("LICENSE",),
           r"^[^/]+\.md$", 19, "aebb2d680adbb5ec33d78fd790885f1627ca9901ec5291010c233dbe39b552df"),
    Source("apache/spark", "9d268ead7aa07db7f57a617c9ecbdc4281e8069a", "Apache-2.0", ("LICENSE",),
           r"^docs/(?!_).*\.md$", 252, "5392a37e057cf11c44c75f2313129c636292b5d0b7d17355d6b448d9f3558570", tree="docs"),
    Source("ggml-org/llama.cpp", "b8cf501a3b19f7c474770e1af8dc87d58af4f9de", "MIT", ("LICENSE",),
           r"^(docs|tools|examples)/.*\.md$|^README\.md$", 105,
           "13b380ba256f93676306d5a2f15cc843e6f003ca7e004a4ed8ca381351dfb3a1", tree=""),
    Source("ollama/ollama", "3ff49771672c37a6fb897adfd882c0d5961f82a1", "MIT", ("LICENSE",),
           r"^docs/.*\.mdx?$", 76, "b68ac60d2ef8d7b280bd824e5c20f06b4c7d38f5b98c8c0d24e8297db85a7e7d", tree="docs"),
    Source("vllm-project/vllm", "d49ef3b98ddafe8477e8c084160f97823c92e6d8", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 256, "052d5d8465f4302199666df1e35f09a2f238c0f9e2e3505fe5226ab076b3c53e", tree="docs"),
    Source("ml-explore/mlx", "e3bfb83227c593f289824ee011d1e13e1f44ceb7", "MIT", ("LICENSE",),
           r"^docs/src/.*\.rst$", 60, "101dabe46ec8aac0000a38b278a0c119142558f4586fdfd15f72fe7dfc22f7a3"),
    Source("ml-explore/mlx-lm", "bd0c171d51c5791b9640688ae23b915cf3fdf4b5", "MIT", ("LICENSE",),
           r"^(README|mlx_lm/[^/]+)\.md$", 8, "77359b125979b83b2de44079dcea75e6ec415c29df8484cd8e1593ffc1bbed04"),
    Source("onnx/onnx", "eaef9a71879fef0c4c7b9f5146fc16421b51d3f8", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 81, "75fa17a97a4d39b7eff03f9a52bb08695438a49c8b56682eae45d135351d7a9d"),
    Source("openai/codex", "88d25487212e02b9828122f7fd6be7bda07c7c0d", "Apache-2.0", ("LICENSE", "NOTICE"),
           r"^docs/.*\.md$|^(codex-rs/)?README\.md$", 16,
           "7adecdba52b31b0284e813d9b1ca0540942adc6ef2ba790edb97a02b9666c24b", tree=""),
    Source("openai/openai-agents-python", "bc66eb31a815c818e1b5c22a712114dfd0e725a2", "MIT", ("LICENSE",),
           r"^docs/.*\.md$", 37, "8c795dc8f1bb197694f4fc80d5b39eb47deba57da021d3c00cc6279775263d5e",
           exclude=r"^docs/(ja|ko|zh|ref)/"),
    Source("google-gemini/gemini-cli", "053ce2762f7660e4a00de481240032db2a8efdd1", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 89, "1a7a1e5c7a5ccd5f55409d28be019c545832d54bdcbed229feb0119f515006c5", tree="docs"),
    Source("modelcontextprotocol/modelcontextprotocol", "22b2c1a040990fbc07743a758002a72a278d3c33",
           "Apache-2.0 AND MIT AND CC-BY-4.0", ("LICENSE",),
           r"^docs/(docs|specification)/.*\.mdx?$", 37,
           "4c4529e5cf49b29c30a0a2c48f82798e44f635185b8e67d4341f55ba70d4c962",
           tree="docs", exclude=r"/(draft|2024-11-05|2025-03-26|2025-06-18|2026-07-28)/"),
    Source("pydantic/pydantic-ai", "c27fd550592773ac8d200bfdaf78c4b642c29930", "MIT", ("LICENSE",),
           r"^docs/.*\.md$", 317, "01e9b1f78adf26c84dd340bda7e7c831b253c352fec306af52600486577662c1",
           tree="docs", exclude=r"^docs/api/"),
    Source("vercel/ai", "4055d6121763ac4bbdb34f400b6077d6b54936a1", "Apache-2.0", ("LICENSE",),
           r"^content/(docs|providers)/.*\.mdx?$", 481,
           "ae740c661aa12989f3a4b34a0a191bd53a1dff954a879bda8feee0ae28aa17ed", tree="content"),
    Source("langchain-ai/docs", "635cfdc471b9d44baaa50ca48a6c06275ca965fa", "MIT", ("LICENSE",),
           r"^src/oss/.*\.mdx?$", 596, "62d284ac91f77c808197001630d317abd433c825b95a476f309578c1a06cf4b7",
           tree="src", exclude=r"^src/oss/javascript/"),
    Source("Aider-AI/aider", "5dc9490bb35f9729ef2c95d00a19ccd30c26339c", "Apache-2.0", ("LICENSE.txt",),
           r"^aider/website/docs/.*\.md$", 71, "4f4282b9bf44cde28a80d4bf699931b1c1c3f75f4f928c000144e66fdc00d4e6",
           tree="aider/website", exclude=r"/(leaderboards|recordings)/"),
    Source("ghostty-org/website", "0af7797979342f4e55b2acce90d7ba05ccb503ca", "MIT", ("LICENSE",),
           r"^docs/.*\.mdx$", 89, "25af0481d58a4b93c89cc176fdb53a5f2b238ef67def4dc0e400fcde9192f399", tree="docs"),
    Source("curl/curl", "d8e5ae3e785907b489d721ef0e0ec003230541a0", "curl", ("COPYING",),
           r"^docs/.*\.md$", 905, "aac26422f9163ac0677add3eae15ab38a45a038ae97a1c547342f347c61fecb6"),
    Source("jj-vcs/jj", "c92199d3ce1da1fb07dfb80995bcbc35a3a4f43d", "Apache-2.0", ("LICENSE",),
           r"^docs/.*\.md$", 46, "60b9000d8bf32a8524fd1b9ba46a9e9bcbfc5e8ebc1219c72cb4219c1f4117db"),
    Source("BurntSushi/ripgrep", "3e85c6c148fdce38a99ceeb9d2780dc7b03b4a4f",
           "Unlicense OR MIT", ("LICENSE-MIT", "UNLICENSE"),
           r"^[^/]+\.md$", 5, "8c2db42911f3261c58dbc55eb4068be634ed8357bf353414b629e1e5be3b52e0"),
    Source("donnemartin/system-design-primer", "ae9bbd7b02d90b9866215de185217d33f39ab733",
           "CC-BY-4.0", ("LICENSE.txt",),
           r"^(solutions/.*/)?README\.md$", 9, "9c39574f6295689a6f0755ebd89d2fbd578eb336bbd1cbd891d7e2d45e760ab0",
           tree=""),
    Source("microsoft/code-with-engineering-playbook", "0bf3f2ca72e4524238958a0c325bb4170642acad",
           "CC-BY-4.0", ("LICENSE",),
           r"^docs/.*\.md$", 238, "b30fa9c65115915227b18dc9a55c33135551c655ff5b50ef4096c47eee13e046", tree="docs"),
    Source("heroku/12factor", "5d2c4da9b8886d5284000c273fac40cacc4f31a1", "MIT", ("LICENSE",),
           r"^content/en/.*\.md$", 16, "7b9c8986bb48a7a4a1651118a8ef6560641a3ebdec829f85af67353cd8a950b6"),
    Source("google/eng-practices", "3bb3ec25b3b0199f4940b1aa75f0ac5c5753301c", "CC-BY-3.0", ("LICENSE",),
           r"\.md$", 14, "d4f13b6e2c9be60ff3a6425177e58df8d6a368971c4cb8998aa00a39f69174be"),
    Source("google/styleguide", "c0dac57f2c52b7ddd228d5ffdf4040436f4d8880", "CC-BY-3.0", ("LICENSE",),
           r"\.md$", 31, "52ac8b89540931854e744d379b25fbbc99d9a0a37a114417bc58f0a570a38a9e"),
    Source("microsoft/api-guidelines", "1c58ca7f1eb51768cb4e21facd6ce0154ee4db64", "CC-BY-4.0", ("license.txt",),
           r"\.md$", 36, "dc16db8c8f8d0e14ba35ebcce61ba11db90dc7935387dc6897a919e87f62c1c6"),
    Source("airbnb/javascript", "8ed19247bef145e3cc41b24a02dd1fe6d9b5e681", "MIT", ("LICENSE.md",),
           r"README\.md$", 5, "693c4e711e0897713690cc23a54510f5366f9ce8661e77b920bf03af19d35f3c"),
    Source("WebAssembly/design", "6e43416ebc8becd6cdf5d91d9ae7d3712111df32", "Apache-2.0", ("LICENSE",),
           r"^[^/]+\.md$", 25, "232712dbd0f42ed6c645b17777e65ee6acdc9cb3b22c0e56b188af4b5ef383f5"),
)

# People, release histories and legal text are not technical prose, whatever the repository.
SKIP = re.compile(
    r"(?i)(?:^|/)(?:blogs?|news|change-?logs?|changes|history|release[-_]?notes?|releases?|whatsnew|whats_new"
    r"|authors?|contributors?|maintainers?|community|governance|team|people|acknowledge?ments?|credits|thanks"
    r"|code[-_]of[-_]conduct|licen[sc]e|legal|sponsors?)(?:[-_./]|$)"
)
MUTED = re.compile(
    r"(?i)\W*(?:acknowledge?ments?|credits|authors?|contributors?|(?:special )?thanks|copyright|licen[sc]e"
    r"|references|bibliography|citations?)\b"
)
BYLINE = re.compile(r"\b[Bb]y (?:[A-Z][\w.'-]*,? (?:and |& )?)+[A-Z][\w.'-]*")
ET_AL = re.compile(r"(?:[A-Z][\w'-]+,? (?:and |& )?)+et al\b")

ASCII = str.maketrans({
    "‘": "'", "’": "'", "“": '"', "”": '"', "–": " - ", "—": " - ", "…": "...", "​": "", "‌": "", "‍": "", "﻿": "",
})
LEAD, TRAIL, QUIET = "\"'`*_~([{<", "\"'`*_~)]}>.,;:!?", "`*_~"
TOKEN = re.compile(r"\.?[A-Za-z0-9]+(?:(?:[._/'&-]|\+{1,2}|#)[A-Za-z0-9]+)*[+#]*|__[A-Za-z0-9]+(?:_[A-Za-z0-9]+)*__")
LETTER = re.compile(r"[A-Za-z]")
ACRONYM = re.compile(r"[A-Z0-9]{1,4}")
WORD = re.compile(r"[A-Za-z][A-Za-z0-9+#]*")
ABBREVIATIONS = frozenset({"e.g", "i.e", "vs", "cf", "al"})
FOLD = re.compile(r"[^a-z0-9+#]")

FRONT = re.compile(r"\A(---|\+\+\+)[ \t]*\n.*?\n\1[ \t]*(?:\n|\Z)", re.S)
HIDDEN = re.compile(
    r"<!--.*?-->|<(script|style|pre|svg)\b.*?</\1\s*>|\{%-?\s*highlight\b.*?\{%-?\s*endhighlight\s*-?%\}", re.S | re.I
)
SHORTCODE = re.compile(r"\{\{[<%].*?[%>]\}\}|\{%.*?%\}|\{\{.*?\}\}")
LABEL = re.compile(r'\btext="([^"]*)"')
FENCE = re.compile(r"[ \t>]*(`{3,}|~{3,})(.*)")
QUOTE = re.compile(r"^[ \t]*(?:>[ \t]?)+")
ATX = re.compile(r"#{1,6}[ \t]+(.*?)[ \t#]*$")
RULE = re.compile(r"([-=~^\"'`#*+_.:])\1{2,}$")
ITEM = re.compile(r"(?:[-*+•]|(?:\d{1,4}|#)[.)])[ \t]+(?:\[[ xX]\][ \t]+)?(.*)$")
CELL_RULE = re.compile(r"[-:=+ ]*$")
MARKER = re.compile(
    r":::|!!!|\?\?\?|\[!|\[[^\]]*\]:[ \t]|import\s.*\sfrom\s+['\"]|import\s+['\"]"
    r"|export\s+(?:const|default|function|let|var)\b"
)
CODE_LINE = re.compile(r"`[^`]*`$")
IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
PROFILE = re.compile(
    r"\[[^\]]*\]\(https?://(?:www\.)?(?:(?:github|gitlab)\.com/[\w.-]+/?|huggingface\.co/(?!docs|models|datasets"
    r"|spaces|blog|learn|tasks|papers|pricing)[\w.-]+/?|(?:twitter|x|linkedin|bsky|medium)\.\w+/[^)\s]*"
    r"|[\w.-]*(?:mastodon|scholar\.google|orcid)[^)\s]*)\)"
)
LINK = re.compile(r"\[([^\]]*)\]\([^)\s]*(?:\s+\"[^\"]*\")?\)|\[([^\]]+)\]\[[^\]]*\]")
AUTOLINK = re.compile(r"<(?:https?://|mailto:)[^>\s]*>|<[^>@\s]+@[^>\s]+>|\[\^[^\]]*\]")
TAG = re.compile(r"</?[A-Za-z][^<>]*>")

PREAMBLE = re.compile(r"\A(?:[A-Z][\w-]*:.*\n(?:[ \t]+.*\n)*)+\n")
DIRECTIVE = re.compile(r"([ \t]*)\.\.(?:[ \t]+(.*))?$")
NAMED = re.compile(r"(?:\|[^|]*\|[ \t]+)?([\w:.+-]+)::(?:[ \t]|$)")
LITERAL = frozenset(
    "code-block code sourcecode literalinclude include math toctree image figure raw csv-table doctest testcode"
    " testoutput testsetup testcleanup ipython plot graphviz productionlist parsed-literal highlight index contents"
    " meta youtube jupyter-execute".split()
)
OPTION = re.compile(r"[ \t]+:[\w-]+:")
FIELD = re.compile(r"^[ \t]*:(?!:)[^:`]{1,40}:(?:[ \t]+|$)")
ROLE = re.compile(r":(?:[\w-]+:)*([\w.+-]+):`([^`]*)`")
TITLED = re.compile(r"(.*?)\s*<[^<>]*>", re.S)
UNTITLED = frozenset({"math", "ref", "doc", "download", "source", "numref", "eq", "any"})
REFERENCE = re.compile(r"`([^`<]*?)\s*<[^`>]*>`__?|`([^`]+)`__?")
SUBSTITUTION = re.compile(r"\|\w(?:[\w -]*\w)?\|_?|\[[#*\w]+\]_")

SGML_HIDDEN = re.compile(
    r"<!--.*?-->|<![^>]*>|<(programlisting|screen|synopsis|literallayout|indexterm|cmdsynopsis|funcsynopsis)\b.*?</\1>",
    re.S,
)
SGML_TITLE = re.compile(r"<title>(.*?)</title>", re.S)
SGML_INLINE = re.compile(
    r"</?(?:literal|command|productname|acronym|xref|link|ulink|firstterm|emphasis|type|function|structname"
    r"|structfield|varname|option|filename|application|replaceable|quote|token|symbol|keycap|keycombo|systemitem"
    r"|classname|constant|parameter|envar|glossterm|citetitle|trademark|foreignphrase|wordasword|abbrev|sgmltag"
    r"|optional|returnvalue|userinput|computeroutput|phrase|subscript|superscript|database|guilabel|guimenu"
    r"|errorcode|errorname|property)\b[^<>]*>"
)

Segment = tuple[bool, str]


def fold(term: str) -> str:
    """The letters of a spelling: forms that differ only in case, spacing or joining punctuation share it."""
    return FOLD.sub("", term.lower())


def capital(form: str) -> bool:
    return form[0].isupper() and form[1:] == form[1:].lower()


def markdown_prose(text: str) -> str:
    text = LINK.sub(lambda m: m[1] or m[2] or " ", PROFILE.sub(" ", IMAGE.sub(" ", text)))
    return html.unescape(TAG.sub(" ", AUTOLINK.sub(" ", text)))


def role(match: re.Match) -> str:
    name, text = match[1], match[2]
    if titled := TITLED.fullmatch(text):
        return titled[1]
    if name in UNTITLED:
        return " "
    text = text.lstrip("!")
    return text.rpartition(".")[2] if text.startswith("~") else text


def rst_prose(text: str) -> str:
    text = REFERENCE.sub(lambda m: m[1] or m[2] or " ", ROLE.sub(role, text))
    return SUBSTITUTION.sub(" ", text)


def cells(row: str) -> Iterator[str]:
    return (cell for cell in row.strip("|+").split("|") if not CELL_RULE.match(cell))


def markdown(text: str) -> list[Segment]:
    text = HIDDEN.sub(" ", FRONT.sub("", text))
    text = SHORTCODE.sub(lambda m: (LABEL.search(m[0]) or (" ", " "))[1], text)
    out: list[Segment] = []
    lines: list[str] = []
    fence = ""

    def flush(heading: bool = False) -> None:
        if lines:
            out.append((heading, markdown_prose(" ".join(lines))))
            lines.clear()

    for line in text.splitlines():
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1][0] == fence[0] and len(mark[1]) >= len(fence) and not mark[2].strip():
                fence = ""
            continue
        if mark:
            flush()
            fence = mark[1]
            continue
        body = QUOTE.sub("", line, count=1).strip()
        if not body or MARKER.match(body) or CODE_LINE.match(body):
            flush()
        elif title := ATX.match(body):
            flush()
            out.append((True, markdown_prose(title[1])))
        elif RULE.match(body):
            flush(len(lines) == 1)
        elif body[0] == "|":
            flush()
            out.extend((False, markdown_prose(cell)) for cell in cells(body))
        elif item := ITEM.match(body):
            flush()
            lines.append(item[1])
        else:
            lines.append(body)
    flush()
    return out


def rst(text: str) -> list[Segment]:
    out: list[Segment] = []
    lines: list[str] = []
    skip: int | None = None
    options = doctest = False

    def flush(heading: bool = False) -> None:
        if lines:
            out.append((heading, rst_prose(" ".join(lines))))
            lines.clear()

    for line in PREAMBLE.sub("", text).expandtabs().splitlines():
        body = line.strip()
        indent = len(line) - len(line.lstrip())
        if skip is not None:
            if not body or indent > skip:
                continue
            skip = None
        if not body:
            flush()
            options = doctest = False
        elif doctest or (options and OPTION.match(line)):
            continue
        elif body.startswith(">>>"):
            flush()
            doctest = True
        elif RULE.match(body):
            flush(len(lines) == 1)
        elif directive := DIRECTIVE.match(line):
            flush()
            rest = directive[2] or ""
            if named := NAMED.match(rest):
                name = named[1].lower().rpartition(":")[2]
                if name in LITERAL or name.startswith("auto"):
                    skip = indent
                else:
                    options = True
            elif not rest.startswith(("_", "[")):
                skip = indent
        elif body.endswith("::"):
            if body != "::":
                lines.append(body[:-1])
            flush()
            skip = indent
        elif body[0] in "|+" and body[-1] in "|+" and len(body) > 1:
            flush()
            out.extend((False, rst_prose(cell)) for cell in cells(body))
        elif item := ITEM.match(body):
            flush()
            lines.append(item[1])
        else:
            lines.append(FIELD.sub("", body, count=1))
    flush()
    return out


def sgml(text: str) -> list[Segment]:
    text = SGML_TITLE.sub(lambda m: f"\n\n\0{m[1]}\n\n", SGML_HIDDEN.sub(" ", text))
    text = TAG.sub("\n\n", SGML_INLINE.sub("", text))
    blocks = (" ".join(block.split()) for block in re.split(r"\n\s*\n", text))
    return [(block[0] == "\0", html.unescape(block.lstrip("\0"))) for block in blocks if block]


PARSERS = {"md": markdown, "mdx": markdown, "rst": rst, "txt": rst, "sgml": sgml}


def forms(core: str, code: bool) -> Iterable[str]:
    """A slash joins initialisms into one form and plain words into alternatives; anything else is a path."""
    if "/" not in core:
        return (core,)
    parts = core.split("/")
    if len(parts) <= 3 and all(ACRONYM.fullmatch(part) for part in parts):
        return (core,)
    if not code and len(parts) <= 4 and all(WORD.fullmatch(part) for part in parts):
        return parts
    return ()


def tokens(text: str, heading: bool) -> list[str | None]:
    """Counted forms in reading order. None separates words that are not adjacent; "" stands for a capitalised
    word whose capital is no evidence, which is neither counted nor allowed inside a phrase."""
    out: list[str | None] = [None]
    opening, code = True, False
    for chunk in ET_AL.sub(" ", BYLINE.sub(" ", text.translate(ASCII))).split():
        start, end = len(chunk) - len(chunk.lstrip(LEAD)), len(chunk.rstrip(TRAIL))
        if end <= start:
            out.append(None)
            opening = opening or any(c in ".!?:|" for c in chunk)
            continue
        if chunk[start - 2 : start] == "__" == chunk[end : end + 2]:
            start, end = start - 2, end + 2
        lead, core, trail = chunk[:start], chunk[start:end], chunk[end:]
        inside = code or "`" in lead
        code = inside and "`" not in trail
        if core.endswith("'s") and not core[:-2].islower():
            core = core[:-2]
        if lead.strip(QUIET):
            out.append(None)
        found = ()
        if len(core) <= MAX_LENGTH and TOKEN.fullmatch(core) and LETTER.search(core):
            found = forms(core, inside)
        if len(found) != 1:
            out.append(None)
        for index, form in enumerate(found):
            doubtful = index == 0 and (heading or opening or bool(lead.strip("`")))
            out.append("" if doubtful and capital(form) else form)
            if len(found) > 1:
                out.append(None)
        if trail.strip(QUIET):
            out.append(None)
        opening = any(c in ".!?:" for c in trail) and core not in ABBREVIATIONS
    return out


def phrases(items: list[str | None]) -> Iterator[str]:
    """Maximal runs of two or three adjacent capitalised words, each capital being evidence."""
    run: list[str] = []
    for item in (*items, None):
        if item is not None and (not item or item[0].isupper()):
            run.append(item)
            continue
        if 2 <= len(run) <= 3 and all(run):
            yield " ".join(run)
        run = []


def read(text: str, kind: str) -> list[str | None]:
    items: list[str | None] = []
    muted = False
    for heading, segment in PARSERS[kind](text.replace("\r\n", "\n")):
        if heading:
            muted = bool(MUTED.match(segment))
        if not muted:
            items += tokens(segment, heading)
    return items


def selected(source: Source, path: str) -> bool:
    if SKIP.search(path) or not re.search(source.include, path):
        return False
    return not (source.exclude and re.search(source.exclude, path))


def ensure(path: Path, url: str, download: bool) -> Path:
    if not path.exists():
        if not download:
            raise SystemExit(f"missing {path}; pass --download to fetch {url}")
        with urlopen(Request(url, headers={"User-Agent": "voiceour-bench"}), timeout=120) as response:
            data = response.read()
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".partial")
        part.write_bytes(data)
        part.replace(path)
    return path


def archive_files(source: Source, download: bool) -> Iterator[tuple[str, bytes]]:
    url = f"https://codeload.github.com/{source.repo}/tar.gz/{source.commit}"
    path = ensure(CACHE / "archives" / f"{source.slug}.tar.gz", url, download)
    with tarfile.open(path, "r:gz") as archive:
        for member in archive:
            if archive.pax_headers.get("comment") != source.commit:
                raise SystemExit(f"{path} is not an archive of commit {source.commit}")
            name = member.name.partition("/")[2]
            if member.isfile() and (name in source.notices or selected(source, name)):
                yield name, archive.extractfile(member).read()


def tree_files(source: Source, download: bool) -> Iterator[tuple[str, bytes]]:
    ref = f"{source.commit}:{source.tree}" if source.tree else source.commit
    url = f"https://api.github.com/repos/{source.repo}/git/trees/{ref}?recursive=1"
    listing = json.loads(ensure(CACHE / "trees" / f"{source.slug}.json", url, download).read_bytes())
    if listing["truncated"]:
        raise SystemExit(f"{source.repo}: the listing of {source.tree!r} is truncated; pin a smaller tree")
    prefix = f"{source.tree}/" if source.tree else ""
    blobs = {prefix + e["path"]: e["sha"] for e in listing["tree"] if e["type"] == "blob" and e["mode"] != "120000"}

    def load(name: str) -> tuple[str, bytes]:
        url = f"https://raw.githubusercontent.com/{source.repo}/{source.commit}/{quote(name)}"
        data = ensure(CACHE / "files" / source.slug / name, url, download).read_bytes()
        if name in blobs and hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() != blobs[name]:
            raise SystemExit(f"{source.repo}: {name} is not the blob the tree lists")
        return name, data

    with ThreadPoolExecutor(8) as pool:
        yield from pool.map(load, [*source.notices, *(name for name in blobs if selected(source, name))])


def files(source: Source, download: bool) -> list[tuple[str, bytes]]:
    found = sorted((tree_files if source.tree is not None else archive_files)(source, download))
    if missing := set(source.notices) - {name for name, _ in found}:
        raise SystemExit(f"{source.repo}: no licence file {sorted(missing)}")
    return found


class Tally:
    """Occurrences, documents and publishers of each form."""

    def __init__(self) -> None:
        self.count: Counter[str] = Counter()
        self.documents: Counter[str] = Counter()
        self.publishers: dict[str, int] = {}

    def add(self, seen: Counter[str], publisher: int = 0) -> None:
        self.count.update(seen)
        self.documents.update(seen.keys())
        for form in seen:
            self.publishers[form] = self.publishers.get(form, 0) | publisher

    def supported(self, documents: int, publishers: int) -> set[str]:
        return {
            form for form, n in self.documents.items()
            if n >= documents and self.publishers[form].bit_count() >= publishers
        }


def pin(source: Source, found: list[tuple[str, bytes]]) -> tuple[int, str]:
    """How many documents a source selects, and a digest of every selected path and its bytes."""
    digest = hashlib.sha256()
    for name, data in found:
        digest.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return len(found) - len(source.notices), digest.hexdigest()


def transfer(source: Source, found: list[tuple[str, bytes]]) -> dict:
    """What reading a source costs to download: its tarball, or its tree listing and the files fetched from it."""
    if source.tree is not None:
        size = (CACHE / "trees" / f"{source.slug}.json").stat().st_size + sum(len(data) for _, data in found)
        return {"retrieval": f"tree {source.tree or '/'}", "bytes": size}
    with (CACHE / "archives" / f"{source.slug}.tar.gz").open("rb") as archive:
        digest = hashlib.file_digest(archive, "sha256")
        return {"retrieval": "tarball", "bytes": archive.tell(), "tarball_sha256": digest.hexdigest()}


def spellings(streams: list[list[str | None]], part: dict[str, str], families: set[str]) -> Tally:
    """Every run of two or three adjacent counted words whose letters are one of `families`."""
    spaced = Tally()
    for items in streams:
        seen: Counter[str] = Counter()
        for start, first in enumerate(items):
            if not first:
                continue
            key = part[first]
            for end in range(start + 1, min(start + 3, len(items))):
                if not items[end]:
                    break
                key += part[items[end]]
                if key in families:
                    seen[" ".join(items[start : end + 1])] += 1
        spaced.add(seen)
    return spaced


class Corpus:
    """The counted documents: every form, every capitalised run, and each document's words in order."""

    def __init__(self) -> None:
        self.words, self.runs = Tally(), Tally()
        self.streams: list[list[str | None]] = []
        self.shared: dict[str, str] = {}

    def add(self, items: list[str | None], publisher: int) -> None:
        self.words.add(Counter(filter(None, items)), publisher)
        self.runs.add(Counter(phrases(items)), publisher)
        self.streams.append([self.shared.setdefault(item, item) if item else None for item in items])

    def rows(self) -> list[tuple[int, int, str]]:
        """(documents, count, term) for every single token and every kept phrase, best supported first."""
        part = {form: fold(form) for form in self.shared}
        supported = {part[form] for form in self.words.supported(MIN_DOCUMENTS, MIN_PUBLISHERS)}
        brands = self.runs.supported(BRAND_DOCUMENTS, BRAND_PUBLISHERS)
        spaced = spellings(self.streams, part, supported | {fold(brand) for brand in brands})
        family: Counter[str] = Counter()
        for phrase, count in spaced.count.items():
            family[fold(phrase)] += count
        kept = supported | {fold(b) for b in brands if spaced.count[b] >= BRAND_SHARE * family[fold(b)]}
        rows = [(self.words.documents[form], count, form) for form, count in self.words.count.items()]
        rows += [
            (spaced.documents[phrase], count, phrase) for phrase, count in spaced.count.items()
            if spaced.documents[phrase] >= VARIANT_DOCUMENTS and fold(phrase) in kept
        ]
        rows.sort(key=lambda row: (-row[0], -row[1], row[2]))
        return rows


def build(download: bool, output: Path) -> None:
    corpus = Corpus()
    seen: set[bytes] = set()
    publishers: dict[str, int] = {}
    report, stale = [], {}
    for source in SOURCES:
        publisher = publishers.setdefault(source.repo.partition("/")[0].lower(), 1 << len(publishers))
        found = files(source, download)
        selection, digest = pin(source, found)
        if (selection, digest) != (source.documents, source.sha256):
            stale[source.repo] = {"documents": selection, "sha256": digest}
        stats: Counter[str] = Counter()
        notices = {}
        for name, data in found:
            identity = hashlib.sha256(data)
            if name in source.notices:
                notices[name] = identity.hexdigest()
                kept = output / "licences" / source.repo.replace("/", "--") / name
                kept.parent.mkdir(parents=True, exist_ok=True)
                kept.write_bytes(data)
                continue
            text = data.decode("utf-8", "replace")
            if len(data) > MAX_BYTES:
                stats["oversize"] += 1
            elif source.require and not re.search(source.require, text):
                stats["unlicensed"] += 1
            elif identity.digest() in seen:
                stats["duplicate"] += 1
            else:
                seen.add(identity.digest())
                corpus.add(read(text, name.rpartition(".")[2]), publisher)
                stats["counted"] += 1
                stats["counted_bytes"] += len(data)
        report.append({
            "repository": f"https://github.com/{source.repo}", "commit": source.commit, "licence": source.licence,
            "notices_sha256": notices, **transfer(source, found), "include": source.include,
            "exclude": source.exclude, "require": source.require, "selected": selection, "selection_sha256": digest,
            **stats,
        })
    if stale:
        raise SystemExit(f"selections differ from their pins: {json.dumps(stale, indent=1)}")

    rows = corpus.rows()
    single = len(corpus.words.count)
    lines = [json.dumps({"term": term, "count": count, "documents": documents}) for documents, count, term in rows]
    forms_bytes = ("\n".join(lines) + "\n").encode()
    forms_sha256 = hashlib.sha256(forms_bytes).hexdigest()
    if forms_sha256 != FORMS_SHA256:
        raise SystemExit(f"forms.jsonl is {forms_sha256}, pinned {FORMS_SHA256}")
    provenance = {
        "builder_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "forms": {
            "sha256": forms_sha256, "rows": len(rows), "single_tokens": single, "phrases": len(rows) - single,
            "order": "documents descending, count descending, term",
        },
        "corpus": {
            "sources": len(SOURCES), "publishers": len(publishers), "documents": len(corpus.streams),
            "bytes": sum(row["counted_bytes"] for row in report), "download_bytes": sum(row["bytes"] for row in report),
        },
        "criteria": {
            "document": f"one selected file of at most {MAX_BYTES} bytes whose exact bytes no earlier file had",
            "publisher": "the GitHub owner of the repository",
            "text": "prose and inline code; never fenced or literal blocks, markup, link targets, images, templates,"
                    " front matter, bylines, profile links, or a section headed as credits, references or licence",
            "token": f"{TOKEN.pattern} of at most {MAX_LENGTH} characters holding a letter, without the wrappers"
                     f" {LEAD} before and {TRAIL} after, and without a possessive 's after a capital or digit",
            "slash": "initialisms of at most four characters joined by a slash are one form; plain words joined"
                     " by a slash outside code are separate forms; any other form with a slash is not counted",
            "capital": "a word whose only capital is its first letter is not counted when it opens a sentence,"
                       " list item, table cell, quotation, bracket or emphasis, or stands in a heading",
            "single_token": "every counted form, whatever its count, documents or publishers",
            "phrase": "two or three adjacent counted words. Kept with documents >= "
                      f"{VARIANT_DOCUMENTS} when its letters, ignoring case, spaces and . _ / ' & -, are those of"
                      f" a single token with documents >= {MIN_DOCUMENTS} and publishers >= {MIN_PUBLISHERS}, or"
                      f" of a phrase that is a maximal run of capitalised words in documents >= {BRAND_DOCUMENTS}"
                      f" and publishers >= {BRAND_PUBLISHERS} and holds >= {BRAND_SHARE:.3f} of the occurrences"
                      " of every phrase with those letters",
            "path_filter": SKIP.pattern,
        },
        "sources": report,
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "forms.jsonl").write_bytes(forms_bytes)
    (output / "provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    print(json.dumps(provenance["forms"] | provenance["corpus"]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--download", action="store_true", help="fetch pinned files that are not cached")
    ap.add_argument("--output", type=Path, default=DATA)
    args = ap.parse_args()
    build(args.download, args.output)


if __name__ == "__main__":
    main()
