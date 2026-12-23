"""Implementation: atomic additive migration and all five audit triggers."""

from pathlib import Path
from app.db.connection import DB_PATH

TABLE_SQL = """CREATE TABLE IF NOT EXISTS grade_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER NOT NULL CHECK(actor_id > 0),
    occurred_at TEXT NOT NULL,
    operation TEXT NOT NULL CHECK(operation IN ('INSERT','UPDATE','DELETE')),
    request_id TEXT NOT NULL,
    old_values TEXT,
    new_values TEXT,
    CHECK((operation='INSERT' AND old_values IS NULL AND new_values IS NOT NULL)
       OR (operation='UPDATE' AND old_values IS NOT NULL AND new_values IS NOT NULL)
       OR (operation='DELETE' AND old_values IS NOT NULL AND new_values IS NULL))
)"""
TRIGGER_NAMES = {
    "p07_grade_insert",
    "p07_grade_update",
    "p07_grade_delete",
    "p07_audit_no_update",
    "p07_audit_no_delete",
}


def trigger_statements() -> tuple[str, ...]:
    """Return five CREATE TRIGGER IF NOT EXISTS statements.

    grade AFTER INSERT/UPDATE/DELETE: require active existing p07_actor_id(),
    use p07_request_id()/p07_now(), and before/after p07_snapshot() values.
    UPDATE compares all four OLD/NEW fields with IS NOT, not UPDATE OF.
    Identical full-row UPDATE creates no history. INSERT/DELETE always do.
    grade_audit BEFORE UPDATE/DELETE: RAISE(ABORT,'audit history is append only').
    No REPLACE or manual audit insertion from an HTTP handler.
    """
    fields = ("student_id", "teacher_id", "course_id", "grade")

    def snap(prefix):
        return "p07_snapshot(" + ",".join(prefix + "." + f for f in fields) + ")"

    changed = " OR ".join(f"OLD.{f} IS NOT NEW.{f}" for f in fields)
    statements = []
    for op in ("INSERT", "UPDATE", "DELETE"):
        old = "NULL" if op == "INSERT" else snap("OLD")
        new = "NULL" if op == "DELETE" else snap("NEW")
        when = " WHEN " + changed if op == "UPDATE" else ""
        statements.append(f"""CREATE TRIGGER IF NOT EXISTS p07_grade_{op.lower()} AFTER {op} ON grade{when}
        BEGIN
        SELECT RAISE(ABORT,'invalid actor') WHERE NOT EXISTS(SELECT 1 FROM user WHERE id=p07_actor_id() AND status_id=1);
        INSERT INTO grade_audit(actor_id,occurred_at,operation,request_id,old_values,new_values)
        VALUES(p07_actor_id(),p07_now(),'{op}',p07_request_id(),{old},{new}); END""")
    for op in ("UPDATE", "DELETE"):
        statements.append(
            f"CREATE TRIGGER IF NOT EXISTS p07_audit_no_{op.lower()} BEFORE {op} ON grade_audit BEGIN SELECT RAISE(ABORT,'audit history is append only'); END"
        )
    return tuple(statements)


def migrate_database(path: Path = DB_PATH) -> None:
    """Require complete P6 schema and clean FKs; one explicit write transaction.

    Create TABLE_SQL, triggers and index ix_p07_audit_request(request_id).
    Verify expected audit columns, trigger definitions and index on rerun;
    reject conflicting pre-existing objects without removing/replacing them.
    Preserve users, password records, enrollments and grades, with no backfill
    of invented past events. Failure rolls back DDL and all changes.
    """
    from app.db.connection import open_database, write_transaction

    with open_database(path) as db, write_transaction(db):
        for t in (
            "user",
            "status",
            "role",
            "user_role",
            "course",
            "grade",
            "course_teacher",
            "course_student",
        ):
            db.execute(f"SELECT * FROM {t} LIMIT 0")
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise ValueError("broken references")
        for sql in (
            TABLE_SQL,
            *trigger_statements(),
            "CREATE INDEX IF NOT EXISTS ix_p07_audit_request ON grade_audit(request_id)",
        ):
            db.execute(sql)
            name = sql.split()[5]
            row = db.execute(
                "SELECT sql FROM sqlite_master WHERE name=?", (name,)
            ).fetchone()
            if not row or row[0] != sql.replace("IF NOT EXISTS ", ""):
                raise ValueError("schema conflict")


if __name__ == "__main__":
    migrate_database()
    print("Practical 7 audit migration completed")
