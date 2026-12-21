"""Both legacy checks saw the same refundable order before either writer ran."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from src import tools
from src.backend.db import Refund, get_engine, get_session_factory
from src.backend.seed import seed


def test_two_callers_cannot_both_start_a_full_refund(tmp_path, monkeypatch):
    engine = get_engine(f"sqlite:///{(tmp_path / 'race.db').as_posix()}")
    original = tools._engine
    tools.configure_db(engine)
    sessions = get_session_factory(engine)
    with sessions() as session:
        seed(session)
    checked = Barrier(2, timeout=15)
    start = Barrier(2, timeout=15)
    read = tools.check_refund_eligibility

    def synchronize_legacy_read(order_id):
        result = read(order_id)
        checked.wait()
        return result

    def request(reason):
        start.wait()
        return tools.initiate_refund(1001, reason)

    monkeypatch.setattr(tools, "check_refund_eligibility", synchronize_legacy_read)
    try:
        with ThreadPoolExecutor(2) as pool:
            outcomes = list(pool.map(request, ["damaged", "wrong item"]))
        assert sum(bool(r.get("success")) for r in outcomes) == 1, outcomes
        with sessions() as session:
            assert session.query(Refund).filter_by(order_id=1001, status="requested").count() == 1
    finally:
        tools._engine = original
        engine.dispose()
