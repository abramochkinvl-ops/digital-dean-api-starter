import json
from tests.practice07_support import (
    p07_lab,
    p07_db,
    p06_seed,
    p06_settings,
    headers,
    events,
)
from app.practice07.inspect import read_history


def test_history_evidence(p07_lab):
    client, path, ids, _, logs = p07_lab
    res = client.patch(
        f"/api/v1/courses/11/grades/{ids['student_a']}",
        headers=headers(p07_lab, "teacher_a"),
        json={"grade": 81},
    )
    assert res.status_code == 200
    rid = res.headers["x-request-id"]
    (row,) = read_history(path, request_id=rid)
    (event,) = [
        e
        for e in events(logs)
        if e["event"] == "grade.updated" and e["request_id"] == rid
    ]
    assert (
        row["actor_id"] == event["actor_id"]
        and row["old_values"]["grade"] == 80
        and row["new_values"]["grade"] == 81
    )
    print("AUDIT", json.dumps(row))
