from datetime import datetime

from pydantic import Field, field_validator

from backroom.api.common import Email, Schema
from backroom.models.core import ROLES


class DepartmentRef(Schema):
    id: int
    name: str


class UserOut(Schema):
    id: int
    email: str
    name: str
    title: str | None
    phone: str | None
    roles: list[str]
    is_active: bool
    department: DepartmentRef | None
    last_login_at: datetime | None
    created_at: datetime


class UserRef(Schema):
    id: int
    name: str
    email: str


def _check_roles(v: list[str]) -> list[str]:
    bad = [r for r in v if r not in ROLES]
    if bad:
        raise ValueError(f"Unknown role: {', '.join(bad)}")
    # keep order stable and unique
    return [r for r in ROLES if r in v]


class UserCreate(Schema):
    email: Email
    name: str = Field(min_length=1, max_length=120)
    title: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    roles: list[str] = Field(default_factory=lambda: ["employee"])
    department_id: int | None = None
    password: str | None = None

    _roles = field_validator("roles")(_check_roles)


class UserUpdate(Schema):
    email: Email | None = None
    name: str | None = Field(default=None, min_length=1, max_length=120)
    title: str | None = Field(default=None, max_length=120)
    phone: str | None = Field(default=None, max_length=40)
    roles: list[str] | None = None
    department_id: int | None = None
    is_active: bool | None = None
    password: str | None = None

    @field_validator("roles")
    @classmethod
    def _r(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _check_roles(v)
