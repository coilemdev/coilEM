"""A change must select every test it can break, and the groups must hold every test exactly once."""
import json

import pytest

from tools import ci_plan
from tools import ci_test_groups as groups


@pytest.fixture(scope='module')
def graph():
    return groups.Graph()


@pytest.mark.parametrize('count', [1, 2, 5, 8, 13])
def test_every_test_file_lands_in_exactly_one_group(count):
    files = groups.test_files()
    split = groups.split(files, count, groups.read_times())
    assert len(split) == count and all(split)
    assert sorted(file for group in split for file in group) == files


def test_the_groups_have_equal_time_except_for_a_file_that_is_longer_than_a_group():
    times = {'a': 9.0, 'b': 3.0, 'c': 3.0, 'd': 2.0, 'e': 1.0}
    # The tests start in the order of the group, so its longest file comes first.
    assert groups.split(['f', 'e', 'd', 'c', 'a'], 1, {**times, 'f': 4.0}) == [['a', 'f', 'c', 'd', 'e']]
    assert groups.split(list(times), 3, times) == [['a'], ['b', 'd'], ['c', 'e']]
    # A new file counts as an average one, 3.6 seconds here.
    assert groups.split([*times, 'new'], 3, times) == [['a'], ['new', 'd', 'e'], ['b', 'c']]
    assert groups.split(['a', 'b'], 5, times) == [['a'], ['b']]
    with pytest.raises(ValueError):
        groups.split(['a', 'a'], 2, times)


def test_times_come_from_junit_and_the_file_size_stands_in_without_them(tmp_path):
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tools').mkdir()
    for name, size in (('one', 2000), ('two', 500)):
        (tmp_path / f'tests/test_{name}.py').write_text('#' * size)
    assert groups.read_times(tmp_path) == {'tests/test_one.py': 2.0, 'tests/test_two.py': 0.5}
    report = tmp_path / 'junit.xml'
    report.write_text('<testsuites><testsuite><testcase classname="tests.test_one" name="a" time="1.5"/>'
                      '<testcase classname="tests.test_one.TestGroup" name="b" time="2.25"/>'
                      '<testcase classname="tests.test_gone" name="c" time="9"/></testsuite></testsuites>')
    times = groups.junit_times(report, tmp_path)
    assert times == {'tests/test_one.py': 3.8}
    (tmp_path / groups.TIMES_FILE).write_text(json.dumps({'seconds': times}))
    assert groups.read_times(tmp_path) == times
    assert groups.estimate(['tests/test_two.py'], times) == {'tests/test_two.py': 3.8}


def test_each_system_has_its_own_times(tmp_path, monkeypatch):
    (tmp_path / 'tools').mkdir()
    (tmp_path / 'tests').mkdir()
    for name in ('one', 'two'):
        (tmp_path / 'tests' / f'test_{name}.py').write_text('def test_a():\n    pass\n')
    junit = tmp_path / 'junit.xml'
    junit.write_text("<testsuite/>")
    (tmp_path / groups.TIMES_FILE).write_text(json.dumps({'seconds': {'tests/test_one.py': 1.0, 'tests/test_two.py': 2.0}}))
    monkeypatch.setattr(groups, 'ROOT', tmp_path)
    monkeypatch.setattr(groups, 'junit_times', lambda path: {'tests/test_one.py': 9.0})
    assert groups.main(['record', '--system', 'windows-latest', '--junit', str(junit)]) == 0
    # A test without a time on that system gets its common time at the pace of that system, here nine times slower.
    assert groups.read_times(tmp_path, 'windows-latest') == {'tests/test_one.py': 9.0, 'tests/test_two.py': 18.0}
    assert groups.read_times(tmp_path, 'macos-latest') == groups.read_times(tmp_path) == {'tests/test_one.py': 1.0, 'tests/test_two.py': 2.0}


def test_a_group_prints_its_times_and_the_logs_of_several_runs_are_recorded_with_their_mean(tmp_path, monkeypatch, capsys):
    (tmp_path / 'tools').mkdir()
    (tmp_path / 'tests').mkdir()
    for name in ('one', 'two'):
        (tmp_path / f'tests/test_{name}.py').write_text('def test_a():\n    pass\n')
    monkeypatch.setattr(groups, 'ROOT', tmp_path)
    logs = []
    for run, seconds in enumerate(({'one': 2.0, 'two': 8.0}, {'one': 4.0})):
        monkeypatch.setattr(groups, 'junit_times', lambda path: {f'tests/test_{name}.py': value for name, value in seconds.items()})
        assert groups.main(['show', '--junit', 'junit.xml']) == 0
        logs.append(tmp_path / f'{run}.log')
        logs[-1].write_text(f'2026-12-31T20:39:08Z 2 passed in 9.0s\n2026-12-31T20:39:09Z {capsys.readouterr().out}2026-12-31T20:39:10Z Post job\n')
    assert groups.main(['record', '--logs', *map(str, logs)]) == 0
    assert groups.read_times(tmp_path) == {'tests/test_one.py': 3.0, 'tests/test_two.py': 8.0}
    # The log of a whole run would mix the systems, so it is refused, like a log without times.
    whole_run = ''.join(log.read_text() for log in logs)
    for log, count in ((whole_run, 2), ('2026-12-31T20:39:08Z 2 passed in 9.0s', 0)):
        with pytest.raises(ValueError, match=f'the log of one group, but this one holds the times of {count}'):
            groups.shown_times(log)


def test_a_new_record_keeps_the_times_of_the_tests_it_did_not_run(tmp_path, monkeypatch):
    (tmp_path / 'tools').mkdir()
    (tmp_path / 'tests').mkdir()
    (tmp_path / 'tests/test_one.py').write_text('def test_a():\n    pass\n')
    (tmp_path / 'tests/test_two.py').write_text(f'import pytest\n\n\n@pytest.mark.{groups.LONG_MARK}\ndef test_long():\n    pass\n')
    earlier = {'tests/test_gone.py': 5.0, 'tests/test_one.py': 1.0, 'tests/test_two.py': 2.0, 'tests/test_two.py::test_long': 60.0}
    (tmp_path / groups.TIMES_FILE).write_text(json.dumps({'seconds': earlier, 'systems': {'windows-latest': earlier}}))
    monkeypatch.setattr(groups, 'ROOT', tmp_path)
    monkeypatch.setattr(groups, 'junit_times', lambda path: {'tests/test_one.py': 3.0})
    expected = {'tests/test_one.py': 3.0, 'tests/test_two.py': 2.0, 'tests/test_two.py::test_long': 60.0}
    assert groups.main(['record', '--system', 'windows-latest', '--junit', 'junit.xml']) == 0
    assert groups.main(['record', '--junit', 'junit.xml']) == 0
    stored = json.loads((tmp_path / groups.TIMES_FILE).read_text())
    assert stored == {'seconds': expected, 'systems': {'windows-latest': expected}}


@pytest.mark.parametrize('system', ['ubuntu-24.04', 'windows-latest', 'macos-latest'])
def test_every_long_test_has_a_real_time_on_every_system(system):
    long = groups.long_tests(groups.test_files())
    times = groups.read_times(system=system)
    assert long and not [test for test in long if not times.get(test)]
    totals = [sum(times[test] for test in group) for group in groups.split(long, ci_plan.MOST_LONG_GROUPS, times)]
    assert max(totals) < 1.2 * min(totals)


def test_browser_shares_take_equal_time_and_every_test_in_order():
    log = '\n'.join(f'2026-12-31T20:39:09.05Z   ✓  {i} [chromium] › tests/a.spec.ts:{i}:1 › opens (once) in 3 s ({time})'
                    for i, time in enumerate(('900ms', '1.1s', '2.0s', '1.0m', '10.0s', '50.0s'), 1))
    seconds = groups.browser_times(log + '\n  6 passed (2.1m)\n  ✘  7 [chromium] › tests/a.spec.ts:9:1 › fails (3.0s)')
    assert seconds == pytest.approx([0.9, 1.1, 2, 60, 10, 50])
    assert groups.browser_shares(seconds, 1) == [6]
    assert groups.browser_shares(seconds, 2) == [4, 2]
    assert groups.browser_shares(seconds, 6) == [1] * 6
    with pytest.raises(ValueError, match='one browser test for each share'):
        groups.browser_shares(seconds, 7)


def test_the_browser_command_prints_the_shares_of_a_run(tmp_path, capsys):
    logs = [tmp_path / 'workflows-1.log', tmp_path / 'workflows-2.log']
    logs[0].write_text('  ✓  1 [chromium] › a (30.0s)\n  ✓  2 [chromium] › b (30.0s)\n', encoding='utf-8')
    logs[1].write_text('  ✓  1 [chromium] › c (1.0m)\n', encoding='utf-8')
    assert groups.main(['browser', '--shares', '2', '--logs', *map(str, logs)]) == 0
    assert capsys.readouterr().out.splitlines() == ['3 tests, 2.0 minutes', 'tests per share: 2, 1', 'seconds per share: 60, 60']


def write(root, files):
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)


def test_the_graph_follows_imports_names_scripts_and_folder_walks(tmp_path):
    write(tmp_path, {
        'backend/__init__.py': '', 'coilem/__init__.py': '', 'tools/__init__.py': '',
        'tools/leaf.py': '', 'tools/other.py': '', 'tools/script.py': 'from . import leaf\n', 'tools/alone.py': '',
        'tools/late.py': 'def f():\n    from tools.leaf import x\n',
        'tools/by_name.py': 'import importlib\nimportlib.import_module("tools.leaf")\n',
        'tools/hashes.py': 'FILES = ("tools/other.py",)\n',
        'tests/conftest.py': '',
        'tests/test_direct.py': 'from tools import leaf\n',
        'tests/test_late.py': 'import tools.late\n',
        'tests/test_named.py': 'from tools import by_name\n',
        'tests/test_script.py': 'import subprocess\nsubprocess.run(["python", "tools/script.py"])\n',
        'tests/test_joined.py': 'ROOT / "tools" / "leaf.py"\n',
        'tests/test_code.py': 'run("-c", "from tools import (other, leaf)")\n',
        'tests/test_folder.py': 'ROOT / "tools"\n',
        'tests/test_walks.py': 'for path in ROOT.rglob("*.py"): pass\n',
        'tests/test_temporary.py': 'def test(tmp_path):\n    list(tmp_path.rglob("*.py"))\n',
        'tests/test_hashes.py': 'from tools import hashes\n',
        'tests/test_unrelated.py': '"""Speaks about tools.leaf only here, and coilem.com."""\nURL = "https://coilem.com"\n',
    })
    graph = groups.Graph(tmp_path)

    def names(path):
        return {test.removeprefix('tests/test_').removesuffix('.py') for test in graph.tests_for(path) or ['ALL']}

    assert names('tools/leaf.py') == {'direct', 'late', 'named', 'script', 'joined', 'code', 'folder', 'walks'}
    assert names('tools/other.py') == {'code', 'folder', 'hashes', 'walks'}
    assert names('tests/test_direct.py') == {'direct', 'walks'}
    assert names('tests/conftest.py') == names('tools/deleted.py') == {'ALL'}


def test_a_module_that_no_test_reaches_selects_every_test(tmp_path):
    write(tmp_path, {'tools/alone.py': '', 'tools/used.py': '', 'tests/test_a.py': 'import tools.used\n',
                     'tests/test_walks.py': 'list(ROOT.rglob("*"))\n'})
    assert groups.Graph(tmp_path).tests_for('tools/alone.py') is None


def test_a_changed_test_or_tool_selects_the_tests_that_use_it(graph):
    assert 'tests/test_rerun_starved.py' in graph.tests_for('tools/release/rerun_starved.py')
    assert {'tests/test_ci_plan.py', 'tests/test_ci_test_groups.py'} <= set(graph.tests_for('tools/ci_test_groups.py'))
    assert 'tests/test_private_evidence.py' in graph.tests_for('tests/_private_evidence.py')
    for test in groups.test_files():
        assert test in graph.tests_for(test)


def test_backend_and_unreadable_changes_select_every_test_and_documents_none():
    everything = groups.test_files()
    for path in ('backend/report_numbers.py', 'coilem/__init__.py', 'schemas/v1/new.json', 'tools/ci_test_times.json',
                 'tests/conftest.py', 'tests/fixtures/spm_4p12s_simple.json', 'tools/deleted.py'):
        assert ci_plan.python_tests([path]) == everything, path
    assert ci_plan.python_tests(['README.md', 'docs/CI.md', 'snapshot-manifest.json']) == []
    frontend = ci_plan.python_tests(['frontend/src/public/lossesView.ts'])
    assert 'tests/test_run_setups.py' in frontend and 0 < len(frontend) < len(everything)
