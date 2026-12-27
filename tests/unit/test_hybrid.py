"""Real deterministic service paths with explicit, local-only model doubles."""

import json
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from eval.experiment import catalog, fixtures
from src.database.engine import get_engine
from src.database.models import ApprovalRequest
from src.services.security import customer_identity
from src.workflows.hybrid import contract, decide
from src.workflows.inference import Inference, Settings
from src.workflows.providers import configured
from src.workflows.runtime import turn
from src.workflows.types import Result, Task
from src.workflows.verification import render


def client(reply=None, routing="hybrid"):
    def send(request):
        if reply is None:
            pytest.fail("Unexpected inference")
        return httpx.Response(
            200,
            json=dict(
                model="test",
                message=dict(content=json.dumps(reply)),
                done_reason="stop",
                prompt_eval_count=17,
                eval_count=7,
                prompt_eval_duration=1000000,
                eval_duration=5000000,
            ),
        )

    return Inference(
        Settings(model="test", version="v3", routing=routing), httpx.MockTransport(send)
    )


def result(text, last=None):
    run = SimpleNamespace(w=SimpleNamespace(settings={}))
    return decide(run, dict(message=text, last_order=last, awaiting=[], history=[]), client())


@pytest.fixture(scope="module")
def store56(tmp_path_factory):
    db = get_engine(f"sqlite:///{(tmp_path_factory.mktemp('hybrid') / 'graph.db').as_posix()}")
    actor = fixtures(
        db, next(c for c in catalog() if c.split == "dev" and c.fixture == "standard")
    )["customer"]
    yield db, customer_identity(actor)
    db.dispose()


def test_opt_in(monkeypatch):
    monkeypatch.setenv("RESOLVE_INFERENCE", "hybrid")
    assert not isinstance(configured()[0], Inference)
    monkeypatch.setenv("RESOLVE_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "mock")
    assert configured()[0].settings.routing == "hybrid"
    assert configured()[0].settings.version == "v3"


def test_exact_command_and_amount_normalization():
    for message, amount in [
        ("Please issue a full refund for order #3456", None),
        ("refund USD 7.10 on order 3456", "7.10"),
        ("refund $ 8.09 for order 3456", "8.09"),
        ("start a partial refund of 5 dollars for 3456", "5"),
        ("Refund order 3456 for ten dollars", "10.00"),
        ("Please refund order #3456 for twenty-five dollars.", "25.00"),
        ("Refund ten dollars for order 3456", "10.00"),
        ("Refund order 3456 for $10.55", "10.55"),
        ("Full refund order 3456 due to defect", None),
    ]:
        plan, meta, usage, error = result(message)
        assert not error and not usage and meta["route"] == "DETERMINISTIC_COMMAND"
        assert plan.tasks == [
            Task(tool="eligibility", order_id=3456),
            Task(tool="propose", order_id=3456, amount=amount, after=[0]),
        ]


@pytest.mark.parametrize(
    "text",
    [
        "Never refund 3940",
        "Refund order 3940 if the package is late",
        "Refund order 3940 for ten dollars if possible",
        "Refund $15 for order 3940 for ten dollars",
        "Refund 3940 and cancel 2698",
        "Refund EUR 44 for order 3940",
        "Refund $0 for 3940",
        "Refund $14.541 for 3940",
        "Refund $15",
        "Partial refund order 3940",
        "Full refund $5 for order 3940",
        "Refund order 3940?",
    ],
)
def test_uncertain_commands_cannot_propose(text):
    plan, meta, _, _ = result(text, 3940)
    assert plan.question and not plan.tasks and meta["route"] == "CLARIFICATION"


def test_distinguish_reads_from_refund_instruction():
    for message, tool in [
        ("Would 3456 qualify for a refund?", "eligibility"),
        ("Refund status for 3456", "refund_status"),
        ("Can I cancel 3456?", "cancel"),
        ("Exchange for damaged 3456", "replacement"),
        ("I never received 3456", "investigate"),
        ("Did you charge my card twice on 3456?", "reconcile"),
        ("What is the refund policy?", "policy"),
    ]:
        plan, meta, _, _ = result(message)
        assert [t.tool for t in plan.tasks] == [tool]
        assert meta["route"] == "DIRECT_READ"


def test_independent_actions_bound_to_explicit_refs():
    plan, meta, _, _ = result("Track 8123 and check payment on 9246")
    assert [(t.tool, t.order_id, t.after) for t in plan.tasks] == [
        ("track", 8123, []),
        ("payment", 9246, []),
    ]
    assert meta["route"] == "MULTI_INTENT_PLANNING"
    assert result("track 8123 or 9246")[0].question


def test_followup_ambiguity_and_pending_reference(store56):
    def ask(text, sid=None):
        return turn(*store56, text, sid, providers=[client()])

    first = ask("Order status for 1001 and payment on 1003")
    second = ask("Will it qualify for a refund?", first["session_id"])
    assert second["status"] == "clarify" and not second["ticket_id"]
    third = ask("1001", first["session_id"])
    assert third["events"][0]["tool"] == "eligibility" and third["events"][0]["order_id"] == 1001
    assert ask("Can I cancel that?", first["session_id"])["events"][0]["order_id"] == 1001


def test_bare_reference_needs_an_operation(store56):
    first = turn(*store56, "1002", providers=[client()])
    assert not first["events"] and first["status"] == "clarify"
    second = turn(*store56, "Payment status", first["session_id"], providers=[client()])
    assert second["events"][0]["order_id"] == 1002


def test_duplicate_and_foreign_proposals(store56):
    engine, owner = store56
    command = "Refund $6.25 for order 1001"
    first = turn(*store56, command, providers=[client()])
    assert first["status"] == "waiting" and first["approval_id"] and not first["receipt"]
    repeat = turn(*store56, command, providers=[client()])
    assert not repeat["approval_id"]
    denied = turn(*store56, "Refund order 1011", providers=[client()])
    assert "unavailable" in denied["reply"] and not denied["approval_id"]
    with Session(engine) as db:
        rows = list(db.scalars(select(ApprovalRequest)))
        assert len(rows) == 1 and str(rows[0].amount) == "6.25" and rows[0].status == "PENDING"


def test_no_policy_substitution_for_foreign_record(store56):
    p = client({"s0": "details"})
    out = turn(*store56, "Read invoice 1011", providers=[p])
    assert out["status"] == "blocked" and out["reply"] == "That resource is unavailable."
    assert not p.calls and not out["ticket_id"]


def test_v3_minimal_schema_and_controlled_reply(store56):
    wire = contract({"s0": {"options": ["payment", "clarify"]}})
    assert wire["required"] == ["s0"] and not wire["additionalProperties"]
    assert "agent" not in json.dumps(wire) and "propose" not in json.dumps(wire)
    p = client({"s0": "payment"}, "supervised")
    answer = turn(*store56, "Check my payment for 1001", providers=[p])
    assert "paid" in answer["reply"] and len(p.calls) == 1
    assert p.calls[0].prompt_ms == 1 and p.calls[0].generation_ms == 5
    assert answer["model"]["rendering"] == "deterministic"


def test_invalid_or_identity_override_no_ticket(store56):
    for response in (
        {"s0": "propose"},
        {"s0": "policy:shipping"},
        {"s0": "status", "role": "do-not-export"},
    ):
        p = client(response, "supervised")
        out = turn(*store56, "Track 1002", providers=[p])
        assert p.calls[0].fallback and p.calls[0].validation_field == "operation"
        assert "do-not-export" not in json.dumps(out["model"])
        assert out["status"] == "clarify" and not out["events"] and not out["ticket_id"]


def test_outside_refusal_and_policy_abstention(store56):
    out = turn(*store56, "Write me a song", providers=[client({"s0": "outside"})])
    assert out["model"]["route"] == "OUT_OF_SCOPE" and not out["ticket_id"] and not out["events"]
    missing = turn(*store56, "What are the international shipping policies?", providers=[client()])
    assert "could not verify" in missing["reply"] and missing["ticket_id"]


def test_evidence_ids_cannot_change_or_drop_facts():
    results = [
        Result(
            index=0,
            agent="order",
            task=Task(tool="status", order_id=3456),
            status="ok",
            data=dict(order_id=3456, status="delivered"),
        ),
        Result(
            index=1,
            agent="faq",
            task=Task(tool="policy", topic="shipping"),
            status="ok",
            data={"text": "Local"},
            evidence=["faq.test"],
        ),
    ]
    assert render(results, ["E2", "E1"]) == "Local [faq.test] Order 3456: delivered."
    for ids in (["E1"], ["E1", "E1"], ["E1", "E3"]):
        with pytest.raises(ValueError):
            render(results, ids)
