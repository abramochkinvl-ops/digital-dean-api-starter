"""Student task: register these four functions on the SAME existing app."""

from typing import Annotated
import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Path, Response

from app.api.account_validation import SensitiveRoute
from app.db.connection import DB_PATH
from app.repositories.user_repository import (
    UserConflict,
    UserNotFound,
    UserReferenced,
    UserRepository,
)
from app.schemas.user_account import LoginRequest, UserCreate, UserPublic

router = APIRouter(tags=["accounts"], route_class=SensitiveRoute)


def get_user_repository() -> UserRepository:
    return UserRepository(DB_PATH)


Repository = Annotated[UserRepository, Depends(get_user_repository)]
UserId = Annotated[int, Path(gt=0, le=9_223_372_036_854_775_807)]


def call(fn, *args):
    try:
        return fn(*args)
    except UserNotFound:
        raise HTTPException(404, "user not found")
    except (UserConflict, UserReferenced):
        raise HTTPException(409, "conflict")
    except sqlite3.Error:
        raise HTTPException(500, "database error")


@router.post("/api/v1/users", status_code=201)
def register_user(data: UserCreate, repository: Repository) -> UserPublic:
    return call(repository.register_user, data)


@router.delete("/api/v1/users/{user_id}", status_code=204)
def delete_user(user_id: UserId, repository: Repository):
    call(repository.delete_user, user_id)
    return Response(status_code=204)


@router.patch("/api/v1/users/{user_id}/block")
def block_user(user_id: UserId, repository: Repository) -> UserPublic:
    return call(repository.block_user, user_id)


@router.post("/api/v1/auth/login")
def login(data: LoginRequest, repository: Repository) -> bool:
    return call(repository.login, data.login, data.password.get_secret_value())
