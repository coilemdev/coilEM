"""Choose the CI jobs and test groups for a change. Unknown paths and missing history run everything.

There are two lanes. An ordinary pull request takes the quick one: Linux and Windows, and what the
change can break. Nightly and manual runs, release branches, their pull requests and changes that
cannot be read take the full one: every check on every system. main has no run after a merge.

Qualification deliberately has its own, independent physics/evidence gate.
"""
from __future__ import annotations

import functools
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from tools import ci_test_groups

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which('git') or 'git'
CHECKS = ('runtime', 'cancellation', 'frontend', 'browser', 'native', 'audit')
LINUX, WINDOWS, MACOS = 'ubuntu-24.04', 'windows-latest', 'macos-latest'
QUICK_ENVIRONMENTS = [(LINUX, '3.11'), (WINDOWS, '3.11')]
# GitHub often has no free Mac, so no pull request but a release waits for one (docs/CI.md).
FULL_ENVIRONMENTS = [*QUICK_ENVIRONMENTS, (MACOS, '3.11'), (LINUX, '3.15')]
DOC_FILES = {'LICENSE', 'NOTICE', 'CITATION.cff', '.gitattributes', '.gitignore', 'snapshot-manifest.json'}

# All Python tests took 23 and 34 minutes on Linux and Windows in the public run of 30 December 2026, and 17 on
# macOS three days earlier, with two workers in one job. The groups aim at this many minutes of tests each.
SUITE_MINUTES = {LINUX: 22.7, WINDOWS: 34.3, MACOS: 17.1}
GROUP_MINUTES = 2.0
# GitHub runs this many of our jobs at a time, and the others wait. With these most groups, the browser groups and
# the single jobs of a pull request, none has to: one group more would make each group shorter and the whole longer.
JOBS_AT_A_TIME = 20
MOST_GROUPS = {LINUX: 3, WINDOWS: 5, MACOS: 4}
MOST_LONG_GROUPS = 2

# These run a second time on the Python of the original invalid-handle failure (#234).
CANCELLATION_TESTS = (
    'tests/test_process_pool_cancellation.py', 'tests/test_windows_field_frame_pool.py', 'tests/test_windows_mesh_pool.py',
    'tests/test_field_frame_locality.py', 'tests/test_field_frame_pipeline.py', 'tests/test_parallel_fallback_solves.py',
    'tests/test_launcher_shutdown.py', 'tests/test_solve_profile.py',
)

# Each group owns its backend; concurrent solves in one app are unsupported. The tests that solve a motor, or draw
# one in 3D during a solve, have groups of their own. Everything else, whatever its file, is in the shares, so a new
# test file cannot be forgotten.
_PLAYWRIGHT = 'npx playwright test --config playwright.public.config.ts'
_MAP = 'runs a standalone torque.speed map from Analysis'
_SOLVES = {
    'release-rehearsal': 'reopens a design, completes Standard sine and six-step runs|rejects an untrusted-origin simple cancel POST'
                         '|loads every bundled example as the geometry|meshes a design made for Gmsh with MagnetoMesh',
    'solves-1': 'loads both exact Pyleecan Prius cases|shows the cogging swing and exports a report'
                '|a partial loaded sweep keeps its averaging warning',
    'solves-2': 'opens the robot-joint motor in 3D|runs standalone |cut magnets reach the solve request'
                '|a very small magnet resistivity stays|the 3D view opened during a solve works',
}
# Playwright deals the other tests out by their number and in the order of the files, and some take twenty times as
# long as others. So each share gets as many tests as fill the same time; `python -m tools.ci_test_groups browser`
# works the numbers out from the logs of a run. They only set the proportions: a test added later is still in a share.
_SHARE_SIZES = (44, 70, 16, 28)
_REST = f'{_PLAYWRIGHT} --grep-invert "{"|".join([_MAP, *_SOLVES.values()])}"'
QUICK_BROWSER_GROUPS = [
    *({'suite': suite, 'command': f'{_PLAYWRIGHT} --grep "{titles}"'} for suite, titles in _SOLVES.items()),
    *({'suite': f'workflows-{i}', 'command': f'PWTEST_SHARD_WEIGHTS={":".join(map(str, _SHARE_SIZES))} {_REST} --shard={i}/{len(_SHARE_SIZES)}'}
      for i in range(1, len(_SHARE_SIZES) + 1)),
]
QUICK_BROWSER_GROUPS[2]['command'] += ' && npx playwright test --config playwright.performance-harness.config.ts'
# The torque-speed map solves for minutes. The quick lane runs it when the change can move a solved number,
# and the full lane always does.
BROWSER_GROUPS = [*QUICK_BROWSER_GROUPS, {'suite': 'speed-map', 'command': f'{_PLAYWRIGHT} --grep "{_MAP}"'}]


@functools.lru_cache(maxsize=None)
def _opened(text: str) -> frozenset[str]:
    """What one frontend file opens outside frontend/. Kept by its text, so a changed file is searched again."""
    return frozenset(re.findall(r'''(?:\.\./)+((?:backend|coilem|docs|tools|tests/fixtures)/[\w./-]+)''', text))


def _frontend_reads(root: Path) -> set[str]:
    """Files outside frontend/ that its scripts, tests or sources open."""
    found: set[str] = set()
    for folder in ('scripts', 'tests', 'src'):
        for path in (root / 'frontend' / folder).rglob('*'):
            if path.suffix in {'.mjs', '.js', '.ts', '.tsx'}:
                found.update(_opened(path.read_text(encoding='utf-8', errors='replace')))
    return found


def _reads(paths: list[str], opened: set[str]) -> bool:
    return any(path == name or path.startswith(name.rstrip('/') + '/') for path in paths for name in opened)


# These show, store, send or start things and leave the result of a solved motor alone. Every other file of backend/
# and coilem/, a new one included, counts as able to change a number. backend/benchmark_suite/physics.py is no
# measure for this: it lists what a benchmark record depends on, and leaves out MagnetoMesh and the efficiency map.
QUIET_BACKEND = {f'backend/{name}.py' for name in (
    'benchmark_suite/grid_pdf', 'benchmark_suite/grid_picture', 'benchmark_suite/grid_times', 'benchmark_suite/hardware',
    'benchmark_suite/report', 'benchmark_suite/share', 'client/_cli', 'client/_errors', 'crash_report', 'export_safety',
    'input_advisories', 'launcher', 'learning_progress', 'local_file_safety', 'local_log', 'local_paths', 'logging_utils',
    'performance_report', 'platform_info', 'public_main', 'public_policy', 'public_report', 'public_routes/runs',
    'public_routes/tutorials', 'public_security', 'public_ui', 'report_numbers', 'running_map_report', 'self_upgrade',
    'thermal_reporting', 'tutorial_coil_field', 'tutorial_fields', 'update_check', 'upgrade_steps',
)}


def can_move_a_number(paths: list[str]) -> bool:
    """Whether the change can reach a solved number. Only what is known to leave the numbers alone says no."""
    return any(
        not (path in QUIET_BACKEND or path in DOC_FILES or path.endswith('.md') or path.startswith(('frontend/', 'tests/', 'tools/', '.github/')))
        for path in paths
    )


# Reading every module takes seconds, and one run of this program asks more than once.
_graph = functools.lru_cache(maxsize=1)(ci_test_groups.Graph)


def python_tests(paths: list[str], root: Path = ROOT) -> list[str]:
    """The Python test files that a change to these paths can break; all of them when that is not certain."""
    everything = ci_test_groups.test_files(root)
    chosen: set[str] = set()
    for path in paths:
        if path in DOC_FILES or path.endswith('.md'):
            continue
        if path.startswith('frontend/'):
            chosen.update(test for test in everything if re.search(r'''["'/]frontend\b''', (root / test).read_text(encoding='utf-8')))
        elif path.startswith(('tools/', 'tests/')) and path.endswith('.py'):
            tests = _graph(root).tests_for(path)
            if tests is None:
                return everything
            chosen.update(tests)
        else:
            # The modules of backend/ reach one another through late imports, so any of them can break any test.
            return everything
    return sorted(chosen)


def long_tests(paths: list[str], files: list[str], root: Path = ROOT) -> list[str]:
    """The long tests to run before the merge: all when a number can move, else those of a changed test file
    and those whose file names a changed module."""
    everything = ci_test_groups.long_tests(files, root)
    if can_move_a_number(paths):
        return everything
    changed = [path for path in paths if path.startswith(('backend/', 'tests/', 'tools/'))]
    if not changed:
        return []
    modules = {Path(path).parent.name if Path(path).stem == '__init__' else Path(path).stem for path in changed}
    names = re.compile(r'\b(?:' + '|'.join(re.escape(module) for module in sorted(modules)) + r')\b')
    return [test for test in everything
            if (file := test.split('::')[0]) in changed or names.search((root / file).read_text(encoding='utf-8'))]


def python_matrix(files: list[str], long: list[str], environments: list[tuple[str, str]], long_on: tuple[str, ...], root: Path = ROOT) -> dict:
    """The Python test jobs: groups of files without their long tests, and on ``long_on`` groups of the long tests."""
    everything = ci_test_groups.test_files(root)
    ordinary = ci_test_groups.ordinary_files(files, root)
    include = []
    for system, python in environments:
        times = ci_test_groups.read_times(root, system)
        suite = ci_test_groups.estimate([*everything, *ci_test_groups.long_tests(everything, root)], times)
        for tests, most, kind in ((ordinary, MOST_GROUPS[system], ''), (long if system in long_on else [], MOST_LONG_GROUPS, 'long ')):
            if not tests:
                continue
            minutes = sum(suite[test] for test in tests) / sum(suite.values()) * SUITE_MINUTES[system]
            groups = ci_test_groups.split(tests, min(most, max(1, math.ceil(minutes / GROUP_MINUTES))), times)
            include += [
                {'os': system, 'python': python, 'group': f'{kind}{number} of {len(groups)}',
                 'id': f'{python}-{kind.strip()}{number}', 'smoke': number == 1 and not kind,
                 'marks': ci_test_groups.LONG_MARK if kind else f'not {ci_test_groups.LONG_MARK}',
                 'workers': 2 if kind or system == MACOS else 4, 'files': ' '.join(group)}
                for number, group in enumerate(groups, 1)
            ]
    return {'include': include}


def select(paths: list[str] | None, *, full: bool = False, root: Path = ROOT) -> dict:
    full = full or paths is None
    selected = set(CHECKS) if full else set()
    for path in paths or []:
        if path.startswith('frontend/'):
            selected.update(('runtime', 'frontend', 'browser'))
        elif path.startswith('solvers/'):
            selected.update(('runtime', 'browser', 'native', 'audit'))
        elif path.startswith(('backend/', 'coilem/')):
            selected.update(('runtime', 'browser'))
        elif path.startswith('tests/fixtures/'):
            selected.update(('runtime', 'frontend', 'browser', 'native'))
        elif path.startswith(('tests/', 'tools/')):
            selected.add('runtime')
        elif path in DOC_FILES or path.endswith('.md'):
            # Publication and qualification still check these independently.
            continue
        else:
            selected.update(CHECKS)
    if not full and _reads(paths or [], _frontend_reads(root)):
        selected.add('frontend')
    files = ci_test_groups.test_files(root) if full else python_tests(paths or [], root)
    if not files:
        selected.discard('runtime')
    if 'runtime' in selected and set(files) & set(CANCELLATION_TESTS):
        selected.add('cancellation')
    environments = FULL_ENVIRONMENTS if full else QUICK_ENVIRONMENTS
    matrix: dict = {'include': []}
    if 'runtime' in selected:
        long = ci_test_groups.long_tests(files, root) if full else long_tests(paths or [], files, root)
        # One system before the merge, every system after it.
        matrix = python_matrix(files, long, environments, (LINUX, WINDOWS, MACOS) if full else (LINUX,), root)
    return {
        'lane': 'full' if full else 'quick',
        **{name: name in selected for name in CHECKS},
        'macos': any(entry['os'] == MACOS for entry in matrix['include']),
        **{f'runtime_{name}': {'include': [entry for entry in matrix['include'] if entry['os'] == system]}
           for name, system in (('linux', LINUX), ('windows', WINDOWS), ('macos', MACOS))},
        'native_systems': [system for system, python in environments if python == '3.11'],
        'browser_matrix': {'include': BROWSER_GROUPS if full or can_move_a_number(paths or []) else QUICK_BROWSER_GROUPS},
        'cancellation_tests': ' '.join(CANCELLATION_TESTS),
    }


def changed_paths(root: Path, base: str, head: str, *, pull_request: bool) -> list[str] | None:
    # Event SHAs only; a deleted branch, first push or incomplete history is full coverage.
    if not all(re.fullmatch(r'[0-9a-f]{40,64}', sha) and set(sha) != {'0'} for sha in (base, head)):
        return None
    try:
        diff = subprocess.check_output(
            [GIT, 'diff', '--name-only', '--no-renames', '-z', f'{base}{"..." if pull_request else ".."}{head}'],
            cwd=root, stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return None
    return [os.fsdecode(name) for name in diff.split(b'\0') if name]


def plan(event_name: str, event: dict, root: Path = ROOT) -> dict:
    head = event.get('pull_request', {}).get('head', {})
    if event_name != 'pull_request' or head.get('ref', '').startswith('release/'):
        return select(None, full=True, root=root)
    base = event['pull_request'].get('base', {}).get('sha', '')
    return select(changed_paths(root, base, head.get('sha', ''), pull_request=True), root=root)


def without_a_time(root: Path = ROOT) -> list[str]:
    """The test files and long tests with no recorded time. The groups count each as an average one."""
    files = [file for file in ci_test_groups.test_files(root) if file.count('/') == 1]  # only these are recorded
    names = {*ci_test_groups.ordinary_files(files, root), *ci_test_groups.long_tests(files, root)}  # as the times are recorded
    return sorted(names - ci_test_groups.read_times(root).keys())


def main() -> None:
    event = json.loads(Path(os.environ['GITHUB_EVENT_PATH']).read_text(encoding='utf-8'))
    result = plan(os.environ['GITHUB_EVENT_NAME'], event)
    values = {key: value if isinstance(value, str) else json.dumps(value, separators=(',', ':')) for key, value in result.items()}
    with Path(os.environ['GITHUB_OUTPUT']).open('a', encoding='utf-8') as output:
        output.write(''.join(f'{key}={value}\n' for key, value in values.items()))
    print(json.dumps(result, indent=2))
    if missing := without_a_time():
        print(f'::warning file={ci_test_groups.TIMES_FILE}::No recorded time, so the groups may be uneven: {", ".join(missing)}',
              file=sys.stderr)


if __name__ == '__main__':
    main()
