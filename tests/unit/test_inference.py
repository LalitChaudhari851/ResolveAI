"""Transport doubles exercise parsing and the actual graph without real provider IO."""

import json
from types import SimpleNamespace

import httpx
import pytest
from pydantic import ValidationError

from src.workflows.inference import Decision, Inference, Settings, grounded, validated
from src.workflows.runtime import turn
from src.workflows.types import Limits


@pytest.fixture(scope="module")
def store(tmp_path_factory):
    from eval.experiment import catalog, fixtures
    from src.database.engine import get_engine

    db = get_engine(f"sqlite:///{(tmp_path_factory.mktemp('inference') / 'store.db').as_posix()}")
    fixtures(db, catalog()[0])
    yield db
    db.dispose()


def fake(*replies, **config):
    queue = list(replies)

    def send(request):
        assert request.url.host == "127.0.0.1" and "authorization" not in request.headers
        data = json.loads(request.content)
        assert data["stream"] is False and "messages" in data
        response = queue.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, int):
            return httpx.Response(response)
        return httpx.Response(200, json=response)

    return Inference(Settings(model="test", **config), httpx.MockTransport(send))


def local(content, **kw):
    return dict(model="test", message=dict(content=content), **kw)


def test_local_structured_counts_and_redacted_metadata():
    model = fake(
        local('{"tasks":[{"tool":"details","order_id":4172}]}', prompt_eval_count=14, eval_count=9)
    )
    r = model.request("plan", "plan", {}, 10)
    assert r.simulated and not r.actual and r.sent and r.total_tokens == 23
    assert r.structured["tasks"][0]["order_id"] == 4172
    assert "4172" not in str(model.trace())
    assert r.retry == 0 and not r.fallback


def test_usage_missing_and_partial_is_unknown():
    p = fake(local('{"reply":"ok"}', prompt_eval_count=22))
    r = p.request("answer", "", {}, 20)
    assert r.input_tokens == 22 and r.output_tokens is None and r.total_tokens is None
    assert p.trace()[1] == {"input_tokens": 22}


def test_native_tool_and_repair_distinct():
    p = fake(
        dict(
            model="test",
            message=dict(
                tool_calls=[
                    {"function": dict(name="plan", arguments={"tasks": [{"tool": "history"}]})}
                ]
            ),
        ),
        structured="tools",
    )
    r = p.request("plan", "", {}, 5)
    assert not r.error and r.tool_calls and not r.repaired
    r = fake(local('```json\n{"reply":"ok"}\n```')).request("answer", "", {}, 1)
    assert r.repaired and not r.error


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (httpx.ReadTimeout("synthetic"), "timeout"),
        (400, "unsupported_capability"),
        (429, "rate_limit"),
        (503, "provider_failure"),
        (local("broken"), "invalid_output"),
        (local('{"tasks":[{"tool":"pay"}]}'), "invalid_output"),
    ],
)
def test_provider_failures_classified(value, expected):
    r = fake(value).request("plan", "", {}, 1)
    assert r.error == expected and not r.fallback


def test_config_rejects_cloud_and_missing_groq(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(ValidationError):
        Settings(model="example:cloud")
    with pytest.raises(ValidationError):
        Settings(model="")
    p = Inference(Settings(provider="groq", model="test"))
    r = p.request("plan", "", {}, 1)
    assert not r.sent and not r.actual and r.error == "missing_credentials"


def test_hosted_usage_shape_without_network(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fixture")

    def send(request):
        assert request.url.host == "api.groq.com"
        return httpx.Response(
            200,
            json=dict(
                choices=[{"message": {"content": '{"reply":"ok"}'}}],
                usage=dict(prompt_tokens=8, completion_tokens=2),
            ),
        )

    p = Inference(
        Settings(provider="groq", model="test", structured="json"), httpx.MockTransport(send)
    )
    r = p.request("answer", "", {}, 2)
    assert r.total_tokens == 10 and r.inference_ms is None and not r.error


@pytest.mark.parametrize(
    "step",
    [
        {"tool": "status", "order_id": 2044, "tenant_id": 3},
        {"tool": "eligibility", "order_id": 2044, "agent": "order"},
        {"tool": "status", "order_id": 2000},
        {"tool": "track", "order_id": 2044, "after": [0]},
        {"tool": "status", "order_id": 2044, "after": [-1]},
        {"tool": "settle", "order_id": 2044},
        {"tool": "payment", "order_id": 2044, "amount": "1.00"},
        {"tool": "status", "order_id": "2044"},
        {"tool": "policy", "order_id": 2044, "topic": "contact"},
    ],
)
def test_no_untrusted_task_or_identity(step):
    with pytest.raises(ValueError):
        validated(None, dict(message="Order 2044", last_order=None), Decision(tasks=[step]))


def test_references_dependencies_and_clarification():
    with pytest.raises(ValidationError):
        Decision(tasks=[dict(tool="status")] * 9)
    plan = validated(
        None,
        dict(message="What is in it?", last_order=4822),
        Decision(
            tasks=[
                dict(tool="details", order_id=4822),
                dict(tool="eligibility", order_id=4822, after=[0]),
            ]
        ),
    )
    assert plan.tasks[1].after == [0] and plan.tasks[1].agent == "refund"
    assert validated(
        None, dict(message="Which parcel?", last_order=None), Decision(tasks=[dict(tool="track")])
    ).question


def test_model_amount_must_agree_with_independent_command():
    run = SimpleNamespace(w=SimpleNamespace(settings={}))
    state = dict(message="Refund $18 for order 3456", last_order=None, awaiting=[])

    def request(amount):
        return Decision(tasks=[dict(tool="request_refund", order_id=3456, amount=amount)])

    with pytest.raises(ValueError):
        validated(run, state, request("81.00"))
    assert validated(run, state, request("18.00")).tasks[-1].amount == "18"


def test_grounding_requires_complete_multiset():
    blocks = [["A.", "Alternative."], ["B."]]
    assert grounded("Here is what I found. B. Alternative.", blocks)
    for text in ("A.", "A. A.", "B. A. Refund settled.", "B. A. Tracking 0000", ""):
        assert not grounded(text, blocks)


def test_real_graph_rejects_unsupported_candidate_and_accounts_retries(store, owner):
    p = fake(
        429,
        local('{"tasks":[{"tool":"status","order_id":1002}]}', prompt_eval_count=10, eval_count=5),
        local(
            '{"reply":"Refund approved and delivered yesterday."}',
            prompt_eval_count=12,
            eval_count=6,
        ),
        retries=1,
    )
    result = turn(store, owner, "Is 1002 on the way?", providers=[p])
    assert "shipped" in result["reply"] and "yesterday" not in result["reply"]
    assert p.calls[-1].unsupported and p.calls[-1].fallback
    assert result["retries"] == 1 and result["counters"]["models"] == 3
    assert "total_tokens" not in result["usage"]


def test_no_budget_no_transport_or_hidden_offline_success(store, owner):
    p = fake()
    result = turn(store, owner, "Which item in 1002?", providers=[p], limits=Limits(models=0))
    assert not p.calls[0].sent and p.calls[0].fallback and result["error"] == "models_limit"
    assert result["status"] == "escalated"


def test_revised_prompt_handles_no_id_and_domain_selection(store, owner):
    from src.workflows.inference import schema

    spec = schema("plan", "v2", dict(message="Where is it?", last_order=None))
    item = spec["properties"]["tasks"]["items"]
    assert "order_id" not in item["properties"] and "agent" in item["required"]
    p = fake(local('{"tasks":[{"agent":"order","tool":"cancel"}]}'), version="v2")
    r = turn(store, owner, "Can I cancel my order?", providers=[p])
    assert r["status"] == "clarify" and r["model"]["calls"][0]["decision_domains"] == ["order"]


def test_revised_specialist_dispute_and_grounded_reply(store, owner):
    p = fake(
        local('{"tasks":[{"agent":"payment","tool":"reconcile","order_id":1001}]}'),
        local(
            '{"reply":"Order 1001: payment paid. One payment record is available. A second charge cannot be confirmed from this record."}'
        ),
        version="v2",
    )
    r = turn(store, owner, "Two debits for 1001", providers=[p])
    assert r["ticket_id"] and r["events"][0]["agent"] == "payment" and not p.calls[-1].fallback


def test_revised_plan_requires_domain_and_known_order(store, owner):
    p = fake(local('{"tasks":[{"tool":"status","order_id":1002}]}'), version="v2")
    r = turn(store, owner, "Find order 1002", providers=[p])
    assert r["error"] == "invalid_plan" and p.calls[0].fallback


def test_policy_question_requires_topic_without_owner_fields(store, owner):
    p = fake(
        local('{"tasks":[{"agent":"faq","tool":"policy","topic":"shipping"}]}'),
        local('{"reply":"Instant free shipping."}'),
        version="v2",
    )
    r = turn(store, owner, "Tell me shipping options", providers=[p])
    assert "[faq.v1.shipping]" in r["reply"] and p.calls[-1].unsupported
