import os
import tempfile

import pytest

# Before any plugin module is imported: tests must never touch the folder that real ideators read.
os.environ["EVOLVE_READ_ROOT"] = tempfile.mkdtemp(prefix="evolve-read-test-")


@pytest.fixture(autouse=True)
def own_read_root(tmp_path, monkeypatch):
    monkeypatch.setenv("EVOLVE_READ_ROOT", str(tmp_path / "read-root"))
