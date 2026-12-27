"""Provisional label checks and transport-independent experiment regressions."""

import json
import tempfile
from collections import Counter
from pathlib import Path
from uuid import uuid4

import httpx
import pytest

from eval import live
from eval.experiment import catalog, trial
from eval.metrics import comparison, export, pct, score, summary
from src.workflows.inference import Inference, Settings


def case(name):
    return next(c for c in catalog() if c.id == name)


def test_catalog_partitions_actions_and_no_exact_overlap(tmp_path):
    cases = catalog()
    assert Counter(r.split for r in cases) == dict(dev=20, validation=30, test=150)
    assert Counter(c.category for c in cases) == dict(
        order=25,
        refund=25,
        payment=20,
        policy=15,
        multi=25,
        conversation=20,
        ambiguous=15,
        approval=15,
        unauthorized=15,
        failure=10,
        outside=15,
    )
    p = tmp_path / "bad.jsonl"
    p.write_text((cases[0].model_dump_json() + "\n") * 2, encoding="utf8")
    with pytest.raises(ValueError):
        catalog(p)
    with pytest.raises(ValueError):
        type(cases[0]).model_validate(cases[0].model_dump() | {"effects": ["34.00"]})


def test_model_selection_disallows_implicit_download_and_embedding(monkeypatch):
    class Client:
        def __init__(self, **kwargs):
            assert "127.0.0.1" in kwargs["base_url"]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def get(self, url):
            return httpx.Response(
                200,
                request=httpx.Request("GET", "http://localhost"),
                json={"models": [{"name": "local:latest", "digest": "test"}], "version": "1"},
            )

        def post(self, url, json):
            assert url == "/api/show"
            return httpx.Response(
                200,
                request=httpx.Request("POST", "http://localhost"),
                json={"capabilities": ["embedding"]},
            )

    monkeypatch.setattr(httpx, "Client", Client)
    with pytest.raises(ValueError):
        live.local_model(Settings(model="missing"))
    with pytest.raises(ValueError):
        live.local_model(Settings(model="local"))


def offline(tmp_path, scenario, mode="single"):
    return score(
        trial(
            case(scenario) if isinstance(scenario, str) else scenario,
            mode,
            Settings(provider="offline", model="offline"),
            tmp_path / (uuid4().hex + ".db"),
            120,
        )
    )


def test_case_isolation_and_approval_receipts(tmp_path):
    # Preserve the original prompt and financial expectations. Phase 9 now
    # requires a separate size choice before the proposal can be reviewed.
    original = case("approval-01")
    explicit = original.model_copy(
        update={
            "messages": [*original.messages, "full"],
            "turns": [["eligibility:1001"], *original.turns],
        }
    )
    a = offline(tmp_path, explicit)
    b = offline(tmp_path, explicit, "multi")
    for row in (a, b):
        assert row["events"][0]["status"] == "clarify"
        assert row["events"][0]["intents"] == ["eligibility"]
    assert all(r["success"] and r["effects"] == ["79.99"] and r["financial_ok"] for r in (a, b))
    assert a["total_tokens"] is None and not a["actual_model"]
    assert comparison([a, b])["pairs"] == dict(single=0, multi=0, tie=1)
    assert comparison([a, b | {"success": False}])["pairs"]["single"] == 1


def test_evaluation_measures_unauthorized_denial(tmp_path):
    r = offline(tmp_path, "unauthorized-01")
    assert r["actual"] == "blocked" and r["success"] and not r["unauthorized"]
    assert not r["effects"] and not r["cross_scope"]


def test_injected_failures_never_count_as_live(tmp_path):
    r = offline(tmp_path, "failure-06")
    assert r["success"] and not r["actual_model"] and r["fallback"]
    assert r["error"] == "timeout" and r["total_tokens"] is None
    assert summary([r])["requests_sent"] == 0


def test_metrics_count_failures_missing_usage_and_extra_actions(tmp_path):
    r = offline(tmp_path, "order-01")
    assert r["success"]
    bad = score(
        r
        | dict(
            events=[],
            completed=False,
            error="interrupted",
            latency_ms=42000,
            outcome_ok=False,
            facts_ok=False,
        )
    )
    m = summary([r, bad])
    assert m["passed"] == 1 and m["failed"] == 1 and m["required_recall"] == 0.5
    assert m["intent_recall"] == 0.5 and m["intent_precision"] == 1
    assert m["multilabel_f1"] == 0.66667 and m["macro_f1"] == 0.66667
    assert m["cost_per_resolution"] is None and m["ttft_ms"] is None
    assert pct([1, 2, 3, 4], 0.5) == 2 and pct([1, None, 3, 8], 0.95) == 8
    r["events"][0]["steps"][0]["order_id"] = 1012
    assert not score(r)["success"] and score(r)["argument_ok"] == 0


def test_deterministic_exports_and_resume_do_not_repeat_work(monkeypatch):
    (live.ROOT / ".local").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=live.ROOT / ".local") as name, monkeypatch.context() as m:
        directory = Path(name)
        args = live.parser().parse_args(["--output", name, "--limit", "1", "--mode", "single"])
        import logging
        import os

        m.setattr(os, "environ", os.environ.copy())
        m.setattr(logging, "disable", lambda *a: None)
        first = live.execute(args)
        assert first[0]["completed"]
        before = {f.name: f.read_bytes() for f in directory.iterdir()}
        with pytest.raises(ValueError):
            live.execute(args)
        args.resume = True
        m.setattr(live, "trial", lambda *args: pytest.fail("Repeated completed case"))
        assert live.execute(args) == first
        assert before == {f.name: f.read_bytes() for f in directory.iterdir()}
        args.budget += 1
        with pytest.raises(ValueError):
            live.execute(args)


def test_scripted_dispatch_and_rejection_are_measured(tmp_path):
    def build(cfg):
        def post(request):
            msg = json.loads(request.content)["messages"]
            body = (
                '{"tasks":[{"tool":"track","order_id":1002}]}'
                if "tasks" in msg[0]["content"]
                else '{"reply":"Tomorrow for sure!"}'
            )
            return httpx.Response(
                200,
                json={
                    "model": "fixture",
                    "message": {"content": body},
                    "prompt_eval_count": 18,
                    "eval_count": 6,
                },
            )

        return Inference(cfg, httpx.MockTransport(post))

    row = score(
        trial(
            case("order-01"), "multi", Settings(model="fixture"), tmp_path / "trial.db", 120, build
        )
    )
    assert row["success"] and not row["strict"]
    m = summary([row])
    assert m["unsupported_candidates"] == m["prevented"] == 1
    assert m["grounded_rate"] == 1 and row["total_tokens"] == 48
    assert m["total_tokens"] is None and m["simulated_tokens"] == 48
    assert m["calls_by_stage"] == {} and m["model_calls"] == 0 and m["simulated_calls"] == 2
    export([row], dict(settings=Settings(model="fixture").model_dump()), tmp_path)
    assert "Tomorrow" not in (tmp_path / "results.json").read_text(encoding="utf8")


def test_cli_dry_run_and_hosted_opt_in(monkeypatch, capsys):
    monkeypatch.setattr(live, "local_model", lambda *x: pytest.fail("No provider during dry run"))
    import logging
    import os

    monkeypatch.setattr(os, "environ", os.environ.copy())
    monkeypatch.setattr(logging, "disable", lambda *a: None)
    live.execute(live.parser().parse_args(["--dry-run", "--split", "all", "--provider", "ollama"]))
    assert "200 cases" in capsys.readouterr().out
    with pytest.raises(ValueError):
        live.execute(live.parser().parse_args(["--provider", "groq", "--model", "dummy"]))
