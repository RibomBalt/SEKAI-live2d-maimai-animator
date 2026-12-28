import json
import subprocess
import sys

import pytest

from live2d_maimai.backend.storage import save, staged


def test_unsuccessful_write_leaves_previous_file(tmp_path):
    path = tmp_path / "catalog.json"
    save(path, {"original": {}})
    with pytest.raises(OSError), staged(path) as candidate:
        candidate.write_text("incomplete")
        assert json.loads(path.read_text()) == {"original": {}}
        raise OSError("interrupted")
    assert json.loads(path.read_text()) == {"original": {}}
    assert list(tmp_path.iterdir()) == [path]


def test_catalog_preserves_other_processes_and_existing_entries(tmp_path):
    path = tmp_path / "tmp/catalog.json"
    save(path, {"original": {}})
    program = """
import sys
from pathlib import Path
from live2d_maimai.backend.storage import register

for n in range(12):
    register(Path('tmp/catalog.json'), f'{sys.argv[1]}-{n}', {'n': n})
"""
    processes = [
        subprocess.Popen([sys.executable, "-c", program, str(i)], cwd=tmp_path)
        for i in range(4)
    ]
    assert [p.wait(timeout=30) for p in processes] == [0] * 4
    assert json.loads(path.read_text()) == {
        "original": {},
        **{f"{i}-{n}": {"n": n} for i in range(4) for n in range(12)},
    }
