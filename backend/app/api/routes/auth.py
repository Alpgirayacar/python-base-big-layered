"""/api/v1/auth: Google sign-in, token refresh, sign-out, the current user; /users; /audit-log."""

from fastapi import APIRouter

from app.api.deps import CurrentCaller, Services
from app.api.schemas.users import (
    AuditEntryOut,
    DevSignIn,
    GoogleSignIn,
    MeOut,
    RefreshIn,
    TokenPairOut,
    UserIn,
    UserOut,
    UserUpdate,
)
from app.service.users import UserChange, UserInput

router = APIRouter(tags=["auth"])


@router.post("/auth/google", response_model=TokenPairOut)
def sign_in_with_google(body: GoogleSignIn, services: Services, _: CurrentCaller) -> TokenPairOut:
    """Exchange a Google ID token (from the panel's or an app's Google sign-in) for our tokens."""
    return TokenPairOut.model_validate(
        services.auth.sign_in_with_google(body.id_token, body.client)
    )


@router.post("/auth/dev-login", response_model=TokenPairOut)
def sign_in_as_developer(body: DevSignIn, services: Services, _: CurrentCaller) -> TokenPairOut:
    """Local only (AUTH_DEV_LOGIN=true); 403 everywhere else."""
    return TokenPairOut.model_validate(services.auth.sign_in_as_developer(body.client))


@router.post("/auth/refresh", response_model=TokenPairOut)
def refresh(body: RefreshIn, services: Services, _: CurrentCaller) -> TokenPairOut:
    return TokenPairOut.model_validate(services.auth.refresh(body.refresh_token))


@router.post("/auth/logout", status_code=204)
def sign_out(body: RefreshIn, services: Services, _: CurrentCaller) -> None:
    services.auth.sign_out(body.refresh_token)


@router.get("/auth/me", response_model=MeOut)
def me(caller: CurrentCaller) -> MeOut:
    return MeOut(id=caller.user_id or 0, email=caller.email or "", role=caller.kind)


@router.get("/users", response_model=list[UserOut], tags=["users"])
def list_users(services: Services, _: CurrentCaller) -> list[UserOut]:
    return [UserOut.model_validate(u) for u in services.users.list_all()]


@router.post("/users", response_model=UserOut, status_code=201, tags=["users"])
def create_user(body: UserIn, services: Services, _: CurrentCaller) -> UserOut:
    return UserOut.model_validate(services.users.create(UserInput(**body.model_dump())))


@router.patch("/users/{user_id}", response_model=UserOut, tags=["users"])
def update_user(
    user_id: int, body: UserUpdate, services: Services, caller: CurrentCaller
) -> UserOut:
    change = UserChange(**body.model_dump(exclude_unset=True))
    return UserOut.model_validate(services.users.update(caller, user_id, change))


@router.delete("/users/{user_id}", status_code=204, tags=["users"])
def delete_user(user_id: int, services: Services, caller: CurrentCaller) -> None:
    services.users.delete(caller, user_id)


@router.get("/audit-log", response_model=list[AuditEntryOut], tags=["users"])
def audit_log(services: Services, _: CurrentCaller) -> list[AuditEntryOut]:
    return [AuditEntryOut.model_validate(row) for row in services.audit.recent()]
