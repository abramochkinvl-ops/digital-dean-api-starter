"""Student task: persistent account operations on separate short connections."""

from pathlib import Path

from app.db.connection import open_database, write_transaction
from app.schemas.user_account import UserCreate, UserPublic
from app.security.passwords import make_password_record, verify_password


class UserNotFound(Exception):
    """No account with the requested id."""


class UserConflict(Exception):
    """The canonical login or email is already used."""


class UserReferenced(Exception):
    """Academic records prohibit physical deletion."""


class UserRepository:
    def __init__(self, database_path: Path):
        self.database_path = Path(database_path)

    def register_user(self, data):
        import sqlite3

        h, s = make_password_record(data.password.get_secret_value())
        with open_database(self.database_path) as db, write_transaction(db):
            try:
                uid = db.execute(
                    "INSERT INTO user(name,email,login,password,salt,status_id) VALUES(?,?,?,?,?,?)",
                    (data.name, str(data.email), data.login, h, s, data.status_id),
                ).lastrowid
            except sqlite3.IntegrityError:
                raise UserConflict from None
            return UserPublic(id=uid, **data.model_dump(exclude={"password"}))

    def delete_user(self, user_id):
        import sqlite3

        with open_database(self.database_path) as db, write_transaction(db):
            try:
                if not db.execute("DELETE FROM user WHERE id=?", (user_id,)).rowcount:
                    raise UserNotFound
            except sqlite3.IntegrityError:
                raise UserReferenced from None

    def block_user(self, user_id):
        with open_database(self.database_path) as db, write_transaction(db):
            if not db.execute(
                "UPDATE user SET status_id=2 WHERE id=?", (user_id,)
            ).rowcount:
                raise UserNotFound
            return UserPublic(
                **db.execute(
                    "SELECT id,name,email,login,status_id FROM user WHERE id=?",
                    (user_id,),
                ).fetchone()
            )

    def login(self, login, password):
        with open_database(self.database_path) as db:
            row = db.execute(
                "SELECT password,salt,status_id FROM user WHERE login=?", (login,)
            ).fetchone()
            return bool(row and verify_password(password, *row[:2]) and row[2] == 1)
