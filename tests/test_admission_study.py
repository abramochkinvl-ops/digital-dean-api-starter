from tests.practice08_support import (
    p08_lab,
    p07_lab,
    p07_db,
    p06_seed,
    p06_settings,
    login,
    events,
    rows,
)
from app.practice08.limiter import FixedWindowLimiter
from app.practice08.settings import LimitSettings


def test_callback_study():
    now = 0
    gate = FixedWindowLimiter(LimitSettings(), lambda: now)
    calls = []

    def callback():
        calls.append(1)

    for _ in range(8):
        callback()
    assert len(calls) == 8
    calls.clear()
    for _ in range(8):
        if gate.admit().allowed:
            callback()
    assert len(calls) == 5
    now = 59.9
    assert gate.admit().retry_after == 1
    now = 60
    assert gate.admit().allowed


def test_controlled_evidence(p08_lab):
    lab = p08_lab
    assert login(lab).status_code == 200
    assert login(lab).status_code == 200
    denied = login(lab)
    assert denied.status_code == 429 and not rows(lab.prior[1])
    rid = denied.headers["x-request-id"]
    found = [x for x in events(lab.prior[4]) if x["request_id"] == rid]
    assert [x["event"] for x in found] == ["auth.login_limited", "http.completed"]
    import json

    print(
        "LIMIT",
        json.dumps([{k: v for k, v in e.items() if v is not None} for e in found]),
    )
    lab.clock.advance(10)
    assert login(lab).status_code == 200
