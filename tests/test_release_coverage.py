"""A pull request tests a part of the packages; a tag, a manual start and every night test all of them."""
import fnmatch
import json
import os
import re
import shutil
import subprocess

import pytest
import tomllib

from tools.release import check_mac, coverage, policy

WORKFLOWS = coverage.ROOT / '.github/workflows'
TARGETS = [target.key for target in policy.TARGETS]
EVERYTHING = {target: list(policy.SUPPORTED_PYTHONS) for target in TARGETS}


def workflow(name):
    return (WORKFLOWS / f'{name}.yml').read_text(encoding='utf-8')


def jobs(name):
    """The jobs of a workflow as text, by name."""
    parts = re.split(r'^  ([a-z][a-z0-9-]*):\n', workflow(name).split('\njobs:\n', 1)[1], flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2]))


def steps(job):
    """The steps of a job as text, by name."""
    return {part.split('\n', 1)[0]: part for part in job.split('\n      - name: ')[1:]}


def starts(name):
    return workflow(name).split('\non:\n', 1)[1].split('\npermissions:\n', 1)[0]


@pytest.mark.parametrize('event,new_version', [
    ('push', False), ('workflow_dispatch', False), ('schedule', False), ('an event nobody has seen yet', False), ('', False),
    ('pull_request', True),
])
def test_everything_but_an_ordinary_pull_request_tests_all_21(event, new_version):
    assert coverage.choose(event, new_version=new_version) == (coverage.FULL, EVERYTHING)
    assert set(TARGETS) == {'linux-x86_64', 'macos-arm64', 'macos-x86_64', 'windows-amd64'}
    # The bare Linux container is the 21st.
    assert sum(map(len, EVERYTHING.values())) == 20


def test_an_ordinary_pull_request_tests_linux_and_windows_and_the_ends_on_linux():
    name, pythons = coverage.choose('pull_request', new_version=False)
    assert name == coverage.SHORT
    assert pythons == {'linux-x86_64': ['3.11', '3.13', '3.15'], 'windows-amd64': ['3.13']}
    assert pythons['linux-x86_64'][0] == policy.SUPPORTED_PYTHONS[0] and pythons['linux-x86_64'][-1] == policy.SUPPORTED_PYTHONS[-1]


def git(root, *args):
    subprocess.run([shutil.which('git') or 'git', '-C', str(root), '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', *args],
                   check=True, capture_output=True)


@pytest.fixture
def merged(tmp_path):
    """Merge a branch into its base as GitHub does for a pull request, with a version on each side."""
    def build(before, after):
        (tmp_path / 'backend').mkdir()
        initializer = tmp_path / 'backend/__init__.py'
        git(tmp_path, 'init', '-q', '-b', 'base')
        initializer.write_text(before, encoding='utf-8')
        git(tmp_path, 'add', '.')
        git(tmp_path, 'commit', '-qm', 'base')
        git(tmp_path, 'checkout', '-qb', 'feature')
        initializer.write_text(after, encoding='utf-8')
        (tmp_path / 'setup.py').write_text('changed\n', encoding='utf-8')
        git(tmp_path, 'add', '.')
        git(tmp_path, 'commit', '-qm', 'feature')
        git(tmp_path, 'checkout', '-q', 'base')
        git(tmp_path, 'merge', '-q', '--no-ff', '--no-edit', 'feature')
        return tmp_path
    return build


@pytest.mark.parametrize('before,after,changed', [
    ('__version__ = "1.2.3"\n', '__version__ = "1.2.3"\n', False),
    ('__version__ = "1.2.3"\n', '"""Another text."""\n__version__ = "1.2.3"\n', False),
    ('__version__ = "1.2.3"\n', '__version__ = "1.2.4"\n', True),
    # A version that cannot be read on either side counts as a new one.
    ('nothing\n', '__version__ = "1.2.3"\n', True),
    ('__version__ = "1.2.3"\n', 'nothing\n', True),
])
def test_a_pull_request_that_changes_the_version_is_noticed(merged, before, after, changed):
    assert coverage.version_changed(merged(before, after)) is changed


def test_missing_history_counts_as_a_new_version(tmp_path):
    (tmp_path / 'backend').mkdir()
    (tmp_path / 'backend/__init__.py').write_text('__version__ = "1.2.3"\n', encoding='utf-8')
    assert coverage.version_changed(tmp_path)
    git(tmp_path, 'init', '-q')
    git(tmp_path, 'add', '.')
    git(tmp_path, 'commit', '-qm', 'the only one')
    assert coverage.version_changed(tmp_path)


@pytest.mark.parametrize('event,name', [('push', 'full'), ('schedule', 'full'), ('pull_request', 'short')])
def test_the_policy_job_hands_the_choice_to_every_platform(event, name, tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('GITHUB_EVENT_NAME', event)
    monkeypatch.setattr(coverage, 'version_changed', lambda: False)
    assert coverage.main(['--github-output', str(tmp_path / 'output')]) == 0
    values = dict(line.split('=', 1) for line in (tmp_path / 'output').read_text(encoding='utf-8').splitlines())
    built = TARGETS if name == 'full' else [target for target in TARGETS if not target.startswith('macos')]
    assert values['coverage'] == name and list(json.loads(values['pythons'])) == built
    assert f'Coverage: {name}' in capsys.readouterr().out
    chosen = jobs('release-wheels')
    # The base branch is the first parent of the merge, so one commit alone would not do.
    assert 'fetch-depth: 2' in chosen['policy']
    assert 'run: python -m tools.release.coverage --github-output "$GITHUB_OUTPUT"' in chosen['policy']
    for output in values:
        assert f'{output}: ${{{{ steps.coverage.outputs.{output} }}}}' in chosen['policy']
    for package in ('package', 'package-macos'):
        assert 'pythons: ${{ toJSON(fromJSON(needs.policy.outputs.pythons)[matrix.target]) }}' in chosen[package]


def test_every_platform_builds_and_tests_without_waiting_for_another_one():
    wheels, chain = jobs('release-wheels'), jobs('release-package')
    package, macos = wheels['package'], wheels['package-macos']
    built = [sorted(re.findall(r'- target: (\S+)', job)) for job in (package, macos)]
    assert built == [['linux-x86_64', 'windows-amd64'], ['macos-arm64', 'macos-x86_64']] and sorted(sum(built, [])) == sorted(TARGETS)
    # GitHub often has no free Mac, so only a run that can publish, or the nightly one, asks for one.
    assert not re.search(r'^    if:', package, flags=re.MULTILINE)
    assert re.findall(r'^    if: (.*)', macos, flags=re.MULTILINE) == ["needs.policy.outputs.coverage == 'full'"]
    # But for that, and the platforms, the two jobs are the same.
    assert 'uses: ./.github/workflows/release-package.yml' in package and 'fail-fast: false' in package
    assert package.split('    uses: ', 1)[1] == macos.split('    uses: ', 1)[1] and 'fail-fast: false' in macos
    assert re.findall(r'needs: (.*)', workflow('release-package')) == ['build', 'build']
    assert 'python: ${{ fromJSON(inputs.pythons) }}' in chain['acceptance'] and not re.search(r'^    if:', chain['acceptance'], flags=re.MULTILINE)
    # The bare container belongs to the Linux chain. On another platform it has nothing to test.
    assert re.findall(r'^    if: (.*)', chain['acceptance-bare-linux'], flags=re.MULTILINE) == ["inputs.target == 'linux-x86_64'"]
    # Settings of the calling workflow do not reach this one by themselves.
    assert 'COILEM_VERSION_SUFFIX: ${{ inputs.version_suffix }}' in workflow('release-package')
    assert 'version_suffix: ${{ needs.policy.outputs.version_suffix }}' in package
    given = package.split('    with:\n', 1)[1]
    wanted = re.findall(r'^      (\w+):$', starts('release-package'), flags=re.MULTILINE)
    assert sorted(re.findall(r'^      (\w+):', given, flags=re.MULTILINE)) == sorted(wanted)


def test_nothing_is_published_without_all_21():
    chosen = jobs('release-wheels')
    tag = "github.event_name == 'push' && github.ref_type == 'tag'"
    for name, start in (('publish-testpypi', "inputs.publish == 'testpypi'"), ('publish-pypi', tag)):
        assert '    needs: [policy, package, package-macos]\n' in chosen[name]
        assert f"    if: {start} && needs.policy.outputs.coverage == 'full'\n" in chosen[name]
    # A failed test fails the run. None may be waved through on the way to a publishing job.
    assert 'continue-on-error' not in workflow('release-wheels') + workflow('release-package')
    assert 'always()' not in workflow('release-wheels') + workflow('release-package')


def test_the_packages_are_tested_every_night_and_the_run_disturbs_no_rehearsal():
    assert re.search(r"^  schedule:\n    - cron: '\d+ \d+ \* \* \*'$", starts('release-wheels'), flags=re.MULTILINE)
    assert re.search(r'^  workflow_dispatch:$', starts('release-wheels'), flags=re.MULTILINE)
    assert "group: release-wheels-${{ github.ref }}${{ github.event_name == 'schedule' && '-nightly' || '' }}" in workflow('release-wheels')


def test_only_packaging_changes_start_the_package_run():
    paths = re.findall(r'^      - (\S+)$', starts('release-wheels').split('    paths:\n', 1)[1], flags=re.MULTILINE)
    for path in paths:
        assert list(coverage.ROOT.glob(path)), path
    for path in ('backend/__init__.py', 'setup.py', 'pyproject.toml', 'requirements.lock', 'tools/release/coverage.py',
                 '.github/workflows/release-wheels.yml', '.github/workflows/release-package.yml'):
        assert any(fnmatch.fnmatch(path, pattern) for pattern in paths), path
    # A new checksum of the benchmark data comes with every reviewed renewal and changes nothing in how a package is built.
    assert (coverage.ROOT / 'backend/benchmark_data.sha256').is_file()
    assert not any(fnmatch.fnmatch('backend/benchmark_data.sha256', pattern) for pattern in paths)


def test_only_a_pull_request_reuses_a_compiled_solver():
    package, build = jobs('release-wheels')['package'], steps(jobs('release-package')['build'])
    assert "reuse_solver: ${{ github.event_name == 'pull_request' }}" in package
    assert workflow('release-package').count('actions/cache/restore@') == 1
    lookup = build['Look for a build of the same solver']
    assert 'actions/cache/restore@' in lookup and 'if: inputs.reuse_solver\n' in lookup
    for name in ('Build the solver in the manylinux image at or below the glibc floor', 'Build the solver with the pinned toolchain'):
        assert "if: steps.earlier.outputs.cache-hit != 'true' && inputs.target " in build[name]
    # A part of the name must match nothing: a solver of other sources would pass every later check.
    assert 'restore-keys' not in workflow('release-package')


def local_crates(crate):
    """A crate and every crate of this repository it is built with. Cargo.lock has no checksum of those."""
    found = [crate]
    for current in found:
        manifest = tomllib.loads((current / 'Cargo.toml').read_text(encoding='utf-8'))
        tables = [manifest, *manifest.get('target', {}).values()]
        for name in ('dependencies', 'build-dependencies'):
            for needed in (entry for table in tables for entry in table.get(name, {}).values()):
                if isinstance(needed, dict) and 'path' in needed:
                    path = (current / needed['path']).resolve()
                    found += [path] if path not in found else []
    return found


def test_the_check_on_a_mac_does_every_step_of_the_mac_job():
    """A pull request has no macOS package, so the check at hand must not leave out what the job would find."""
    source = (coverage.ROOT / 'tools/release/check_mac.py').read_text(encoding='utf-8')
    build = steps(jobs('release-package')['build'])
    for step, words in (
        ('Build the solver with the pinned toolchain', ('tools.release.artifacts', 'magneto2d', '--target', '--macos-deployment-target')),
        ('Package the prebuilt UI and solver', ('COILEM_BUILD_UI_DIST', 'COILEM_BUILD_MAGNETO2D_BINARY', 'COILEM_WHEEL_PLATFORM_TAG', '--no-deps')),
        ('Check metadata, contents and build identity', ('tools.release.verify_wheel', '--platform-tag', '--expect-commit')),
        ('Check native dependencies (delocate)', ('tools.release.native_deps',)),
    ):
        for word in words:
            assert word in build[step] and word in source, word
    assert '-I acceptance.py --install' in jobs('release-package')['acceptance'] and '"-I", "acceptance.py", "--install"' in source
    assert check_mac.toolchain(coverage.ROOT) == re.search(r'RUST_TOOLCHAIN: "(.*)"', workflow('release-package'))[1]
    macos = jobs('release-wheels')['package-macos']
    for target, triple in check_mac.TARGETS.values():
        assert f'- target: {target}\n            triple: {triple}\n' in macos


@pytest.mark.skipif(os.name == 'nt', reason='The check runs on a Mac only')
def test_the_check_on_a_mac_takes_an_interpreter_by_name_or_relative_path(tmp_path, monkeypatch):
    """The installed package is tested from another folder, where a relative path would name nothing."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'python-here').write_text('#!/bin/sh\n', encoding='utf-8')
    (tmp_path / 'python-here').chmod(0o755)
    (tmp_path / 'link').symlink_to('python-here')
    assert check_mac.interpreter('./python-here') == str(tmp_path / 'python-here')
    assert check_mac.interpreter('./link') == str(tmp_path / 'link')
    monkeypatch.setenv('PATH', str(tmp_path))
    assert check_mac.interpreter('python-here') == str(tmp_path / 'python-here')
    with pytest.raises(SystemExit, match='No Python found'):
        check_mac.interpreter('./missing')


def test_a_reused_solver_was_built_from_the_same_sources_and_tools():
    step = steps(jobs('release-package')['build'])['Name the solver build after everything that goes into it']
    key = re.search(r'KEY: (package-solver-.*)', step)[1]
    for part in ('inputs.triple', 'inputs.builder', 'env.RUST_TOOLCHAIN', 'env.BUILD_IMAGE', 'env.DEPLOYMENT_TARGET'):
        assert f'${{{{ {part} }}}}' in key
    patterns = re.findall(r"'([^']+)'", re.search(r'hashFiles\((.*?)\)', key)[1])
    crates = local_crates(coverage.ROOT / 'solvers/magneto2d')
    assert 'magnetomesh' in [crate.name for crate in crates], 'the solver is built with our own mesher'
    sources = [path for crate in crates for path in crate.rglob('*')
               if path.is_file() and path.relative_to(crate).parts[0] not in {'target', 'tests', '.gitignore'}]
    sources += [coverage.ROOT / 'tools/release' / name for name in ('artifacts.py', 'rust_licenses.py')]
    sources += (coverage.ROOT / 'tools/release/crate_notices').iterdir()
    sources += (coverage.ROOT / 'materials/electrical-steel').glob('*.csv')
    sources.append(WORKFLOWS / 'release-package.yml')
    assert len(sources) > 20
    for path in sources:
        name = path.relative_to(coverage.ROOT).as_posix()
        assert any(fnmatch.fnmatch(name, pattern) for pattern in patterns), name


def test_main_has_no_run_after_a_merge_and_keeps_its_nightly_and_manual_ones():
    start = starts('ci')
    assert "  push:\n    branches: ['release/**']\n" in start
    assert re.search(r"^    - cron: '\d+ \d+ \* \* \*'$", start, flags=re.MULTILINE)
    assert re.search(r'^  workflow_dispatch:$', start, flags=re.MULTILINE)
