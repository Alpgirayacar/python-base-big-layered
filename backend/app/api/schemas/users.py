from datetime import datetime
from typing import Literal

from pydantic import EmailStr, Field

from app.api.schemas.common import InputModel, OutputModel

Role = Literal["superadmin", "admin", "editor"]
Client = Literal["panel", "mobile"]


class GoogleSignIn(InputModel):
    id_token: str = Field(min_length=20, max_length=4096)
    client: Client = "panel"


class DevSignIn(InputModel):
    client: Client = "panel"


class RefreshIn(InputModel):
    refresh_token: str = Field(min_length=20, max_length=200)


class TokenPairOut(OutputModel):
    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str


class MeOut(OutputModel):
    id: int
    email: str
    role: str


class UserIn(InputModel):
    email: EmailStr
    name: str = Field(default="", max_length=200)
    role: Role = "editor"


class UserUpdate(InputModel):
    name: str | None = Field(default=None, max_length=200)
    role: Role | None = None
    is_active: bool | None = None


class UserOut(OutputModel):
    id: int
    email: str
    name: str
    role: str
    is_active: bool
    last_login_at: datetime | None
    created_at: datetime


class AuditEntryOut(OutputModel):
    at: datetime
    email: str
    role: str
    method: str
    path: str
    status: int
