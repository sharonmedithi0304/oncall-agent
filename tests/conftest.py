import os
import shutil
import subprocess
import pytest


@pytest.fixture(autouse=True)
def guard_real_git_branches():
    """Fail the test if the real repository's branch list or checked-out branch changes."""
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    def _branches():
        res = subprocess.run(
            ["git", "branch", "--list"],
            cwd=repo_root,
            capture_output=True,
            text=True,
        )
        return res.stdout.strip()

    before = _branches()
    yield
    after = _branches()
    assert after == before, (
        f"Test modified real git repo branches!\nBefore:\n{before}\nAfter:\n{after}"
    )


@pytest.fixture(autouse=True)
def isolate_test_data(tmp_path, monkeypatch):
    """
    Ensure all tests use an isolated temporary directory for DATA_DIR:
    - audit.log
    - memory files
    - ingested logs
    - incident stores and reports
    """
    test_data_dir = str(tmp_path / "data")
    os.makedirs(test_data_dir, exist_ok=True)
    monkeypatch.setenv("DATA_DIR", test_data_dir)
    yield test_data_dir
