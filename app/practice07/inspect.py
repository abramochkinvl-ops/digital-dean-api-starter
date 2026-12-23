"""Implementation: local read-only inspection, no HTTP access or write connection."""

import argparse
import json
from pathlib import Path
from app.db.connection import DB_PATH


def read_history(
    path: Path, *, request_id: str | None = None, limit: int = 100
) -> list[dict]:
    """Open existing path.resolve().as_uri()+'?mode=ro', uri=True; always close.

    Parameterize request_id, require canonical UUID4 when present, limit int1..100.
    SELECT only explicit grade_audit fields, ORDER BY id, optional request_id.
    Decode old_values/new_values as JSON objects or None in returned dicts.
    Missing DB must fail without creating it. No plaintext SQL construction,
    autocommit writes, real credentials or local-path exception disclosure.
    """
    import sqlite3
    from contextlib import closing
    from .events import canonical_request_id

    if (
        type(limit) != int
        or not 1 <= limit <= 100
        or request_id is not None
        and not canonical_request_id(request_id)
    ):
        raise ValueError("invalid filter")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        rows = list(
            map(
                dict,
                db.execute(
                    "SELECT id,actor_id,occurred_at,operation,request_id,old_values,new_values FROM grade_audit WHERE (? IS NULL OR request_id=?) ORDER BY id LIMIT ?",
                    (request_id, request_id, limit),
                ),
            )
        )
        for row in rows:
            for k in ("old_values", "new_values"):
                if row[k] != None:
                    row[k] = json.loads(row[k])
        return rows


def main():
    parser = argparse.ArgumentParser(description="Read local synthetic grade audit")
    parser.add_argument("--database", type=Path, default=DB_PATH)
    parser.add_argument("--request-id")
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    try:
        rows = read_history(args.database, request_id=args.request_id, limit=args.limit)
    except Exception:
        parser.exit(1, "audit inspection failed\n")
    print(json.dumps(rows, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
