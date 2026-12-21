import json
from datetime import timedelta
from types import SimpleNamespace

import httpx

from src.database.models import now
from src.workflows.gateway import Circuits, Gateway, Route
from src.workflows.inference import Inference, Settings
from src.workflows.providers import MockProvider, configured
from src.workflows.telemetry import aggregate, observe, price, snapshot


def job():
    return SimpleNamespace(
        w=SimpleNamespace(deadline=now() + timedelta(seconds=10)),
        limits=SimpleNamespace(retries=2),
        spend=lambda *_: None,
    )


def test_offline_never_activates_a_fallback(monkeypatch):
    monkeypatch.setenv("RESOLVE_FALLBACK", "groq")
    assert isinstance(configured()[0], MockProvider) and len(configured()) == 1
    cfg = Settings(provider="offline", model="fixture")
    alternate = Route(Settings(model="other"))
    router = Gateway(Route(cfg), alternate, Circuits(), complex_routing=True)
    client = Inference(cfg, router=router)
    response = client.generate(job(), "answer", "", {"blocks": [1, 2]})
    assert response.error == "offline" and not response.sent and not response.actual


def test_routing_capability_complexity_and_deadline():
    a, b = Route(Settings(model="small")), Route(Settings(model="large"))
    router = Gateway(a, b, Circuits(), complex_routing=True)
    assert router.select("plan", {"s0": {}}, 10)[0] == a
    assert router.select("plan", {"s0": {}, "s1": {}}, 10)[0] == b
    assert router.select("answer", {"blocks": [1, 2]}, 1)[0] == a
    assert router.select("answer", {}, 0) == (None, "deadline")
    limited = Route(a.target, frozenset({"tools"}))
    assert Gateway(limited, b).select("plan", {}, 10) == (b, "unsupported_capability")
    assert Gateway(limited).select("plan", {}, 10) == (None, "unsupported_capability")


def test_structured_failover_uses_authorized_alternate_only():
    seen = []

    def send(request):
        name = json.loads(request.content)["model"]
        seen.append(name)
        if name == "small":
            raise httpx.ReadTimeout("test")
        return httpx.Response(200, json=dict(model=name, message={"content": '{"reply":"OK"}'}))

    cfg = Settings(model="small", retries=2)
    client = Inference(
        cfg,
        httpx.MockTransport(send),
        Gateway(Route(cfg), Route(Settings(model="large")), Circuits()),
    )
    result = client.generate(job(), "answer", "", {})
    assert result.structured == {"reply": "OK"} and result.retry == 1
    assert seen == ["small", "large"] and client.calls[0].error == "timeout"
    assert result.simulated and not result.actual


def test_quota_cooldown_and_recovery():
    t = [1]
    cfg = Settings(model="small", retries=2)
    router = Gateway(Route(cfg), circuits=Circuits(clock=lambda: t[0]))
    responses = [
        httpx.Response(429, headers={"Retry-After": "12"}),
        httpx.Response(200, json=dict(model="small", message={"content": '{"reply":"OK"}'})),
    ]
    client = Inference(cfg, httpx.MockTransport(lambda _: responses.pop(0)), router)
    assert client.generate(job(), "answer", "", {}).error == "rate_limit"
    second = client.generate(job(), "answer", "", {})
    assert second.error == "circuit_open" and not second.sent and len(responses) == 1
    t[0] += 13
    assert client.generate(job(), "answer", "", {}).health == "healthy"


def test_breaker_one_probe_isolated_by_model():
    t = [10]
    c = Circuits(2, 5, lambda: t[0])
    assert c.record("a", "timeout") == "degraded"
    assert c.record("a", "provider_failure") == "open"
    assert not c.admit("a") and c.admit("b")
    t[0] += 5
    assert c.admit("a") and not c.admit("a")
    assert c.record("a", "timeout") == "open"
    t[0] += 5
    assert c.admit("a") and c.record("a", None) == "healthy" and c.admit("a")


def test_invalid_output_bounded_and_private():
    cfg = Settings(model="small", retries=5)
    provider = Inference(
        cfg,
        httpx.MockTransport(
            lambda _: httpx.Response(200, json={"model": "small", "message": {"content": "secret"}})
        ),
    )
    result = provider.generate(job(), "answer", "", {})
    assert result.error == "invalid_output" and len(provider.calls) == 3
    assert "secret" not in str(provider.trace())
    assert observe(result.model_dump())["validation"] == "failed"


def test_allowlisted_fields_and_accounting(monkeypatch):
    monkeypatch.setenv("RESOLVE_VERIFIED_PRICES", '{"groq/test":["1.5","2"]}')
    data = dict(
        provider="groq",
        model="test",
        request_id="private",
        input_tokens=10,
        output_tokens=2,
        sent=True,
        latency_ms=3,
        stage="answer",
        text="private",
        tool_calls=["private"],
        actual=True,
    )
    w = SimpleNamespace(
        id="ref", request_id="private", settings={"mode": "multi"}, counters={"task:0": 2}
    )
    out = dict(
        events=[dict(tool="payment", status="ok", arguments="private")],
        model=dict(
            routing="hybrid",
            version="v3",
            calls=[
                data,
                dict(data, latency_ms=50, error="invalid_output", retry=1, fallback=True),
                dict(data, simulated=True),
            ],
        ),
    )
    rec = snapshot(w, out)
    assert "private" not in json.dumps(rec)
    report = aggregate([rec])
    assert report["requests"] == 2 and report["tokens"] == 24 and report["simulated"] == 1
    assert report["usd"] == "0.000038" and report["error_rate"] == 50
    assert report["p50"] == 3 and report["p95"] == 50
    assert report["fallbacks"] == report["retries"] == 1 and report["tools"] == {"payment": 2}
    assert observe(dict(data, model="sk-" + "x" * 33))["model"] is None


def test_unknown_and_invalid_prices_and_usage(monkeypatch):
    monkeypatch.setenv("RESOLVE_VERIFIED_PRICES", '{"groq/test":["NaN","1"]}')
    assert price("groq", "test", 1, 2) is None
    assert price("groq", "other", 1, 2) is None
    call = observe(dict(provider="groq", model="test", sent=True, input_tokens=12))
    result = aggregate([dict(mode="supervised", route=None, tools={}, calls=[call])])
    assert result["tokens"] is result["p50"] is result["usd"] is None
    assert aggregate([])["error_rate"] is None
