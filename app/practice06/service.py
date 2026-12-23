"""Student business logic; all writes recheck the actor INSIDE their transaction."""

from pathlib import Path
from app.schemas.user_account import UserCreate, UserPublic
from .models import (
    Principal,
    Me,
    CourseInput,
    CoursePublic,
    GradeCreate,
    GradeChange,
    GradePublic,
    EnrollmentPublic,
)


from app.practice07.database import open_audited_database
from app.practice07.context import audit_for_actor
from app.practice07.hooks import emit_domain
from contextlib import contextmanager, nullcontext
import sqlite3
from app.db.connection import open_database, write_transaction
from app.security.passwords import verify_password, make_password_record
from .policy import AuthenticationRequired, Forbidden, Conflict, NotFound, Role

PUBLIC = "SELECT id,name,email,login,status_id FROM user"


def one(db, sql, args):
    row = db.execute(sql, args).fetchone()
    if not row:
        raise NotFound
    return row


def identity(db, uid):
    rows = db.execute(
        "SELECT u.status_id,r.name FROM user u LEFT JOIN user_role ur ON ur.user_id=u.id LEFT JOIN role r ON r.id=ur.role_id WHERE u.id=?",
        (uid,),
    ).fetchall()
    if not rows or rows[0][0] != 1:
        raise AuthenticationRequired
    if len(rows) != 1 or rows[0][1] not in Role:
        raise Forbidden
    return Principal(id=uid, role=Role(rows[0][1]))


class DeanService:
    def __init__(self, database_path):
        self.database_path = Path(database_path)

    @contextmanager
    def scope(self, uid, roles, write=False, course=None):
        try:
            with (
                (
                    open_audited_database(self.database_path, audit_for_actor(uid))
                    if write
                    else open_database(self.database_path)
                ) as db,
                write_transaction(db) if write else nullcontext(),
            ):
                actor = identity(db, uid)
                if actor.role not in roles.split():
                    raise Forbidden
                if course is not None:
                    one(db, "SELECT id FROM course WHERE id=?", (course,))
                    if actor.role != "manager":
                        one(
                            db,
                            f"SELECT 1 FROM course_{actor.role} WHERE course_id=? AND {actor.role}_id=?",
                            (course, uid),
                        )
                yield db, actor.role
        except sqlite3.IntegrityError as exc:
            if exc.sqlite_errorname in (
                "SQLITE_CONSTRAINT_UNIQUE",
                "SQLITE_CONSTRAINT_PRIMARYKEY",
                "SQLITE_CONSTRAINT_FOREIGNKEY",
            ):
                raise Conflict from None
            raise

    def authenticate(self, login, password):
        with open_database(self.database_path) as db:
            row = db.execute(
                "SELECT id,password,salt,status_id FROM user WHERE login=?", (login,)
            ).fetchone()
            if not row or not verify_password(password, row[1], row[2]) or row[3] != 1:
                raise AuthenticationRequired
            return row[0]

    def principal(self, user_id):
        with open_database(self.database_path) as db:
            return identity(db, user_id)

    def me(self, actor_id):
        with self.scope(actor_id, "admin teacher manager student") as (db, r):
            return Me(
                id=actor_id,
                login=one(db, "SELECT login FROM user WHERE id=?", (actor_id,))[0],
                role=r,
            )

    def list_users(self, actor_id, limit, offset):
        with self.scope(actor_id, "admin") as (db, _):
            return [
                UserPublic(**x)
                for x in db.execute(
                    PUBLIC + " ORDER BY id LIMIT ? OFFSET ?", (limit, offset)
                )
            ]

    def get_user(self, actor_id, user_id):
        with self.scope(actor_id, "admin") as (db, _):
            return UserPublic(**one(db, PUBLIC + " WHERE id=?", (user_id,)))

    def create_user(self, actor_id, data):
        h, s = make_password_record(data.password.get_secret_value())
        with self.scope(actor_id, "admin", True) as (db, _):
            uid = db.execute(
                "INSERT INTO user(name,email,login,password,salt,status_id) VALUES(?,?,?,?,?,?)",
                (data.name, str(data.email), data.login, h, s, data.status_id),
            ).lastrowid
            return UserPublic(**one(db, PUBLIC + " WHERE id=?", (uid,)))

    def set_status(self, actor_id, user_id, status_id):
        with self.scope(actor_id, "admin", True) as (db, _):
            db.execute("UPDATE user SET status_id=? WHERE id=?", (status_id, user_id))
            return UserPublic(**one(db, PUBLIC + " WHERE id=?", (user_id,)))

    def list_courses(self, actor_id, limit, offset):
        with self.scope(actor_id, "manager teacher student") as (db, r):
            sql = "SELECT * FROM course"
            args = ()
            if r != "manager":
                sql += f" WHERE id IN (SELECT course_id FROM course_{r} WHERE {r}_id=?)"
                args = (actor_id,)
            return [
                CoursePublic(**x)
                for x in db.execute(
                    sql + " ORDER BY id LIMIT ? OFFSET ?", args + (limit, offset)
                )
            ]

    def get_course(self, actor_id, course_id):
        with self.scope(actor_id, "manager teacher student", False, course_id) as (
            db,
            _,
        ):
            return CoursePublic(
                **one(db, "SELECT * FROM course WHERE id=?", (course_id,))
            )

    def create_course(self, actor_id, data):
        with self.scope(actor_id, "manager", True) as (db, _):
            return CoursePublic(
                id=db.execute(
                    "INSERT INTO course(name) VALUES(?)", (data.name,)
                ).lastrowid,
                name=data.name,
            )

    def update_course(self, actor_id, course_id, data):
        with self.scope(actor_id, "manager", True, course_id) as (db, _):
            db.execute("UPDATE course SET name=? WHERE id=?", (data.name, course_id))
            return CoursePublic(id=course_id, name=data.name)

    def delete_course(self, actor_id, course_id):
        with self.scope(actor_id, "manager", True, course_id) as (db, _):
            if db.execute(
                "SELECT 1 FROM grade WHERE course_id=? LIMIT 1", (course_id,)
            ).fetchone():
                raise Conflict
            db.execute("DELETE FROM course WHERE id=?", (course_id,))

    def link(self, actor_id, course_id, user_id, role, remove=False):
        roles = "manager teacher" if role == "student" and not remove else "manager"
        if role not in ("student", "teacher"):
            raise Forbidden
        with self.scope(actor_id, roles, True, course_id) as (db, _):
            if remove:
                db.execute(
                    f"DELETE FROM course_{role} WHERE course_id=? AND {role}_id=?",
                    (course_id, user_id),
                )
                return
            one(db, "SELECT id FROM user WHERE id=?", (user_id,))
            if not db.execute(
                "SELECT 1 FROM user_role ur JOIN role r ON r.id=ur.role_id WHERE ur.user_id=? AND r.name=?",
                (user_id, role),
            ).fetchone():
                raise Conflict
            db.execute(
                f"INSERT INTO course_{role} VALUES(?,?) ON CONFLICT DO NOTHING",
                (course_id, user_id),
            )
            return EnrollmentPublic(course_id=course_id, user_id=user_id, role=role)

    def assign_teacher(self, actor_id, course_id, user_id):
        return self.link(actor_id, course_id, user_id, "teacher")

    def remove_teacher(self, actor_id, course_id, user_id):
        return self.link(actor_id, course_id, user_id, "teacher", True)

    def enroll_student(self, actor_id, course_id, user_id):
        return self.link(actor_id, course_id, user_id, "student")

    def withdraw_student(self, actor_id, course_id, user_id):
        return self.link(actor_id, course_id, user_id, "student", True)

    def list_grades(self, actor_id, course_id, limit, offset):
        with self.scope(actor_id, "manager teacher", False, course_id) as (db, r):
            return [
                GradePublic(**x)
                for x in db.execute(
                    "SELECT * FROM grade WHERE course_id=? AND (?='manager' OR teacher_id=?) ORDER BY student_id LIMIT ? OFFSET ?",
                    (course_id, r, actor_id, limit, offset),
                )
            ]

    def save_grade(self, uid, cid, sid, value, update):
        with self.scope(uid, "teacher", True, cid) as (db, _):
            if not db.execute(
                "SELECT 1 FROM course_student cs JOIN user_role ur ON cs.student_id=ur.user_id JOIN role r ON r.id=ur.role_id WHERE cs.course_id=? AND cs.student_id=? AND r.name='student'",
                (cid, sid),
            ).fetchone():
                raise Conflict
            kind = "grade.created"
            if update:
                old = one(
                    db,
                    "SELECT grade FROM grade WHERE course_id=? AND student_id=? AND teacher_id=?",
                    (cid, sid, uid),
                )[0]
                kind = "grade.unchanged" if old == value else "grade.updated"
                if not db.execute(
                    "UPDATE grade SET grade=? WHERE course_id=? AND student_id=? AND teacher_id=?",
                    (value, cid, sid, uid),
                ).rowcount:
                    raise NotFound
            else:
                db.execute(
                    "INSERT INTO grade(student_id,teacher_id,course_id,grade) VALUES(?,?,?,?)",
                    (sid, uid, cid, value),
                )
        emit_domain(
            kind,
            "unchanged" if kind == "grade.unchanged" else "success",
            course_id=cid,
            student_id=sid,
            committed=True,
        )
        return GradePublic(student_id=sid, teacher_id=uid, course_id=cid, grade=value)

    def create_grade(self, actor_id, course_id, data):
        return self.save_grade(actor_id, course_id, data.student_id, data.grade, False)

    def update_grade(self, actor_id, course_id, student_id, data):
        return self.save_grade(actor_id, course_id, student_id, data.grade, True)

    def own_grades(self, actor_id, limit, offset):
        with self.scope(actor_id, "student") as (db, _):
            return [
                GradePublic(**x)
                for x in db.execute(
                    "SELECT * FROM grade WHERE student_id=? ORDER BY course_id LIMIT ? OFFSET ?",
                    (actor_id, limit, offset),
                )
            ]
