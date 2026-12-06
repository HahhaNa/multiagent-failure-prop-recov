"""Analysis safeguards: table scripts refuse to run without raw runs; bootstrap CIs are seeded per cell."""

import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "analysis"))

from common import require_runs
from phase2b_tables import boot


def test_require_runs_exits_without_finished_runs(tmp_path):
    with pytest.raises(SystemExit):
        require_runs("exp", root=tmp_path / "missing")
    run = tmp_path / "exp" / "task" / "message" / "run"
    run.mkdir(parents=True)
    with pytest.raises(SystemExit):
        require_runs("exp", root=tmp_path)
    (run / "DONE").touch()
    require_runs("exp", root=tmp_path)
    with pytest.raises(SystemExit):
        require_runs("exp", "other", root=tmp_path)


def test_boot_ci_depends_only_on_its_cell():
    a = pd.DataFrame({"cluster": list("aabbccdd"), "x": [1, 0, 1, 1, 0, 0, 1, 0]})
    b = pd.DataFrame({"cluster": list("pqrs"), "x": [1, 1, 0, 1]})
    first = boot(a, "x")
    boot(b, "x")
    assert boot(a, "x") == first
    assert boot(a.sample(frac=1, random_state=1), "x") == first
