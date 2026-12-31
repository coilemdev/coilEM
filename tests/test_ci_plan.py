"""Job selection must skip only proven unrelated jobs, including after renames."""
import json
import os
import re
import shutil
import subprocess
import sys
import textwrap

import pytest

from backend.benchmark_suite.physics import physics_sources
from tools import ci_plan, ci_test_groups

ALL_TESTS = ci_test_groups.test_files()
LONG_TESTS = ci_test_groups.long_tests(ALL_TESTS)


def grouped(result, system, marks='not weekly'):
    return [name for entry in result[f'runtime_{system}']['include'] if entry['marks'] == marks for name in entry['files'].split()]


def environments(result):
    return {(entry['os'], entry['python']) for system in ('linux', 'windows', 'macos') for entry in result[f'runtime_{system}']['include']}


@pytest.mark.parametrize('paths,expected', [
    (['frontend/src/public/App.tsx'], {'runtime', 'frontend', 'browser'}),
    (['frontend/package-lock.json'], {'runtime', 'frontend', 'browser'}),
    (['backend/public_policy.py'], {'runtime', 'cancellation', 'browser'}),
    (['backend/public_field_playback.py'], {'runtime', 'cancellation', 'frontend', 'browser'}),
    (['backend/client/reference_setups.json'], {'runtime', 'cancellation', 'frontend', 'browser'}),
    (['tests/test_ci_plan.py'], {'runtime'}),
    (['tests/test_launcher_shutdown.py'], {'runtime', 'cancellation'}),
    (['tests/fixtures/tooth_coil_layouts.json'], {'runtime', 'cancellation', 'frontend', 'browser', 'native'}),
    (['tools/physics_impact.py'], {'runtime'}),
    (['solvers/magneto2d/src/main.rs'], {'runtime', 'cancellation', 'browser', 'native', 'audit'}),
    (['pyproject.toml'], set(ci_plan.CHECKS)),
    (['requirements.lock'], set(ci_plan.CHECKS)),
    (['.github/workflows/ci.yml'], set(ci_plan.CHECKS)),
    (['README.md', 'docs/RELEASE_0_5_8.md', 'snapshot-manifest.json'], set()),
    (['benchmarks/af-v1.10/contract.json'], set(ci_plan.CHECKS)),
    (['docs/benchmarks/reference.py'], set(ci_plan.CHECKS)),
    (['new-code-directory/a.py'], set(ci_plan.CHECKS)),
    ([], set()),
    (None, set(ci_plan.CHECKS)),
    (['frontend/a.tsx', 'backend/b.py'], {'frontend', 'runtime', 'cancellation', 'browser'}),
])
def test_path_selection(paths, expected):
    result = ci_plan.select(paths)
    assert {name for name in ci_plan.CHECKS if result[name]} == expected


@pytest.mark.parametrize('event,payload', [
    ('schedule', {}),
    ('push', {'before': 'a' * 40}),
    ('workflow_dispatch', {}),
    ('pull_request', {'pull_request': {'base': {'sha': 'a' * 40}, 'head': {'sha': 'b' * 40, 'ref': 'release/v0.5.8'}}}),
    # The changed paths of this one cannot be read.
    ('pull_request', {'pull_request': {'base': {'sha': 'a' * 40}, 'head': {'sha': 'b' * 40, 'ref': 'a-fix'}}}),
])
def test_release_nightly_manual_and_push_run_everything_everywhere(event, payload):
    result = ci_plan.plan(event, payload)
    assert result['lane'] == 'full' and all(result[name] for name in ci_plan.CHECKS)
    assert environments(result) == set(ci_plan.FULL_ENVIRONMENTS)
    for marks, names in (('not weekly', ALL_TESTS), ('weekly', LONG_TESTS)):
        assert sorted(grouped(result, 'windows', marks)) == sorted(grouped(result, 'macos', marks)) == names
        assert sorted(grouped(result, 'linux', marks)) == sorted(names * 2)
    assert result['native_systems'] == [ci_plan.LINUX, ci_plan.WINDOWS, ci_plan.MACOS]


@pytest.mark.parametrize('path', [
    'backend/public_policy.py', 'tools/release/policy.py', '.github/workflows/ci.yml', 'solvers/magneto2d/src/main.rs',
    'frontend/src/public/App.tsx', 'new-code-directory/a.py', 'pyproject.toml', 'setup.py', 'requirements.lock', 'MANIFEST.in',
])
def test_an_ordinary_pull_request_never_waits_for_a_mac(path):
    result = ci_plan.select([path])
    assert result['lane'] == 'quick' and result['runtime'] and not result['macos']
    assert environments(result) == {(ci_plan.LINUX, '3.11'), (ci_plan.WINDOWS, '3.11')}
    assert result['native_systems'] == [ci_plan.LINUX, ci_plan.WINDOWS]


def test_the_solver_the_mesher_and_every_physics_file_run_all_python_and_browser_groups():
    mesher = [path.relative_to(ci_plan.ROOT).as_posix() for path in (ci_plan.ROOT / 'solvers/magnetomesh/src').rglob('*.rs')]
    for path in [*physics_sources(ci_plan.ROOT), *mesher, 'solvers/magnetomesh/Cargo.toml']:
        assert ci_plan.python_tests([path]) == ALL_TESTS, path
        kind = path if path.startswith('materials/') else path.split('/')[0]
        assert kind in {'backend', 'solvers', 'materials/electrical-steel/M350-50A.csv'}
    for path in ('backend/solver/__init__.py', 'solvers/magnetomesh/src/lib.rs', 'materials/electrical-steel/M350-50A.csv'):
        result = ci_plan.select([path])
        assert result['browser'] and result['browser_matrix']['include'] == ci_plan.BROWSER_GROUPS
        assert sorted(grouped(result, 'linux')) == sorted(grouped(result, 'windows')) == ALL_TESTS
        # The long tests of solved numbers need one system before the merge, and get every system after it.
        assert sorted(grouped(result, 'linux', 'weekly')) == LONG_TESTS and not grouped(result, 'windows', 'weekly')


def test_the_long_tests_wait_for_the_full_lane_unless_a_number_or_a_test_changed():
    for path in ('backend/launcher.py', 'frontend/src/public/App.tsx', 'tools/refresh_snapshot_manifest.py'):
        result = ci_plan.select([path])
        assert grouped(result, 'linux') and not grouped(result, 'linux', 'weekly') and not grouped(result, 'windows', 'weekly'), path
    # A changed test file brings its own long tests, and a module those of the test files that name it.
    assert grouped(ci_plan.select(['tests/test_iron_loss.py']), 'linux', 'weekly') == [
        'tests/test_iron_loss.py::test_a_coarse_sector_gives_about_the_iron_loss_of_a_finer_mesh']
    assert any('test_halbach_solver' in name for name in grouped(ci_plan.select(['backend/halbach/solver.py']), 'linux', 'weekly'))


def test_no_job_of_an_app_change_waits_for_a_computer():
    """One job too many starts when another has ended, and then installs everything first. Packaging changes do have more."""
    plan = ci_plan.select(['backend/solver/__init__.py', 'frontend/src/public/App.tsx'])
    single = sum(plan[name] for name in ('cancellation', 'frontend', 'native', 'audit'))  # these start with the builds
    groups = sum(len(plan[name]['include']) for name in ('runtime_linux', 'runtime_windows', 'runtime_macos', 'browser_matrix'))
    assert 10 < single + groups <= ci_plan.JOBS_AT_A_TIME


def test_every_long_mark_is_one_that_the_groups_can_find():
    """A mark inside a class or on one parameter would leave its test out of both kinds of groups."""
    for file in ALL_TESTS:
        marks = re.findall(r'mark\.weekly\b', (ci_plan.ROOT / file).read_text(encoding='utf-8'))
        assert file == 'tests/test_ci_plan.py' or len(marks) == sum(name.startswith(f'{file}::') for name in LONG_TESTS), file


def test_every_browser_test_runs_in_exactly_one_group():
    """Three test files ran in no job until December 2026, because the groups listed files by name."""
    solves = [title for titles in ci_plan._SOLVES.values() for title in titles.split('|')] + [ci_plan._MAP]
    commands = {group['suite']: group['command'] for group in ci_plan.BROWSER_GROUPS}
    shares = [command for suite, command in commands.items() if suite.startswith('workflows-')]
    # The shares take every file of the configuration and leave out by title what the other groups run.
    assert [command.rpartition(' --shard=')[2] for command in shares] == [f'{i}/{len(shares)}' for i in range(1, len(shares) + 1)]
    # Playwright gives each share its part of the tests only if every job names the same sizes.
    sizes = {re.match(r'PWTEST_SHARD_WEIGHTS=([\d:]+) ', command).group(1) for command in shares}
    assert len(sizes) == 1 and len(sizes.pop().split(':')) == len(shares)
    for command in shares:
        assert '.spec.ts' not in command
        assert re.search(r'--grep-invert "([^"]+)"', command).group(1).split('|') == [ci_plan._MAP, *solves[:-1]]
    others = ' '.join(command for suite, command in commands.items() if not suite.startswith('workflows-'))
    sources = [path.read_text(encoding='utf-8') for path in (ci_plan.ROOT / 'frontend/tests').glob('*.spec.ts')]
    for title in solves:
        assert others.count(title) == 1, title
        assert sum(len(re.findall(title, source)) for source in sources) == 1, title
    assert 'playwright.performance-harness.config.ts' in others
    # Every test file belongs to a configuration: the public one, or one of the two performance ones.
    config = (ci_plan.ROOT / 'frontend/playwright.public.config.ts').read_text(encoding='utf-8')
    public = re.findall(r"'([a-z-]+\.spec\.ts)'", re.search(r'testMatch: \[(.*?)\]', config).group(1))
    present = {path.name for path in (ci_plan.ROOT / 'frontend/tests').glob('*.spec.ts')}
    assert present - set(public) == {'performance-acceptance.spec.ts', 'performance-harness.spec.ts'}


def test_only_files_known_to_leave_the_numbers_alone_skip_the_long_tests():
    mesher = ['backend/magnetomesh_native.py', 'backend/magnetomesh_sizes.py', 'backend/magnetomesh_shim.py', 'solvers/magnetomesh/src/lib.rs']
    for path in (*physics_sources(ci_plan.ROOT), *mesher, 'backend/drive_performance.py', 'backend/thermal_network.py', 'backend/a_new_file.py',
                 'coilem/__init__.py', 'requirements.lock', 'pyproject.toml', 'materials/electrical-steel/new.csv', 'something/unknown.txt'):
        assert ci_plan.can_move_a_number(['frontend/src/public/App.tsx', path]), path
    for path in ('backend/magnetomesh_sizes.py', 'backend/iron_loss.py', 'requirements.lock', 'something/unknown.txt'):
        result = ci_plan.select(['frontend/src/public/App.tsx', path])
        assert result['browser_matrix']['include'] == ci_plan.BROWSER_GROUPS, path
        assert set(grouped(result, 'linux', 'weekly')) == set(LONG_TESTS), path
    assert ci_plan.select([], full=True)['browser_matrix']['include'] == ci_plan.BROWSER_GROUPS
    for path in ('frontend/src/public/App.tsx', 'backend/public_report.py', 'tests/fixtures/tooth_coil_layouts.json', 'docs/CI.md'):
        assert not ci_plan.can_move_a_number([path, 'docs/CI.md']), path
        assert ci_plan.select([path, 'frontend/package.json'])['browser_matrix']['include'] == ci_plan.QUICK_BROWSER_GROUPS, path


def test_the_files_that_leave_the_numbers_alone_are_not_used_to_calculate():
    """The solver, the meshers and the reference motors take only log lines and text formatting from them."""
    quiet = {path.removesuffix('.py').replace('/', '.') for path in ci_plan.QUIET_BACKEND}
    assert all((ci_plan.ROOT / path).is_file() for path in ci_plan.QUIET_BACKEND)
    calculates = [path for path in physics_sources(ci_plan.ROOT) if path.endswith('.py')]
    calculates += [path.relative_to(ci_plan.ROOT).as_posix() for path in (ci_plan.ROOT / 'backend').glob('magnetomesh_*.py')]
    calculates += [f'backend/{name}.py' for name in (
        'drive_performance', 'flux_linkage_map', 'temperature_maps', 'thermal_network', 'thermal_rating')]
    assert len(calculates) > 40 and not set(calculates) & ci_plan.QUIET_BACKEND
    used = set()
    for path in calculates:
        text = (ci_plan.ROOT / path).read_text(encoding='utf-8')
        used |= {(module, names.strip(' (')) for module, names in re.findall(r'from (backend[\w.]*) import ([^\n]+)', text) if module in quiet}
    assert used <= {
        ('backend.logging_utils', 'tagged_log'), ('backend.logging_utils', 'log_event'), ('backend.logging_utils', 'log_event, tagged_log'),
        ('backend.public_report', '_plain'), ('backend.public_report', '_pdf_text'), ('backend.public_report', '_pdf_text, _plain'),
    }, used


def test_only_the_quick_lane_shortens_the_browser_tests():
    """The full lane rehearses the release at Standard accuracy and draws the 3D motors in every test."""
    job, tests = jobs()['public-browser'], ci_plan.ROOT / 'frontend/tests'
    assert "COILEM_TEST_REHEARSAL_PLAN: ${{ needs.changes.outputs.lane == 'quick' && 'preview' || '' }}" in job
    assert "COILEM_TEST_DRAW_3D: ${{ needs.changes.outputs.lane == 'full' && '1' || '' }}" in job
    assert "process.env.COILEM_TEST_REHEARSAL_PLAN === 'preview'" in (tests / 'public-release.spec.ts').read_text(encoding='utf-8')
    assert 'process.env.COILEM_TEST_DRAW_3D' in (tests / 'app-test.ts').read_text(encoding='utf-8')
    assert [group for group in ci_plan.BROWSER_GROUPS if group not in ci_plan.QUICK_BROWSER_GROUPS] == [ci_plan.BROWSER_GROUPS[-1]]
    assert ci_plan.BROWSER_GROUPS[-1]['suite'] == 'speed-map'


def git(root, *args):
    return subprocess.check_output([shutil.which('git') or 'git', *args], cwd=root).decode().strip()


def test_diff_uses_pr_head_and_merge_base_and_keeps_both_sides_of_rename(tmp_path, monkeypatch):
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'config', 'user.email', 'ci-test@example.invalid')
    git(tmp_path, 'config', 'user.name', 'CI plan test')
    (tmp_path / 'backend').mkdir()
    (tmp_path / 'frontend').mkdir()
    original = tmp_path / 'backend/original.py'
    original.write_text('original\n')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'base')
    base = git(tmp_path, 'rev-parse', 'HEAD')
    git(tmp_path, 'checkout', '-qb', 'feature')
    original.rename(tmp_path / 'frontend/moved.ts')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'move')
    head = git(tmp_path, 'rev-parse', 'HEAD')
    git(tmp_path, 'checkout', '-q', base)
    (tmp_path / 'requirements.lock').write_text('base advanced\n')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'base advanced')
    advanced_base = git(tmp_path, 'rev-parse', 'HEAD')
    paths = ci_plan.changed_paths(tmp_path, advanced_base, head, pull_request=True)
    assert set(paths) == {'backend/original.py', 'frontend/moved.ts'}
    seen = []
    monkeypatch.setattr(ci_plan, 'select', lambda paths, **_: seen.append(paths))
    ci_plan.plan('pull_request', {'pull_request': {'base': {'sha': advanced_base}, 'head': {'sha': head}}}, tmp_path)
    assert [set(paths) for paths in seen] == [{'backend/original.py', 'frontend/moved.ts'}]
    assert 'requirements.lock' in ci_plan.changed_paths(tmp_path, advanced_base, head, pull_request=False)


@pytest.mark.parametrize('base,head', [('0' * 40, 'f' * 40), ('a' * 40, 'b' * 40), ('--bad', 'HEAD')])
def test_missing_or_invalid_history_defaults_to_all_jobs(tmp_path, base, head):
    assert ci_plan.changed_paths(tmp_path, base, head, pull_request=True) is None


def test_main_writes_boolean_and_matrix_outputs(monkeypatch, tmp_path, capsys):
    event_path = tmp_path / 'event.json'
    output = tmp_path / 'outputs'
    event_path.write_text('{}')
    monkeypatch.setenv('GITHUB_EVENT_PATH', str(event_path))
    monkeypatch.setenv('GITHUB_OUTPUT', str(output))
    monkeypatch.setenv('GITHUB_EVENT_NAME', 'workflow_dispatch')
    ci_plan.main()
    values = dict(line.split('=', 1) for line in output.read_text().splitlines())
    assert values['runtime'] == values['macos'] == 'true' and values['lane'] == 'full'
    assert json.loads(values['runtime_windows'])['include'] == ci_plan.select(None)['runtime_windows']['include']
    workflow = (ci_plan.ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
    assert set(re.findall(r'steps\.select\.outputs\.(\w+)', workflow)) == set(values)
    assert set(re.findall(r'needs\.changes\.outputs\.(\w+)', workflow)) == set(values)
    assert json.loads(capsys.readouterr().out)['runtime'] is True


def test_tests_without_a_recorded_time_are_named(monkeypatch, tmp_path, capsys):
    (tmp_path / 'tests/deeper').mkdir(parents=True)
    (tmp_path / 'tools').mkdir()
    for name in ('test_old.py', 'test_new.py', 'deeper/test_other.py'):
        (tmp_path / 'tests' / name).write_text('def test_a():\n    pass\n')
    # The times of a file with nothing but long tests are recorded for each test, not for the file.
    (tmp_path / 'tests/test_long.py').write_text('import pytest\n@pytest.mark.weekly\ndef test_b():\n    pass\n')
    (tmp_path / ci_test_groups.TIMES_FILE).write_text(json.dumps({'seconds': {'tests/test_old.py': 1.0, 'tests/test_long.py::test_b': 9.0}}))
    assert ci_plan.without_a_time(tmp_path) == ['tests/test_new.py']
    for name in ('GITHUB_EVENT_PATH', 'GITHUB_OUTPUT'):
        (tmp_path / name).write_text('{}')
        monkeypatch.setenv(name, str(tmp_path / name))
    monkeypatch.setenv('GITHUB_EVENT_NAME', 'workflow_dispatch')
    monkeypatch.setattr(ci_plan, 'plan', lambda *_: {})
    monkeypatch.setattr(ci_plan, 'without_a_time', lambda: ['tests/test_new.py'])
    ci_plan.main()
    warning = capsys.readouterr().err
    assert warning.startswith('::warning file=tools/ci_test_times.json::') and warning.endswith('tests/test_new.py\n')


def test_a_changed_frontend_file_is_searched_again(tmp_path):
    source = tmp_path / 'frontend/src/a.ts'
    source.parent.mkdir(parents=True)
    for name in ('one', 'two', 'one'):
        source.write_text(f"import data from '../../docs/{name}.json'\n")
        assert ci_plan._frontend_reads(tmp_path) == {f'docs/{name}.json'}


def jobs():
    """The jobs of ci.yml as text, by name."""
    workflow = (ci_plan.ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8').split('\njobs:\n', 1)[1]
    parts = re.split(r'^  ([a-z][a-z-]*):\n', workflow, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def action(name):
    return (ci_plan.ROOT / f'.github/actions/{name}/action.yml').read_text(encoding='utf-8')


def test_ci_builds_and_tests_every_native_crate():
    """The Python tests load the mesher library, which building the solver does not produce."""
    built, native = action('build-native'), jobs()['native-tests']
    for crate in ('magneto2d', 'magnetomesh'):
        manifest = f'--manifest-path solvers/{crate}/Cargo.toml'
        assert f'cargo build --release --locked {manifest}' in built
        assert f'cargo test --locked {manifest}' in native
    for library in ('libmagnetomesh.so', 'libmagnetomesh.dylib', 'magnetomesh.dll'):
        assert library in built


def test_only_the_quick_lane_reuses_an_earlier_native_build():
    for system in ('linux', 'windows', 'macos'):
        job = jobs()[f'build-{system}']
        assert "reuse: ${{ needs.changes.outputs.lane == 'quick' }}" in job
        assert f'needs: [changes, build-{system}]' in jobs()[f'runtime-{system}']
    built = action('build-native')
    key = re.findall(r'key: (native-parts-.*)', built)
    assert len(key) == 2 and len(set(key)) == 1
    for source in ("solvers/*/Cargo.lock", "solvers/*/Cargo.toml", "solvers/*/build.rs", "solvers/*/src/**", "materials/electrical-steel/**"):
        assert f"'{source}'" in key[0]


def test_every_earlier_step_still_runs_somewhere():
    workflow, python = jobs(), action('python-tests')
    assert 'python -m pytest -q $TEST_FILES -m "$MARKS" -n "$WORKERS" --dist loadfile --no-loadscope-reorder' in python
    for system in ('linux', 'windows', 'macos'):
        assert 'marks: ${{ matrix.marks }}' in workflow[f'runtime-{system}']
    assert 'python tools/smoke_public_runtime.py' in python and 'python -m pip check' in python
    for entry in ci_plan.FULL_ENVIRONMENTS:
        matrix = [group for system in ('linux', 'windows', 'macos') for group in ci_plan.select(None)[f'runtime_{system}']['include']]
        assert sum(group['smoke'] for group in matrix if (group['os'], group['python']) == entry) == 1
    assert "python-version: '3.12.10'" in workflow['windows-cancellation']
    assert all((ci_plan.ROOT / file).is_file() for file in ci_plan.CANCELLATION_TESTS)


def test_one_result_decides_whether_a_pull_request_can_land():
    workflow = jobs()
    last = workflow.pop('ready-to-land')
    # A manual performance run is not part of any pull request.
    workflow.pop('performance-acceptance')
    assert re.findall(r'^      - ([a-z-]+)$', last, flags=re.MULTILINE) == list(workflow)
    assert 'always() &&' in last
    code = textwrap.dedent(last.split("<<'PY'\n", 1)[1].split('          PY\n', 1)[0])

    def passes(*results, plan='success'):
        environment = {**os.environ, 'RESULTS': json.dumps(results), 'PLAN': plan}
        return subprocess.run([sys.executable, '-c', code], env=environment, capture_output=True, check=False).returncode == 0

    assert passes('success', 'skipped')
    assert not passes('success', 'skipped', plan='failure')
    # "abandoned" is what GitHub answers for a job that never got a computer. It is not in its documentation.
    for result in ('failure', 'cancelled', 'abandoned', 'a result nobody has seen yet'):
        assert not passes('success', result)
