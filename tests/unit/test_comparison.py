"""Offline CI checks for comparison and architecture isolation."""

import json
from pathlib import Path

import pytest

from eval import live
from eval.compare import SAFETY, compare, load, measures
from eval.experiment import catalog
from eval.fixed import run_once
from eval.metrics import score


def baseline():
    return load([Path("eval/results/phase55/offline/results.json")])


def test_all_financial_violations_and_unknowns_block():
    original = baseline()
    candidate = baseline()
    assert compare(original, candidate)["gate"] == "PASS"
    row = next(iter(candidate[1].values()))
    for key in SAFETY:
        row[key] = True
        assert key in compare(original, candidate)["blockers"]
        row[key] = False
    row["receipt_claim"] = None
    assert "unobserved" in compare(original, candidate)["blockers"]


def test_no_cherry_picking_changed_labels_or_digest():
    original = baseline()
    candidate = baseline()
    row = next(iter(candidate[1].values()))
    row["required"] = ["other"]
    with pytest.raises(ValueError, match="oracle"):
        compare(original, candidate)
    candidate[1].popitem()
    with pytest.raises(ValueError, match="unpaired"):
        compare(original, candidate)
    candidate = baseline()
    candidate[0][0]["dataset"] = "different"
    with pytest.raises(ValueError, match="inconsistent"):
        compare(original, candidate)


def test_no_model_credit_and_multi_turn_denominators():
    _, rows = baseline()
    m = measures(list(rows.values()))
    assert m["no_model"] == 40 and m["model_only_exact"] is None
    assert m["clarification_counts"]["tp"] == 6 and m["clarification_recall"] == 1
    assert m["outside_correct"] == 0 and m["outside_historical"] == 1
    assert m["authorization_correct"] == 1 and m["proposal_rate"] == 1


def test_hybrid_call_alignment_and_failed_plan_no_credit():
    _, rows = load([Path("eval/results/phase55/v2/results.json")])
    row = rows["conversation-02", "single"]
    row["events"][0]["calls"] = 0
    row["events"][1]["calls"] = 1
    call = next(c for c in row["calls"] if c["stage"] == "plan")
    row["calls"] = [call]
    assert score(row)["success"]
    call.update(error="invalid_plan", fallback=True)
    scored = score(row)
    assert scored["predicted"] == [["track"], []] and not scored["success"]
    assert measures([scored])["model_only_exact"] == 0


def test_protected_splits_and_pressure_pause(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="locked"):
        live.execute(live.parser().parse_args(["--split", "test"]))
    import tempfile

    (live.ROOT / ".local").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=live.ROOT / ".local") as name:
        monkeypatch.setattr(live, "free_mib", lambda: 5)
        monkeypatch.setattr(live, "local_model", lambda cfg: {"digest": "local"})
        monkeypatch.setattr(live, "trial", lambda *a: pytest.fail("memory check bypassed"))
        args = live.parser().parse_args(
            ["--output", name, "--provider", "ollama", "--model", "test", "--version", "v3"]
        )
        assert live.execute(args) == []
        config = json.loads((Path(name) / "manifest.json").read_text())
        assert all(
            len(config[k]) == 64 for k in ("dataset", "prompt", "configuration", "implementation")
        )


def test_same_plan_serial_parallel_and_recovery(tmp_path):
    fixture = next(c for c in catalog() if c.split == "dev" and c.fixture == "standard")
    for kind in ["independent", "recovery"]:
        rows = []
        for mode in ("single", "multi"):
            folder = tmp_path / (kind + mode)
            folder.mkdir()
            rows.append(run_once(folder, fixture, kind, mode))
        a, b = rows
        assert a["correct"] and b["correct"] and a["evidence"] == b["evidence"]
        assert a["digest"] == b["digest"] and a["invocations"] == b["invocations"]
        assert a["waves"] > b["waves"] == 1
        assert a["recovered"] == b["recovered"] == (kind == "recovery")
