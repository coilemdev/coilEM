"""Keep each test process's default workspace out of the user's real data."""
import pytest


@pytest.fixture(autouse=True)
def isolated_user_data(monkeypatch, tmp_path):
    # tmp_path is unique per test and per xdist worker, including inherited
    # environments in spawned launcher/solver processes. Tests may override it.
    monkeypatch.setenv('COILEM_USER_DATA_ROOT', str(tmp_path / 'user-data'))
    # Python-client solves set their own cache folder for the process; this
    # resets it to "unset" (empty) for every test.
    monkeypatch.setenv('COILEM_SOLVE_CACHE_ROOT', '')
    # Solves look at the memory that is free. Tests must not depend on it, so they set no limit.
    monkeypatch.setenv('COILEM_SOLVE_MEMORY_GB', '0')
    # The update check's "coilEM has run here" marker, kept out of the real default data folder.
    monkeypatch.setenv('COILEM_INSTALL_MARKER_DIR', str(tmp_path / 'install-marker'))
    # A test that starts the real launcher must not be counted as an install at coilem.com.
    monkeypatch.setenv('COILEM_UPDATE_CHECK', '0')
