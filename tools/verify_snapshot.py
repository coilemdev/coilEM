"""Verify publication contents; numerical and maintainer signoff are separate."""

from __future__ import annotations

import argparse
import ast
import functools
import hashlib
import importlib.util
import json
import os
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import NamedTuple

SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "GitHub fine-grained token": re.compile(r"\bgithub_pat_[A-Za-z0-9_]{50,}\b"),
    "Slack token": re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{20,}\b"),
    "service API key": re.compile(r"\b(?:sk-proj-|sk_live_|AIza)[A-Za-z0-9_-]{24,}\b"),
}
# Every secret holds one of these words. Looking for them first is much faster than running each pattern on every file.
SECRET_WORDS = {
    "private key": ("-----BEGIN ",),
    "GitHub token": ("ghp_", "gho_", "ghu_", "ghs_", "ghr_"),
    "AWS access key": ("AKIA",),
    "GitHub fine-grained token": ("github_pat_",),
    "Slack token": ("xox",),
    "service API key": ("sk-proj-", "sk_live_", "AIza"),
}
# One character before the @ is enough to find an address. Asking for all of them reads long rows of digits again and again.
PERSONAL_EMAIL = re.compile(r"[A-Za-z0-9._%+-]@(?:gmail|hotmail|outlook|yahoo|protonmail|icloud)\.com\b", re.IGNORECASE)


def _load_local_paths():
    # Shared with the shareable benchmark report (#71); loaded by path so this
    # check never imports the backend package.
    path = Path(__file__).resolve().parents[1] / "backend" / "local_paths.py"
    spec = importlib.util.spec_from_file_location("_coilem_local_paths", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ABSOLUTE_USER_PATH_PATTERNS = _load_local_paths().ABSOLUTE_USER_PATH_PATTERNS


def _load_private_evidence():
    # The declared private benchmark evidence; standard library, loaded by path like local_paths.
    path = Path(__file__).resolve().parents[1] / "tools" / "release" / "private_evidence.py"
    spec = importlib.util.spec_from_file_location("_coilem_private_evidence", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PRIVATE_EVIDENCE = _load_private_evidence()


def _load_disclosures():
    # Fingerprints of measured claims kept in the private repository; standard library, loaded by path.
    path = Path(__file__).resolve().parents[1] / "tools" / "release" / "disclosures.py"
    spec = importlib.util.spec_from_file_location("_coilem_disclosures", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DISCLOSURES = _load_disclosures()
KNOWN_CLAIMS = DISCLOSURES.Fingerprints.load()
# A published PDF may link to the web, to its own pages or to a file beside it.
# file: URIs, absolute paths and file-opening actions name the machine that built it.
PDF_LINK_SCHEMES = {"http", "https", "mailto"}
PDF_FILE_ACTIONS = {"/Launch", "/GoToR", "/GoToE", "/ImportData"}
FORBIDDEN_PARTS = {
    "cloud",
    "femm_solver",
    "migrations",
    "alembic",
    "infra",
    "reports",
    "admin",
    "billing",
    "telemetry",
    "plans",
    "stories",
}
FORBIDDEN_SUFFIXES = {".ans", ".fem", ".log", ".pem", ".key"}
ALLOWED_DATA_FILES = {
    "benchmarks/candidate-qualification-20261103/windows/report/benchmark_results.csv",
    "benchmarks/candidate-qualification-20261103/macos/report/benchmark_results.csv",
    # v0.5.1 evidence, kept after the platform records moved to v0.5.5.
    "benchmarks/qualification-a4f9f4dccf2b/windows-x86_64/report/benchmark_results.csv",
    "benchmarks/qualification-a4f9f4dccf2b/macos-arm64/report/benchmark_results.csv",
    # v0.5.5 evidence, retained after the records advanced to v0.5.6.
    "benchmarks/qualification-34de0f4ca160/windows-x86_64/report/benchmark_results.csv",
    "benchmarks/qualification-34de0f4ca160/macos-arm64/report/benchmark_results.csv",
    # Final protocol 1.9.0 records and the original protocol 1.10.0 anchors.
    "benchmarks/qualification-e9eb89e818ed/windows-x86_64/report/benchmark_results.csv",
    "benchmarks/qualification-e9eb89e818ed/macos-arm64/report/benchmark_results.csv",
    # Retain the published 0.5.7 measurements after advancing the platform records.
    "benchmarks/qualification-4b41f837f3d8/windows-x86_64/report/benchmark_results.csv",
    "benchmarks/qualification-4b41f837f3d8/macos-arm64/report/benchmark_results.csv",
    # Retain the published 0.5.8 measurements after advancing the platform records.
    "benchmarks/qualification-78e6f4fc8aa8/windows-x86_64/report/benchmark_results.csv",
    "benchmarks/qualification-78e6f4fc8aa8/macos-arm64/report/benchmark_results.csv",
    "benchmarks/qualification-70c5e3404c19/windows-x86_64/report/benchmark_results.csv",
    "benchmarks/qualification-70c5e3404c19/macos-arm64/report/benchmark_results.csv",
    "benchmarks/windows-v050-20261102-88aae101/comparison/report/benchmark_results.csv",
    "benchmarks/windows-prius-requal-20261018/benchmark_results.csv",
    "materials/electrical-steel/M350-50A.csv",
    "frontend/public/materials/sample-custom-steel.csv",
    "benchmarks/performance-112/native-20261016/benchmark_results.csv",
    "benchmarks/windows-native-20261018-f390b25/benchmark_results.csv",
    "benchmarks/macos-native-20261022-5b7cad8/benchmark_results.csv",
}
# Reviewed private benchmark evidence (tools/release/private_evidence.py). The
# private repository carries it, so these are allowed there; a public tree
# (--public-tree) may not hold any private evidence at all.
PRIVATE_EVIDENCE_DATA_FILES = {
    "benchmarks/thermal-v0.6/analytical-metrics.csv",
    "benchmarks/thermal-v0.6/analytical-surface-mean-metrics.csv",
}
PRIVATE_EVIDENCE_BINARY_SIGNATURES = {
    "benchmarks/thermal-v0.6/screenshots/thermal-results.png": b"\x89PNG\r\n\x1a\n",
}
# Single-digit sector/surface symbols (S1-S9) are engineering data. Story IDs
# have multiple digits or a task suffix; explicit sprint/path references also fail.
STORY_ID = re.compile(r"(?<![A-Za-z0-9/+])(?:S\d{2,3}(?:-[A-Za-z0-9]+)*|S\d-(?!S\d\b)[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*|DW-\d+)\b(?![+/])")
STORY_ID_START = re.compile(r"S\d|DW-\d")
PLANNING_WORDS = re.compile(
    r"prior\s+internal\s+development|\bSprints?[- ]?\d+|\bstories/|(?:^[\"'`\s(]*|[\"'`\s(])qa/[A-Za-z0-9_./-]+",
    re.IGNORECASE,
)
# Letters that a pattern without regard to case also takes for an i, a k or an s, but str.lower() does not.
UNUSUAL_LETTERS = "\u0130\u0131\u017f\u212a"
FORBIDDEN_RUST_RUNTIME_MARKERS = {
    "MeshSource::Femm",
    '"femm_import"',
    "pub debug: Option<DebugConfig>",
    "struct DebugConfig",
}
ALLOWED_BINARY_SIGNATURES = {
    "docs/benchmarks/0.6.1/windows-x86_64.pdf": b"%PDF-",
    "docs/benchmarks/0.7.0/macos-arm64.pdf": b"%PDF-",
    "docs/benchmarks/0.7.0/windows-x86_64.pdf": b"%PDF-",
    "docs/benchmarks/performance-acceptance-139-142/macos/spm-8p12s/performance.pdf": b"%PDF-",
    "docs/benchmarks/performance-acceptance-139-142/macos/spm-8p12s/torque-efficiency.png": b"\x89PNG\r\n\x1a\n",
    "docs/benchmarks/performance-acceptance-139-142/windows/spm-8p12s/torque-efficiency.png": b"\x89PNG\r\n\x1a\n",
    "docs/benchmarks/performance-acceptance-139-142/windows/spm-8p12s/performance.pdf": b"%PDF-",
    "docs/benchmarks/performance-acceptance-139-142/windows/ipm-10p-v/torque-efficiency.png": b"\x89PNG\r\n\x1a\n",
    "docs/benchmarks/performance-acceptance-139-142/windows/ipm-10p-v/performance.pdf": b"%PDF-",
    "docs/benchmarks/performance-acceptance-139-142/windows/ipm-14p-flat/torque-efficiency.png": b"\x89PNG\r\n\x1a\n",
    "docs/benchmarks/performance-acceptance-139-142/windows/ipm-14p-flat/performance.pdf": b"%PDF-",
    "docs/benchmarks/performance-acceptance-139-142/windows/spm-24p/torque-efficiency.png": b"\x89PNG\r\n\x1a\n",
    "docs/benchmarks/performance-acceptance-139-142/windows/spm-24p/performance.pdf": b"%PDF-",
    "docs/benchmarks/performance-acceptance-139-142/windows/spm-6p36s/torque-efficiency.png": b"\x89PNG\r\n\x1a\n",
    "docs/benchmarks/performance-acceptance-139-142/windows/spm-6p36s/performance.pdf": b"%PDF-",
    "docs/benchmarks/cogging-windows-20261103/cogging-femm-vs-magneto2d.pdf": b"%PDF-",
    "docs/benchmarks/cogging-windows-20261103/native-mesh-convergence.pdf": b"%PDF-",
    "benchmarks/windows-prius-requal-20261018/coilem_benchmark_report.pdf": b"%PDF-",
    "docs/benchmarks/pyleecan-prius-v1/app-design-3d.png": b"\x89PNG\r\n\x1a\n",
    "benchmarks/windows-native-20261018-f390b25/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/performance-112/native-20261016/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/windows-v3-20261015-738d951/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/windows-flux-credit-20261014-1ea9e40/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/windows-flux-credit-20261014-1ea9e40/ripple-diagnostic/ripple-diagnostic.pdf": b"%PDF-",
    "benchmarks/main-20261012-af10e6d/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/windows-rc-20261013-04f87a5/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/windows-rc-20261013-1fac3a1/coilem_benchmark_report.pdf": b"%PDF-",
    "docs/images/coilem-landing-page.png": b"\x89PNG\r\n\x1a\n",
    "docs/images/magneto2d-follow-flux-fields.png": b"\x89PNG\r\n\x1a\n",
    "docs/images/magneto2d-p1-element.png": b"\x89PNG\r\n\x1a\n",
    "benchmarks/windows-process-pools-20261012-02fa24b/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/macos-rc-20261013-04f87a5/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/macos-rc-20261013-1fac3a1/coilem_benchmark_report.pdf": b"%PDF-",
    "benchmarks/macos-native-20261022-5b7cad8/coilem_benchmark_report.pdf": b"%PDF-",
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    digest.update(path.read_bytes())
    return digest.hexdigest()


def has_internal_planning_reference(text: str, may_hold) -> bool:
    if any(STORY_ID.match(text, start.start()) for start in STORY_ID_START.finditer(text)):
        return True
    return may_hold("internal", "sprint", "stories", "qa/") and PLANNING_WORDS.search(text) is not None


def text_hygiene_failures(relative: str, text: str, *, preserved_reference: bool = False) -> list[str]:
    """Return locations/categories only: never print a detected credential.

    Most files hold none of the words that a pattern needs, so those are looked for first and the pattern
    itself runs only where one is found. The result is that of running every pattern on every file.
    """
    lowered = None if any(letter in text for letter in UNUSUAL_LETTERS) else text.lower()

    def may_hold(*words: str) -> bool:
        return lowered is None or any(word in lowered for word in words)

    failures = [f"{label} pattern: {relative}" for label, pattern in SECRET_PATTERNS.items()
                if any(word in text for word in SECRET_WORDS[label]) and pattern.search(text)]
    if may_hold("users", "home") and any(pattern.search(text) for pattern in ABSOLUTE_USER_PATH_PATTERNS):
        failures.append(f"absolute user path: {relative}")
    # Audited historical replay sources retain their original environment
    # vocabulary. Only the two collector entry points also filter those names.
    replay_entry = relative in {"tools/femm_reference/e_producer.py", "tools/benchmark_suite/positions.py"}
    if re.search(r"OPEN(?:_?EM)_", text) and not (preserved_reference or replay_entry):
        failures.append(f"legacy environment prefix: {relative}")
    if not preserved_reference and has_internal_planning_reference(text, may_hold):
        failures.append(f"internal planning reference: {relative}")
    # Legal attribution must survive cleanup; this exception is deliberately
    # limited to the two reviewed licensing documents.
    if relative not in {"LICENSE", "THIRD_PARTY_NOTICES.md"} and "@" in text and PERSONAL_EMAIL.search(text):
        failures.append(f"personal contact address: {relative}")
    return failures


def preserved_reference_sources(root: Path) -> tuple[set[str], list[str]]:
    """Permit legacy replay vocabulary only in verified, optional snapshots.

    Credential, personal-path and personal-contact checks still apply to every
    file. The active backend and installed package retain their existing rules.
    """
    adapter = root / "tools/femm_reference"
    manifest = adapter / "source-manifest.json"
    if not manifest.is_file():
        return set(), []
    sources, failures = set(), []
    for name, entry in json.loads(manifest.read_text(encoding="utf-8"))["files"].items():
        path = (adapter / name).resolve()
        if not path.is_relative_to(adapter.resolve()) or not path.is_file() or sha256(path) != entry["sha256"]:
            failures.append(f"reference source changed or missing: {name}")
        elif name.startswith("_vendor/"):
            sources.add("tools/femm_reference/" + name)
    return sources, failures


def png_hygiene_failures(relative: str, path: Path) -> list[str]:
    from PIL import Image

    try:
        with Image.open(path) as picture:
            metadata = dict(picture.info)
            picture.verify()
    except Exception:
        return [f"invalid publication PNG: {relative}"]
    failures = []
    for key, value in metadata.items():
        if key.lower() not in {"software", "dpi", "gamma", "srgb", "chromaticity", "transparency", "aspect"}:
            failures.append(f"unreviewed image identity metadata: {relative}")
        if isinstance(value, (str, bytes)):
            decoded = value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value
            failures.extend(text_hygiene_failures(relative, decoded))
    return failures


def pdf_link_is_local(uri: str) -> bool:
    scheme = re.match(r"([A-Za-z][A-Za-z0-9+.-]*):", uri)
    if scheme and len(scheme.group(1)) > 1:  # a single letter is a drive, not a scheme
        local = scheme.group(1).lower() not in PDF_LINK_SCHEMES
    else:
        local = bool(scheme) or uri.startswith(("/", "\\", "~"))
    return local or any(pattern.search(uri) for pattern in ABSOLUTE_USER_PATH_PATTERNS)


def pdf_hygiene_failures(relative: str, path: Path) -> list[str]:
    """Check link annotations; name pages only, so a detected path never reaches the log."""
    try:
        from pypdf import PdfReader
    except ImportError:
        return [f"pypdf is needed to check PDF links (pip install -e '.[dev]'): {relative}"]

    def resolved(dictionary, key):
        value = dictionary.get(key)  # pypdf resolves indirect objects on [] only
        return None if value is None else value.get_object()

    pages = []
    try:
        for number, page in enumerate(PdfReader(path).pages, 1):
            for annotation in resolved(page, "/Annots") or []:
                pending, seen = [resolved(annotation.get_object(), "/A")], set()
                while pending:
                    action = pending.pop()
                    if action is None or id(action) in seen:  # /Next chains may loop
                        continue
                    seen.add(id(action))
                    if isinstance(action, list):
                        pending.extend(item.get_object() for item in action)
                        continue
                    kind = resolved(action, "/S")
                    if kind in PDF_FILE_ACTIONS or (kind == "/URI" and pdf_link_is_local(str(resolved(action, "/URI") or ""))):
                        pages.append(number)
                    pending.append(resolved(action, "/Next"))
    except Exception:
        return [f"invalid publication PDF: {relative}"]
    if pages:
        return [f"local file link in PDF: {relative} ({len(pages)} links, first on page {pages[0]})"]
    return []


def indexed_report_csvs(root: Path) -> set[str]:
    """Report CSVs of published evidence that the platform records no longer name.

    Evidence stays in the repository after the records advance to a newer
    candidate. Its results table is still report data, not a material curve,
    when it sits at the fixed report path of a ``qualification-<commit>``
    folder and that report's own index lists its exact bytes.
    """
    allowed = set()
    for path in root.glob("benchmarks/qualification-*/*/report/benchmark_results.csv"):
        if not re.fullmatch("qualification-[0-9a-f]{12}", path.parents[2].name):
            continue
        index = path.with_name("artifact_manifest.json")
        try:
            listed = json.loads(index.read_text(encoding="utf-8")).get(path.name)
        except (OSError, ValueError, AttributeError):
            continue
        if listed == sha256(path):
            allowed.add(path.relative_to(root).as_posix())
    return allowed


OUTPUT_FOLDERS = {
    ".git",
    "node_modules",
    "target",
    "dist-public-boundary",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".venv",
    "test-results",
    "playwright-report",
}


def snapshot_files(root: Path) -> dict[str, Path]:
    """Every file of the tree that belongs in the manifest, by its path. Folders of tools and builds are not entered."""

    def left_out(name: str) -> bool:
        return name in OUTPUT_FOLDERS or name.startswith(".venv-") or name.endswith(".egg-info")

    found = {}
    for folder, folders, names in os.walk(root):
        top = Path(folder) == root
        # build and dist: Python wheel build outputs (`pip install .`, `python -m build`), git-ignored.
        folders[:] = sorted(name for name in folders if not left_out(name) and not (top and name in {"build", "dist"}))
        for name in sorted(names):
            path = Path(folder, name)
            # .DS_Store is macOS Finder metadata: ignored by git, so it can never be published.
            if name in {"snapshot-manifest.json", ".DS_Store"} or left_out(name) or (top and name in {"build", "dist"}) or not path.is_file():
                continue
            found[path.relative_to(root).as_posix()] = path
    return found


def public_tree_failures(paths, manifest: dict) -> list[str]:
    """A public tree holds no private benchmark evidence, nor names it in its patch record."""

    failures = [f"private benchmark evidence in a public tree: {relative}" for relative in PRIVATE_EVIDENCE.private_paths(paths)]
    named = PRIVATE_EVIDENCE.private_paths({entry["path"] for entry in manifest.get("public_patches", [])})
    failures.extend(f"private benchmark evidence named in public_patches: {relative}" for relative in named)
    return failures


def claim_failures(relative: str, text: str, known=None) -> list[str]:
    """A public file never quotes a measured claim that is kept in the private repository.

    The claims are declared as fingerprints in tools/release/disclosure_fingerprints.json
    (tools/release/disclosures.py). Private evidence may hold them; --public-tree refuses
    such a file by its path.
    """

    if PRIVATE_EVIDENCE.is_private(relative):
        return []
    return (known or KNOWN_CLAIMS).failures(relative, text)


class FileRules(NamedTuple):
    """What the check of one file needs to know about the tree."""

    reference_sources: set[str]
    allowed_data_files: set[str]
    binary_signatures: dict[str, bytes]


def check_file(rules: FileRules, relative: str, path: Path) -> tuple[str, list[str]]:
    """The SHA-256 of one file and everything that is wrong with it. Each file is checked on its own, so several can be at the same time."""

    content = path.read_bytes()
    digest, failures = hashlib.sha256(content).hexdigest(), []
    parts = {part.lower() for part in Path(relative).parts}
    forbidden = sorted(parts & FORBIDDEN_PARTS)
    replay_solver = (relative in rules.reference_sources
                     and relative.startswith("tools/femm_reference/_vendor/e/backend/femm_solver/")
                     and forbidden == ["femm_solver"])
    if forbidden and not replay_solver:
        failures.append(f"forbidden path component {forbidden}: {relative}")
    if any(part.startswith("sprint") for part in parts):
        failures.append(f"forbidden sprint path: {relative}")
    if path.suffix.lower() in FORBIDDEN_SUFFIXES:
        failures.append(f"forbidden file type: {relative}")
    replay_curve = (relative in rules.reference_sources and relative in {
        "tools/femm_reference/_vendor/e/materials/electrical-steel/M350-50A.csv",
        "tools/femm_reference/_vendor/f/backend/_data/materials/electrical-steel/M350-50A.csv",
    })
    if path.suffix.lower() == ".csv" and relative not in rules.allowed_data_files and not replay_curve:
        failures.append(f"unreviewed material or fixture CSV: {relative}")
    allowed_signature = rules.binary_signatures.get(relative)
    if allowed_signature is not None:
        if not content.startswith(allowed_signature):
            failures.append(f"invalid allowlisted binary signature: {relative}")
        if path.suffix.lower() == ".png":
            failures.extend(png_hygiene_failures(relative, path))
        else:
            if not content.rstrip().endswith(b"%%EOF"):
                failures.append(f"incomplete allowlisted PDF: {relative}")
            failures.extend(pdf_hygiene_failures(relative, path))
        return digest, failures
    try:
        text = content.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
    except UnicodeDecodeError:
        failures.append(f"unexpected binary file: {relative}")
        return digest, failures
    failures.extend(claim_failures(relative, text))
    failures.extend(text_hygiene_failures(relative, text, preserved_reference=relative in rules.reference_sources))
    if relative.startswith("backend/") and path.suffix == ".py":
        try:
            tree = ast.parse(text, filename=relative)
        except SyntaxError as exc:
            failures.append(f"Python syntax error in {relative}: {exc}")
        else:
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if node.module.startswith(("backend.femm", "backend.cloud")):
                        failures.append(f"private backend import in {relative}: {node.module}")
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if alias.name.startswith(("backend.femm", "backend.cloud")):
                            failures.append(
                                f"private backend import in {relative}: {alias.name}"
                            )
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if "femm" in node.name.lower():
                        failures.append(
                            f"private compatibility definition in {relative}: {node.name}"
                        )
                elif isinstance(node, ast.Attribute) and node.attr == "debug":
                    failures.append(f"private debug model access in {relative}:{node.lineno}")
    if relative.startswith("solvers/magneto2d/src/") and path.suffix == ".rs":
        for marker in FORBIDDEN_RUST_RUNTIME_MARKERS:
            if marker in text:
                failures.append(f"private Rust runtime marker {marker!r}: {relative}")
    return digest, failures


def check_files(rules: FileRules, files: dict[str, Path], workers: int) -> dict[str, tuple[str, list[str]]]:
    """``check_file`` for every file, by its path."""

    # The largest files first: one that starts last would keep the others waiting.
    names = sorted(files, key=lambda name: files[name].stat().st_size, reverse=True)
    paths = [files[name] for name in names]
    check = functools.partial(check_file, rules)
    if workers < 2:
        return dict(zip(names, map(check, names, paths)))
    with ProcessPoolExecutor(workers) as pool:
        return dict(zip(names, pool.map(check, names, paths, chunksize=8)))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--publication", action="store_true")
    parser.add_argument("--public-tree", action="store_true",
                        help="also refuse private benchmark evidence (tools/release/private_evidence.py): the public export check")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    manifest = json.loads((root / "snapshot-manifest.json").read_text(encoding="utf-8"))

    expected = {entry["path"]: entry for entry in manifest["files"]}
    # Newly registered compact reports are publication data, not new material
    # curves. Only the exact report CSV named by a platform record is allowed.
    registered_csv = set()
    for record_path in (root / "benchmarks/records").glob("*.json"):
        record = json.loads(record_path.read_text(encoding="utf-8"))
        source = record.get("source", "")
        if source.startswith("benchmarks/qualification-") and ".." not in Path(source).parts:
            registered_csv.add(source + "/benchmark_results.csv")
    registered_csv |= indexed_report_csvs(root)
    actual = snapshot_files(root)
    failures = []
    allowed_data_files = ALLOWED_DATA_FILES | registered_csv | (set() if args.public_tree else PRIVATE_EVIDENCE_DATA_FILES)
    binary_signatures = ALLOWED_BINARY_SIGNATURES | ({} if args.public_tree else PRIVATE_EVIDENCE_BINARY_SIGNATURES)
    if args.public_tree:
        failures.extend(public_tree_failures({*actual, *expected}, manifest))
    reference_sources, reference_failures = preserved_reference_sources(root)
    failures.extend(reference_failures)
    if set(actual) != set(expected):
        failures.append(f"manifest mismatch: missing={sorted(set(expected) - set(actual))}, unexpected={sorted(set(actual) - set(expected))}")
    checked = check_files(FileRules(reference_sources, allowed_data_files, binary_signatures), actual, min(4, os.cpu_count() or 1))
    failures.extend(f"hash mismatch: {relative}" for relative, entry in expected.items()
                    if relative in checked and checked[relative][0] != entry["sha256"])
    for relative in actual:
        failures.extend(checked[relative][1])

    for excluded in [
        "backend/cloud",
        "backend/femm_solver",
        "backend/models/diagnostics.py",
        "frontend/src/App.tsx",
        "frontend/src/main.tsx",
    ]:
        if (root / excluded).exists():
            failures.append(f"excluded path exists: {excluded}")

    cargo = (root / "solvers" / "magneto2d" / "Cargo.toml").read_text(encoding="utf-8")
    direct = {match.group(1) for match in re.finditer(r"^(serde|serde_json|rayon|faer)\s*=", cargo, re.MULTILINE)}
    if direct != {"serde", "serde_json", "rayon", "faer"}:
        failures.append(f"unexpected Rust direct dependency set: {sorted(direct)}")
    package = json.loads((root / "frontend" / "package.json").read_text(encoding="utf-8"))
    expected_frontend_runtime = {
        "react": "18.3.1",
        "react-dom": "18.3.1",
        "three": "0.183.2",
    }
    if package.get("dependencies") != expected_frontend_runtime:
        failures.append(f"unexpected frontend runtime dependencies: {package.get('dependencies')}")
    expected_frontend_dev = {
        "@playwright/test": "1.60.0",
        "@types/node": "24.19.2",
        "@types/react": "18.3.28",
        "@types/react-dom": "18.3.7",
        "@types/three": "0.183.1",
        "@vitejs/plugin-react": "4.7.0",
        "typescript": "5.6.3",
        "vite": "6.4.6",
    }
    if package.get("devDependencies") != expected_frontend_dev:
        failures.append(f"unexpected frontend development dependencies: {package.get('devDependencies')}")
    requirements = (root / "requirements.lock").read_text(encoding="utf-8")
    required_runtime_pins = {
        "fastapi==0.139.2",
        "gmsh==4.15.2",
        "charset-normalizer==3.4.9",
        "jsonschema-specifications==2025.9.1",
        "markdown-it-py==4.2.0",
        "mdurl==0.1.2",
        "meshio==5.3.5",
        "numpy==2.4.6",
        "numpy==2.5.4",
        "pillow==13.0.0",
        "pydantic==2.13.4",
        "pydantic==2.14.1",
        "pygments==2.20.0",
        "rich==15.0.0",
        "uvicorn==0.51.0",
    }
    missing_pins = sorted(pin for pin in required_runtime_pins if pin not in requirements)
    if missing_pins:
        failures.append(f"Python runtime lock is missing audited pins: {missing_pins}")
    notices = (root / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    required_notices = {
        "AMD, Copyright (c), 1996-2022",
        "COLAMD, Copyright 1998-2022",
        "COPYING.EIGEN.MPL2",
        "COPYING.LAPACK.BSD",
        "End of exception.",
        "Gmsh 4.15.2",
        "| meshio | 5.3.5 | MIT |",
        "| rich | 15.0.0 | MIT |",
        "Elmer FEM 26.2 (optional external program)",
        "ElmerSolver main library",
        "ElmerGrid, ElmerGUI, and most physical solver modules as GPL",
        "React 18.3.1",
        "three.js carries this notice:",
        "Copyright © 2010-2026 three.js authors",
        "Copyright (c) Facebook, Inc. and its affiliates.",
        "Copyright (c) 2015 Andres Suarez",
        "Copyright (c) 2014-2018 Simon Lydell",
        "Modelica Standard Library M350-50A material model",
        "Pillow's wheel is distributed under its MIT-CMU license",
        "Copyright (c) 1998-2025, Modelica Association and contributors",
    }
    missing_notices = sorted(term for term in required_notices if term not in notices)
    if missing_notices:
        failures.append(f"third-party notices are incomplete: {missing_notices}")

    if failures:
        print("TECHNICAL SNAPSHOT GATE FAILED", file=sys.stderr)
        print("\n".join(f"- {failure}" for failure in failures), file=sys.stderr)
        return 1
    print(f"technical snapshot gate passed ({len(actual)} manifest files)")

    if args.publication:
        blockers = []
        license_path = root / "LICENSE"
        if not license_path.is_file():
            blockers.append("root LICENSE is missing")
        else:
            license_text = license_path.read_text(encoding="utf-8")
            if "GNU AFFERO GENERAL PUBLIC LICENSE" not in license_text or "Version 3" not in license_text:
                blockers.append("root LICENSE is not the approved GNU AGPL version 3 text")
        pyproject = (root / "pyproject.toml").read_text(encoding="utf-8")
        if not re.search(r'^license\s*=\s*"AGPL-3\.0-or-later"$', pyproject, re.MULTILINE):
            blockers.append("Python metadata is not AGPL-3.0-or-later")
        if not re.search(r'^license\s*=\s*"AGPL-3\.0-or-later"$', cargo, re.MULTILINE):
            blockers.append("Magneto2D metadata is not AGPL-3.0-or-later")
        frontend_package = json.loads((root / "frontend" / "package.json").read_text(encoding="utf-8"))
        if frontend_package.get("license") != "AGPL-3.0-or-later":
            blockers.append("frontend metadata is not AGPL-3.0-or-later")
        if not (root / "TRADEMARKS.md").is_file():
            blockers.append("separate coilEM trademark reservation is missing")
        readme = (root / "README.md").read_text(encoding="utf-8")
        readme_screenshot = "docs/images/coilem-landing-page.png"
        if readme_screenshot not in readme or not (root / readme_screenshot).is_file():
            blockers.append("README landing-page screenshot is missing")
        if not (root / "requirements.lock").is_file() or not (root / "THIRD_PARTY_NOTICES.md").is_file():
            blockers.append("audited dependency lock or third-party notices are not present")
        material_source = (root / "solvers" / "magneto2d" / "src" / "materials.rs").read_text(encoding="utf-8")
        solve_source = (root / "solvers" / "magneto2d" / "src" / "solve" / "mod.rs").read_text(encoding="utf-8")
        if not (root / "MATERIALS.md").is_file():
            blockers.append("material assumptions and sources are not documented")
        material_files = {
            path.relative_to(root).as_posix()
            for path in (root / "materials").rglob("*")
            if path.is_file()
        }
        if material_files != {path for path in ALLOWED_DATA_FILES if path.startswith("materials/")}:
            blockers.append(f"unexpected public material data set: {sorted(material_files)}")
        if any(term in material_source for term in ["DEFAULT_STEINMETZ_KH", "steel_loss_coefficients"]):
            blockers.append("unsourced grade-specific core-loss coefficients remain")
        if "compute_stator_core_loss(" in solve_source:
            blockers.append("public solve still computes grade-specific core loss")
        shared_solver_source = "\n".join(
            path.read_text(encoding="utf-8")
            for path in [
                root / "backend" / "solver" / "__init__.py",
                root / "backend" / "solver" / "_helpers.py",
            ]
        )
        if re.search(r"(?:from|import)\s+backend\.femm", shared_solver_source):
            blockers.append("shared solver source still contains lazy private FEMM compatibility imports")
        public_frontend_files = {
            "index.html",
            "main.tsx",
            "App.tsx",
            "PublicLanding.tsx",
            "api.ts",
            "styles.css",
        }
        public_frontend = root / "frontend" / "src" / "public"
        missing_frontend = sorted(
            name for name in public_frontend_files if not (public_frontend / name).is_file()
        )
        if missing_frontend:
            blockers.append(f"composed visual public frontend is incomplete: {missing_frontend}")
        landing_assets = {
            "Landing3DPreview.tsx",
            "hero_b_heatmap_36s40p.compact.json",
            "hero_field_36s40p.compact.json",
            "hero_mesh_36s40p.compact.json",
        }
        landing_root = root / "frontend" / "src" / "components" / "landing-3d"
        missing_landing_assets = sorted(
            name for name in landing_assets if not (landing_root / name).is_file()
        )
        if missing_landing_assets:
            blockers.append(f"coilEM landing visualization is incomplete: {missing_landing_assets}")
        if blockers:
            print("PUBLICATION GATE BLOCKED", file=sys.stderr)
            print("\n".join(f"- {blocker}" for blocker in blockers), file=sys.stderr)
            return 2
        print("publication content gate passed; numerical, browser and maintainer signoff remain separate")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
