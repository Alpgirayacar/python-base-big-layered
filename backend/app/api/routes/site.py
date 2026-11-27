"""/api/v1: health, contact messages, site settings, redirects, analytics, Cloudflare numbers."""

from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from app.api.deps import CurrentCaller, Services
from app.api.presenters import Presenter
from app.api.schemas.common import PageOut
from app.api.schemas.site import (
    CloudflareHistoryOut,
    CloudflareSummaryOut,
    ContactIn,
    ContactOut,
    ContactUpdate,
    EventsIn,
    EventsOut,
    RedirectIn,
    RedirectOut,
    SettingValueIn,
)
from app.core.pagination import MAX_LIMIT, PageRequest
from app.service.cloudflare import HistoryRange
from app.service.site import ContactInput, EventReport

router = APIRouter()

Limit = Annotated[int, Query(ge=1, le=MAX_LIMIT)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/health", tags=["health"])
def health(services: Services, _: CurrentCaller) -> JSONResponse:
    ok = services.database_ok()
    return JSONResponse(
        {"status": "ok" if ok else "degraded", "database": ok}, status_code=200 if ok else 503
    )


# --- contact ----------------------------------------------------------------------------


@router.post("/contact-messages", status_code=201, tags=["contact"])
def submit_contact(body: ContactIn, services: Services, _: CurrentCaller) -> dict[str, int]:
    data = ContactInput(
        name=body.name,
        email=str(body.email),
        body=body.body,
        subject=body.subject,
        captcha_token=body.captcha_token,
    )
    return {"id": services.contact.submit(data, body.remote_ip).id}


@router.get("/contact-messages", response_model=PageOut[ContactOut], tags=["contact"])
def list_contact(
    services: Services,
    _: CurrentCaller,
    status: Annotated[str | None, Query(pattern="^(new|read|archived)$")] = None,
    limit: Limit = 20,
    offset: Offset = 0,
) -> PageOut[ContactOut]:
    page = services.contact.search(status, PageRequest(limit, offset))
    return PageOut[ContactOut](
        items=[ContactOut.model_validate(m) for m in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.get("/contact-messages/{message_id}", response_model=ContactOut, tags=["contact"])
def get_contact(message_id: int, services: Services, _: CurrentCaller) -> ContactOut:
    return ContactOut.model_validate(services.contact.get(message_id))


@router.patch("/contact-messages/{message_id}", response_model=ContactOut, tags=["contact"])
def update_contact(
    message_id: int, body: ContactUpdate, services: Services, _: CurrentCaller
) -> ContactOut:
    return ContactOut.model_validate(services.contact.set_status(message_id, body.status))


@router.delete("/contact-messages/{message_id}", status_code=204, tags=["contact"])
def delete_contact(message_id: int, services: Services, _: CurrentCaller) -> None:
    services.contact.delete(message_id)


# --- settings ---------------------------------------------------------------------------


@router.get("/site-settings", tags=["settings"])
def get_settings(services: Services, _: CurrentCaller) -> dict[str, Any]:
    return services.settings.all()


@router.put("/site-settings/{key}", tags=["settings"])
def put_setting(
    key: str, body: SettingValueIn, services: Services, _: CurrentCaller
) -> dict[str, Any]:
    row = services.settings.put(key, body.value)
    return {"key": row.key, "value": row.value}


@router.delete("/site-settings/{key}", status_code=204, tags=["settings"])
def delete_setting(key: str, services: Services, _: CurrentCaller) -> None:
    services.settings.delete(key)


# --- redirects --------------------------------------------------------------------------


@router.get("/redirects/resolve", response_model=RedirectOut, tags=["redirects"])
def resolve_redirect(
    path: Annotated[str, Query(min_length=1, max_length=500)], services: Services, _: CurrentCaller
) -> RedirectOut:
    return RedirectOut.model_validate(services.redirects.resolve(path))


@router.get("/redirects", response_model=PageOut[RedirectOut], tags=["redirects"])
def list_redirects(
    services: Services, _: CurrentCaller, limit: Limit = 50, offset: Offset = 0
) -> PageOut[RedirectOut]:
    page = services.redirects.list_page(PageRequest(limit, offset))
    return PageOut[RedirectOut](
        items=[RedirectOut.model_validate(r) for r in page.items],
        total=page.total,
        limit=page.limit,
        offset=page.offset,
    )


@router.post("/redirects", response_model=RedirectOut, status_code=201, tags=["redirects"])
def create_redirect(body: RedirectIn, services: Services, _: CurrentCaller) -> RedirectOut:
    row = services.redirects.create(body.source_path, body.target_path, body.status_code)
    return RedirectOut.model_validate(row)


@router.delete("/redirects/{redirect_id}", status_code=204, tags=["redirects"])
def delete_redirect(redirect_id: int, services: Services, _: CurrentCaller) -> None:
    services.redirects.delete(redirect_id)


# --- analytics --------------------------------------------------------------------------


@router.post("/analytics/events", response_model=EventsOut, tags=["analytics"])
def record_events(body: EventsIn, services: Services, _: CurrentCaller) -> EventsOut:
    reports = [EventReport(**event.model_dump()) for event in body.events]
    return EventsOut(rows=services.analytics.record(reports))


@router.get("/analytics/summary", tags=["analytics"])
def analytics_summary(
    services: Services, _: CurrentCaller, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> dict[str, Any]:
    return services.analytics.summary(days)


# --- visitor numbers from Cloudflare Web Analytics (spec 0002) ---------------------------------


@router.get("/analytics/cloudflare", response_model=CloudflareSummaryOut, tags=["analytics"])
def cloudflare_summary(
    services: Services, _: CurrentCaller, days: Annotated[int, Query(ge=1, le=90)] = 30
) -> CloudflareSummaryOut:
    """Visits, page views and top lists of the last `days` days (asked live, 10-minute cache),
    with the kept daily numbers of the same days."""
    cloudflare = services.cloudflare
    return Presenter.cloudflare_summary(cloudflare.report(days), cloudflare.recent(days), days)


@router.get(
    "/analytics/cloudflare/history", response_model=CloudflareHistoryOut, tags=["analytics"]
)
def cloudflare_history(
    services: Services,
    _: CurrentCaller,
    first: Annotated[str, Query(max_length=20)] = "",
    last: Annotated[str, Query(max_length=20)] = "",
) -> CloudflareHistoryOut:
    """The kept numbers of a date range; a bad range falls back to the last 12 months."""
    cloudflare = services.cloudflare
    wanted = HistoryRange.resolve(first, last, cloudflare.today())
    return Presenter.cloudflare_history(cloudflare.history(wanted), cloudflare.configured)
