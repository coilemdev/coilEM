"""Pick the Python tests a change can break, and split them into groups of equal time.

    python -m tools.ci_test_groups changed --base origin/main
    python -m tools.ci_test_groups show --junit junit.xml
    python -m tools.ci_test_groups record --system windows-latest --logs windows-1.log windows-2.log
    python -m tools.ci_test_groups browser --shares 4 --logs workflows-1.log workflows-2.log

``changed`` prints the test files that the difference to ``--base`` can break, ready for pytest.
``show`` prints the time of every test file, and of every long test, of a run with ``--junitxml``. Every group of
the CI does this at its end. ``record`` stores these times, from the logs of the groups or from the runs themselves;
the groups of ``tools/ci_plan.py`` are balanced with them. A test that is in several logs counts with its mean time:
one of GitHub's computers can take half as long again as another, so record more than one run.
The common times come from Linux, without ``--system``. The same test can take twice as long on one system and half as
long on another, so another system can have its own times. Where one is missing, the common time stands in, at the
pace of that system. Without the file, the size of a test file does. A new record replaces the times of the tests it
ran and keeps the others.
``browser`` prints how many browser tests each share of ``tools/ci_plan.py`` needs for the same time. It reads the
logs of the ``workflows-…`` jobs of one run, in the order of their numbers.

A long test carries ``@pytest.mark.weekly``. The quick lane runs it only when the change can move a solved
number. The groups hold such a test by itself, so that one file full of them does not become one long job.

The choice reads source text only and errs towards running more. A test file depends on every
repository module that it, or a module it reaches, imports or names: in an import statement, in
a string such as ``"backend.launcher"`` or ``"tools/x.py"``, or as a folder (``ROOT / "backend"``).
A test that walks repository folders depends on every module. A path that is not a Python module
known to this graph, a deleted file, and a module that no test reaches select every test.
The modules of backend/ reach one another through late imports. ``tools/ci_plan.py`` therefore runs
every test for a change there and asks this graph about tools/ and tests/ only.
"""
from __future__ import annotations

import argparse
import ast
import functools
import json
import re
import subprocess
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TIMES_FILE = "tools/ci_test_times.json"
PACKAGES = ("backend", "coilem", "tools")
SKIPPED_FOLDERS = ("tools/femm_reference/_vendor/",)

_DOTTED = re.compile(r"\b(?:backend|coilem|tools|tests)(?:\.\w+)+")
_PATH = re.compile(r"\b(?:backend|coilem|tools|tests)(?:[/\\]+\w+)+(?:\.py)?")
_FROM = re.compile(r"\bfrom\s+((?:backend|coilem|tools|tests)(?:\.\w+)*)\s+import\s+\(?([\w\s,]+)")
_JOINED = re.compile(r"""["'](backend|coilem|tools)["']((?:\s*/\s*["'][\w./]+["'])*)""")
_COMPUTED = re.compile(r"\b(backend|coilem|tools)[./]\{")
_WALKS = ("rglob", "glob", "iterdir", "walk")


LONG_MARK = "weekly"
SHOWN = "Seconds per test file: "


def test_files(root: Path = ROOT) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in (root / "tests").rglob("test_*.py"))


def _is_long(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    return any(ast.unparse(decorator).split("(")[0] == f"pytest.mark.{LONG_MARK}" for decorator in function.decorator_list)


@functools.lru_cache(maxsize=None)
def _read_marks(text: str) -> tuple[tuple[str, ...], bool]:
    """The long tests in the text of a test file, and whether it holds a test that is not long."""
    if f"mark.{LONG_MARK}" not in text:
        return (), True
    tree = ast.parse(text)
    functions = (ast.FunctionDef, ast.AsyncFunctionDef)
    return (
        tuple(node.name for node in tree.body if isinstance(node, functions) and _is_long(node)),
        any(isinstance(node, functions) and node.name.startswith("test") and not _is_long(node) for node in ast.walk(tree)),
    )


def long_tests(files: list[str], root: Path = ROOT) -> list[str]:
    """The long tests of these files, as pytest names them: ``tests/test_x.py::test_y``."""
    return sorted(f"{file}::{name}" for file in files for name in _read_marks((root / file).read_text(encoding="utf-8"))[0])


def ordinary_files(files: list[str], root: Path = ROOT) -> list[str]:
    """The files that hold at least one test that is not long."""
    return [file for file in files if _read_marks((root / file).read_text(encoding="utf-8"))[1]]


def _modules(root: Path) -> list[str]:
    found = {
        path.relative_to(root).as_posix()
        for folder in (*PACKAGES, "tests")
        for path in (root / folder).rglob("*.py")
        if "__pycache__" not in path.parts
    }
    return sorted(path for path in found if not path.startswith(SKIPPED_FOLDERS))


def _walks_the_repository(nodes: list[ast.AST]) -> bool:
    """Whether the code lists files below a constant or root folder, as opposed to a temporary one."""
    # Most files do not hold the word, and looking for it in every call is slow.
    lists_files = any(isinstance(node, ast.Constant) and node.value == "ls-files" for node in nodes)
    for node in nodes:
        if not isinstance(node, ast.Call):
            continue
        if lists_files and any(isinstance(arg, ast.Constant) and arg.value == "ls-files" for arg in ast.walk(node)):
            return True
        if not (isinstance(node.func, ast.Attribute) and node.func.attr in _WALKS):
            continue
        for name in ast.walk(node):
            if isinstance(name, ast.Name) and (name.id.isupper() or "root" in name.id.lower() or name.id == "__file__"):
                return True
    return False


def _strings(nodes: list[ast.AST]) -> list[str]:
    """Every string in the code, without the docstrings."""
    documented = (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    docstrings = {
        id(node.body[0].value) for node in nodes
        if isinstance(node, documented) and node.body and isinstance(node.body[0], ast.Expr)
    }
    return [node.value for node in nodes
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings]


class Graph:
    """Which repository modules each module of a checkout can reach."""

    def __init__(self, root: Path = ROOT):
        self.root = root
        self.modules = _modules(root)
        self._known = set(self.modules)
        self.walkers: set[str] = set()
        # ``runs`` edges are followed further. A file that production code only names, for
        # example to hash it, counts as a dependency of that code but is not followed.
        self.runs: dict[str, set[str]] = {}
        self.names: dict[str, set[str]] = {}
        for path in self.modules:
            self.runs[path], self.names[path] = self._references(path)

    def _resolve(self, parts: list[str], least: int = 1) -> set[str]:
        """The module, or the modules of the folder, that the longest known part of a name means.

        ``least`` is the number of parts that must be known: a string like "coilem.com" is no module.
        """
        for length in range(len(parts), least - 1, -1):
            stem = "/".join(parts[:length])
            if stem + ".py" in self._known:
                return {stem + ".py", *self._packages(stem)}
            if stem + "/__init__.py" in self._known:
                return {stem + "/__init__.py", *self._packages(stem)}
            if length > 1 and (self.root / stem).is_dir():
                return self._folder(stem)
        return set()

    def _packages(self, stem: str) -> set[str]:
        folders = stem.split("/")
        return {init for size in range(1, len(folders)) if (init := "/".join(folders[:size]) + "/__init__.py") in self._known}

    def _folder(self, stem: str) -> set[str]:
        return {path for path in self.modules if path.startswith(stem + "/")}

    def _references(self, path: str) -> tuple[set[str], set[str]]:
        text = (self.root / path).read_text(encoding="utf-8")
        nodes = list(ast.walk(ast.parse(text)))
        runs: set[str] = set()
        named: set[str] = set()
        for node in nodes:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    runs |= self._resolve(alias.name.split("."))
            elif isinstance(node, ast.ImportFrom):
                base = node.module.split(".") if node.module else []
                if node.level:
                    base = [*path.split("/")[: -node.level], *base]
                for alias in node.names:
                    runs |= self._resolve([*base, alias.name])
        for string in _strings(nodes):
            for match in _DOTTED.finditer(string):
                runs |= self._resolve(match.group().split("."), least=2)
            for match in _FROM.finditer(string):
                for name in re.findall(r"\w+", match.group(2)):
                    runs |= self._resolve([*match.group(1).split("."), name])
            for match in _PATH.finditer(string):
                named |= self._resolve(re.split(r"[/\\]+", match.group().removesuffix(".py")), least=2)
        if path.startswith("tests/"):
            # A test may start a script it names, and may read a whole folder.
            runs |= named
            for match in _JOINED.finditer(text):
                parts = [match.group(1), *(part for part in re.split(r"\W+", match.group(2)) if part)]
                parts = parts[:-1] if parts[-1] == "py" else parts
                runs |= self._folder(parts[0]) if len(parts) == 1 else self._resolve(parts)
        for match in _COMPUTED.finditer(text):
            runs |= self._folder(match.group(1))
        if _walks_the_repository(nodes):
            self.walkers.add(path)
        return runs - {path}, named - {path}

    @functools.cache
    def reached(self, path: str) -> frozenset[str]:
        seen = {path}
        queue = [path]
        while queue:
            for target in self.runs[queue.pop()]:
                if target not in seen:
                    seen.add(target)
                    queue.append(target)
        return frozenset(seen.union(*(self.names[module] for module in seen)))

    def tests_for(self, path: str) -> list[str] | None:
        """The test files a changed module can break, or None when only running all of them is safe."""
        if path not in self._known or path == "tests/conftest.py":
            return None
        chosen = [test for test in test_files(self.root) if path in self.reached(test) or test in self.walkers]
        if not any(path in self.reached(test) for test in chosen):
            return None
        return chosen


def read_times(root: Path = ROOT, system: str | None = None) -> dict[str, float]:
    """The recorded seconds of every test file, without its long tests, and of every long test.

    The times of ``system`` go first. A test without one there gets its common time, times how much longer
    the other tests take on ``system``. Until a run is recorded, the size of the file stands in.
    """
    path = root / TIMES_FILE
    if path.is_file():
        stored = json.loads(path.read_text(encoding="utf-8"))
        common, own = stored["seconds"], stored.get("systems", {}).get(system, {})
        shared = sum(common[name] for name in own if name in common)
        pace = sum(own[name] for name in own if name in common) / shared if shared else 1.0
        return {**{name: seconds * pace for name, seconds in common.items()}, **own}
    return {file: (root / file).stat().st_size / 1000 for file in test_files(root)}


def junit_times(path: Path, root: Path = ROOT) -> dict[str, float]:
    """Seconds per test file and per long test. Only files directly in tests/ are recorded."""
    known = {file.removesuffix(".py").replace("/", "."): file for file in test_files(root) if file.count("/") == 1}
    long = set(long_tests(list(known.values()), root))
    totals: dict[str, float] = {}
    for case in ElementTree.parse(path).iter("testcase"):  # written by the local pytest run
        file = known.get(".".join(case.get("classname", "").split(".")[:2]))
        if file is None:
            continue
        test = f"{file}::{case.get('name', '').split('[')[0]}"
        name = test if test in long else file
        totals[name] = totals.get(name, 0.0) + float(case.get("time") or 0)
    return {name: round(seconds, 1) for name, seconds in sorted(totals.items())}


def shown_times(log: str) -> dict[str, float]:
    """The times that ``show`` printed into the log of one group."""
    lines = re.findall(re.escape(SHOWN) + r"(\{.*\})", log)
    if len(lines) != 1:  # the log of a whole run mixes the systems, and each has its own times
        raise ValueError(f"Need the log of one group, but this one holds the times of {len(lines)}")
    return json.loads(lines[0])


def mean_times(records: list[dict[str, float]]) -> dict[str, float]:
    """The times of several groups or runs as one record."""
    found: dict[str, list[float]] = {}
    for record in records:
        for name, seconds in record.items():
            found.setdefault(name, []).append(seconds)
    return {name: round(sum(values) / len(values), 1) for name, values in sorted(found.items())}


def merged_times(earlier: dict[str, float], times: dict[str, float], root: Path = ROOT) -> dict[str, float]:
    """``earlier`` with the new ``times``, without the tests that no longer exist."""
    files = test_files(root)
    known = {*files, *long_tests(files, root)}
    return dict(sorted({**{name: seconds for name, seconds in earlier.items() if name in known}, **times}.items()))


def estimate(files: list[str], times: dict[str, float]) -> dict[str, float]:
    """The recorded time of each file or long test; one without a time counts as an average one."""
    average = sum(times.values()) / len(times) if times else 1.0
    return {file: max(float(times.get(file, average)), 0.1) for file in files}


def split(files: list[str], count: int, times: dict[str, float]) -> list[list[str]]:
    """At most ``count`` groups of similar total time. A file, or a long test, is never split.

    Each group names its longest first. The tests start in this order, so that no long file is left for the end,
    when the other workers have nothing more to do.
    """
    if count < 1 or len(files) != len(set(files)):
        raise ValueError("Need a positive group count and unique files")
    seconds = estimate(files, times)
    groups: list[list[str]] = [[] for _ in range(min(count, len(files)))]
    totals = [0.0] * len(groups)
    for file in sorted(files, key=lambda name: (-seconds[name], name)):
        index = min(range(len(groups)), key=lambda i: (totals[i], i))
        groups[index].append(file)
        totals[index] += seconds[file]
    return groups


def browser_times(log: str) -> list[float]:
    """Seconds of each passed browser test, in the order in which Playwright's list reporter names them."""
    unit = {"ms": 0.001, "s": 1.0, "m": 60.0}
    return [float(value) * unit[name] for value, name in re.findall(r"✓ .*\(([\d.]+)(ms|s|m)\)$", log, re.M)]


def browser_shares(seconds: list[float], count: int) -> list[int]:
    """How many tests in a row each of ``count`` shares takes, so that the longest share is as short as possible."""
    if not 1 <= count <= len(seconds):
        raise ValueError("Need at least one browser test for each share")
    ends = [0.0]
    for value in seconds:
        ends.append(ends[-1] + value)
    # best[n] is the longest share, and the sizes, when the shares so far take the first n tests.
    best: list[tuple[float, list[int]]] = [(total, [n]) for n, total in enumerate(ends)]
    for share in range(2, count + 1):
        best = [
            min((max(best[start][0], ends[n] - ends[start]), [*best[start][1], n - start]) for start in range(share - 1, n))
            if n >= share else (float("inf"), [])
            for n in range(len(ends))
        ]
    return best[-1][1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    show = commands.add_parser("show", help="print the time of every test file and long test of a run")
    show.add_argument("--junit", type=Path, required=True)
    record = commands.add_parser("record", help="store the time of every test file and long test")
    source = record.add_mutually_exclusive_group(required=True)
    source.add_argument("--junit", type=Path, nargs="+")
    source.add_argument("--logs", type=Path, nargs="+", help="the logs of the Python jobs of one or more runs")
    record.add_argument("--system", help="the runner these times are from, such as ubuntu-24.04")
    browser = commands.add_parser("browser", help="print how many browser tests each share takes for equal times")
    browser.add_argument("--logs", type=Path, required=True, nargs="+", help="the logs of all workflows jobs of one run, in order")
    browser.add_argument("--shares", type=int, default=4)
    changed = commands.add_parser("changed", help="print the test files that your change can break")
    changed.add_argument("--base", default="origin/main")
    args = parser.parse_args(argv)
    if args.command == "show":
        print(SHOWN + json.dumps(junit_times(args.junit)))
        return 0
    if args.command == "record":
        times = mean_times([junit_times(path) for path in args.junit or []]
                           + [shown_times(path.read_text(encoding="utf-8")) for path in args.logs or []])
        path = ROOT / TIMES_FILE
        stored = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"seconds": times}
        if args.system:
            systems = stored.get("systems", {})
            systems[args.system] = merged_times(systems.get(args.system, {}), times, ROOT)
            stored["systems"] = dict(sorted(systems.items()))
        else:
            stored["seconds"] = merged_times(stored["seconds"], times, ROOT)
        path.write_text(json.dumps(stored, indent=2) + "\n", encoding="utf-8")
        print(f"{len(times)} test files and long tests, {sum(times.values()) / 60:.1f} minutes")
        return 0
    if args.command == "browser":
        seconds = [value for path in args.logs for value in browser_times(path.read_text(encoding="utf-8"))]
        sizes = browser_shares(seconds, args.shares)
        starts = [sum(sizes[:i]) for i in range(len(sizes))]
        print(f"{len(seconds)} tests, {sum(seconds) / 60:.1f} minutes")
        print("tests per share:", ", ".join(map(str, sizes)))
        print("seconds per share:", ", ".join(f"{sum(seconds[start:start + size]):.0f}" for start, size in zip(starts, sizes)))
        return 0
    from tools import ci_plan

    merge_base = subprocess.check_output([ci_plan.GIT, "merge-base", args.base, "HEAD"], cwd=ROOT, text=True).strip()
    names = subprocess.check_output([ci_plan.GIT, "diff", "--name-only", "--no-renames", "-z", merge_base], cwd=ROOT)
    names += subprocess.check_output([ci_plan.GIT, "ls-files", "--others", "--exclude-standard", "-z"], cwd=ROOT)
    paths = [name.decode() for name in names.split(b"\0") if name]
    print(" ".join(ci_plan.python_tests(paths)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
