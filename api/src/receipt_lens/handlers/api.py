"""The HTTP API: one Lambda behind API Gateway, routes under /api.

Every bill route keys its database reads by the caller's own user id, taken from the
checked token, so another person's bill can only ever be "not found".
"""

import contextlib
import json
import secrets
from datetime import datetime, timedelta
from http import HTTPStatus
from typing import Annotated, Any, Literal

from aws_lambda_powertools.event_handler import APIGatewayHttpResolver, Response
from aws_lambda_powertools.event_handler.openapi.exceptions import (
    RequestUnsupportedContentType,
    RequestValidationError,
)
from aws_lambda_powertools.event_handler.openapi.models import HTTPBearer, Server
from aws_lambda_powertools.event_handler.openapi.params import Header, Path, Query
from aws_lambda_powertools.metrics import MetricUnit
from aws_lambda_powertools.utilities.typing import LambdaContext

from receipt_lens import bill_rules, csv_export, spending, storage
from receipt_lens.auth import (
    Caller,
    NotSignedIn,
    address_group,
    address_hash,
    caller_from_claims,
    from_cloudfront,
    viewer_ip,
)
from receipt_lens.aws import clients
from receipt_lens.config import app_config, environment, origin_secret
from receipt_lens.dates import IST, now_utc, today_ist
from receipt_lens.limits import Counter, Kind, guest_counters, own_counter, read_counters, resets_at
from receipt_lens.models import (
    ApiErrorBody,
    Bill,
    BillCorrection,
    BillList,
    BillSummary,
    Category,
    CreateBillRequest,
    CreateBillResponse,
    GuestSession,
    Health,
    LiveTest,
    Me,
    Reads,
    Spending,
    Status,
    UploadForm,
)
from receipt_lens.observability import log_failure, logger, metrics, publish_metrics, tracer
from receipt_lens.repo import bills as repo
from receipt_lens.repo import counters
from receipt_lens.states import UNFINISHED, BillState, can_accept

app = APIGatewayHttpResolver(enable_validation=True, strip_prefixes=["/api"])

MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"
BILL_ID = r"^[0-9A-HJKMNP-TV-Z]{26}$"
BillId = Annotated[str, Path(pattern=BILL_ID)]
IfMatch = Annotated[
    str,
    Header(
        alias="if-match",
        pattern=r"^[0-9]{1,9}$",
        description="The bill's version, from the last read. A save from an older version is refused.",
    ),
]
TOMBSTONE_SECONDS = 2 * 3600  # longer than an access token lives
PUBLIC_ROUTES = {("GET", "/api/health"), ("GET", "/api/status"), ("POST", "/api/guest")}


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message
        self.details = details or {}


def _error(
    status: int, code: str, message: str, details: dict[str, Any] | None = None
) -> Response[str]:
    body = ApiErrorBody(code=code, message=message, details=details or {})
    return Response(
        status_code=status,
        content_type="application/json",
        body=body.model_dump_json(by_alias=True),
    )


_DESCRIBED = {
    400: "The request is not valid.",
    401: "Not signed in, or the sign-in has expired.",
    404: "Not found, or not yours.",
    409: "The bill is in a state that does not allow this.",
    429: "A limit was reached.",
}


def _errors(*statuses: int) -> dict[int, Any]:
    return {
        s: {"description": _DESCRIBED[s], "content": {"application/json": {"model": ApiErrorBody}}}
        for s in statuses
    }


def _responses(success: int, *errors: int) -> dict[int, Any]:
    """The route's success response (its schema comes from the return type) and its errors."""
    ok: dict[str, Any] = {"description": "Done."}
    if success == HTTPStatus.NO_CONTENT:
        ok["content"] = {}
    return {success: ok, **_errors(400, *errors)}


NOT_FOUND = ApiError(404, "not_found", "This bill is not here.")


def _api_error(error: ApiError) -> Response[str]:
    return _error(error.status, error.code, error.message, error.details)


def _not_signed_in(_: NotSignedIn) -> Response[str]:
    return _error(401, "signed_out", "Sign in to see this.")


def _invalid(error: RequestValidationError) -> Response[str]:
    # The values sent are not echoed or logged: they may be bill contents.
    fields = [
        {"field": ".".join(str(p) for p in e.get("loc", ())), "problem": str(e.get("msg", ""))}
        for e in error.errors()[:20]
    ]
    return _error(
        400, "invalid_request", "Some of the details sent are not valid.", {"fields": fields}
    )


def _not_json(_: RequestUnsupportedContentType) -> Response[str]:
    return _error(415, "unsupported_media_type", "Send the details as JSON.")


def _not_text(_: UnicodeDecodeError) -> Response[str]:
    return _error(400, "invalid_request", "The request body must be JSON text.")


def _unexpected(error: Exception) -> Response[str]:
    log_failure("unexpected error", error, route=app.current_event.path)
    return _error(500, "server_error", "Something went wrong on our side. Try again in a minute.")


# Registered by call rather than as decorators: Powertools' decorator is not typed.
app.exception_handler(Exception)(_unexpected)
app.exception_handler(UnicodeDecodeError)(_not_text)
app.exception_handler(RequestUnsupportedContentType)(_not_json)
app.exception_handler(ApiError)(_api_error)
app.exception_handler(NotSignedIn)(_not_signed_in)
app.exception_handler(RequestValidationError)(_invalid)


@app.not_found
def _no_route(_: Exception) -> Response[str]:
    return _error(404, "no_such_route", "There is nothing at this address.")


def caller() -> Caller:
    return caller_from_claims(app.current_event.request_context.authorizer.jwt_claim)


def _record(user: Caller, bill_id: str) -> repo.BillRecord:
    record = repo.get_bill(user.user_id, bill_id)
    if record is None or (
        record.expires_at is not None and record.expires_at < now_utc().timestamp()
    ):
        raise NOT_FOUND
    return record


def _version(if_match: str) -> int:
    return int(if_match)  # the pattern above has already checked it is digits


def _public(record: repo.BillRecord) -> Bill:
    link = None
    if record.photo_key and record.state is not BillState.UPLOADING:
        link = storage.photo_link(record.photo_key)
    return bill_rules.public(record, link, app_config().manual_retries)


def _conflict(current: repo.BillRecord | None) -> ApiError:
    if current is None:
        return NOT_FOUND
    return ApiError(
        409,
        "version_conflict",
        "This bill was changed in another tab. Check the newer version before saving again.",
        {"current": _public(current).model_dump(mode="json", by_alias=True)},
    )


def _guest_expiry(user: Caller, now: datetime) -> int | None:
    if not user.is_guest:
        return None
    profile = repo.get_item(user.user_id, repo.PROFILE) or {}
    expires = profile.get("guestExpiresAt")
    return (
        int(expires)
        if expires
        else int((now + timedelta(hours=app_config().guest_hours)).timestamp())
    )


def _limit_message(counter: Counter) -> str:
    config = app_config()
    match counter.scope:
        case "guest":
            return (
                f"You have used the {counter.limit} free reads in this guest session. "
                f"Create an account to read {config.member_reads_per_day} bills a day."
            )
        case "member":
            return f"You have read {counter.limit} bills today. You can read more after midnight."
        case "loadtest":
            return f"The load-test account has used its {counter.limit} reads for today."
        case _:
            return "Receipt Lens has read as many bills as it can today, for everyone. Try again after midnight."


def _added_on(added_at: str) -> str:
    try:
        day = datetime.fromisoformat(added_at).astimezone(IST)
    except ValueError:
        return "You already added this bill."
    return f"You already added this bill on {day.day} {day:%B}."


# ---------------------------------------------------------------- public routes


@app.get("/health", summary="Deploy check", tags=["public"])
def health() -> Health:
    return Health(ok=True)


@app.get("/status", summary="Behind the scenes: live counts", tags=["public"])
def status() -> Response[Status]:
    today = today_ist().isoformat()
    in_flight = repo.in_flight()
    day = counters.stats(today)
    read_count = int(day.get("readCount", 0))
    queue_depth, dead = _queue_depths()
    found = counters.live_test()
    body = Status(
        waiting=sum(
            1 for b in in_flight if b.get("state") in (BillState.WAITING, BillState.UPLOADING)
        ),
        reading=sum(1 for b in in_flight if b.get("state") == BillState.READING),
        done_today=sum(
            int(day.get(s, 0)) for s in (BillState.DONE, BillState.NEEDS_CHECK, BillState.NOT_BILL)
        ),
        failed_today=int(day.get(BillState.FAILED, 0)),
        average_read_ms=round(int(day.get("readMsTotal", 0)) / read_count) if read_count else None,
        queue_depth=queue_depth,
        dead_letters=dead,
        last_live_test=LiveTest.model_validate(found) if found else None,
        measured_at=now_utc().isoformat(),
    )
    return Response(
        status_code=200,
        content_type="application/json",
        body=body,
        headers={"Cache-Control": "public, max-age=10"},
    )


def _queue_depths() -> tuple[int | None, int | None]:
    env = environment()

    def depth(url: str) -> int | None:
        if not url:
            return None
        try:
            found = clients().sqs.get_queue_attributes(
                QueueUrl=url, AttributeNames=["ApproximateNumberOfMessages"]
            )
        except Exception:  # noqa: BLE001 - the status page shows "not measured" rather than failing
            logger.warning("queue depth unavailable")
            return None
        return int(found.get("Attributes", {}).get("ApproximateNumberOfMessages", 0))

    return depth(env.queue_url), depth(env.dlq_url)


@app.post(
    "/guest",
    summary="Start a 24-hour guest session with eight sample bills",
    tags=["public"],
    responses=_responses(200, 429),
)
def start_guest() -> GuestSession:
    config = app_config()
    env = environment()
    now = now_utc()
    event = app.current_event
    ip = viewer_ip(event.headers, event.request_context.http.source_ip)
    if not any(k.lower() == "cloudfront-viewer-address" for k in event.headers or {}):
        # Without CloudFront's header every guest behind one edge location shares an address.
        # Logged without the address, so the live run can check the header arrives.
        logger.warning("viewer address header missing; limiting guests by connection address")
    try:
        counters.take(
            guest_counters(address_hash(address_group(ip), origin_secret()), now, config.limits())
        )
    except repo.LimitReached as error:
        metrics.add_metric(name="GuestsRefused", unit=MetricUnit.Count, value=1)
        raise ApiError(
            429,
            "guests_full",
            "Too many guest sessions started recently. Try again later, or create an account.",
            {"scope": error.counter.scope},
        ) from error
    cognito = clients().cognito
    username = f"guest-{secrets.token_hex(12)}@guest.invalid"
    password = secrets.token_urlsafe(24) + "aA1!"
    created = cognito.admin_create_user(
        UserPoolId=env.user_pool_id,
        Username=username,
        MessageAction="SUPPRESS",
        UserAttributes=[
            {"Name": "email", "Value": username},
            {"Name": "email_verified", "Value": "true"},
        ],
    )
    user_id = next(a["Value"] for a in created["User"].get("Attributes", []) if a["Name"] == "sub")
    try:
        cognito.admin_set_user_password(
            UserPoolId=env.user_pool_id, Username=user_id, Password=password, Permanent=True
        )
        cognito.admin_add_user_to_group(
            UserPoolId=env.user_pool_id, Username=user_id, GroupName="guest"
        )
        expires_at = int((now + timedelta(hours=config.guest_hours)).timestamp())
        repo.put_profile(user_id, True, now.isoformat(), expires_at)
        repo.put_records(bill_rules.guest_sample_records(user_id, now, today_ist(now), expires_at))
        tokens = cognito.admin_initiate_auth(
            UserPoolId=env.user_pool_id,
            ClientId=env.guest_client_id,
            AuthFlow="ADMIN_USER_PASSWORD_AUTH",
            AuthParameters={"USERNAME": username, "PASSWORD": password},
        )["AuthenticationResult"]
    except Exception as error:
        # Leave nothing half made: no user without data, no data without a user.
        log_failure("guest setup failed", error)
        repo.delete_everything(user_id)
        cognito.admin_delete_user(UserPoolId=env.user_pool_id, Username=user_id)
        raise
    metrics.add_metric(name="GuestsStarted", unit=MetricUnit.Count, value=1)
    logger.info("guest started", extra={"user_id": user_id})
    return GuestSession(
        access_token=tokens["AccessToken"],
        refresh_token=tokens["RefreshToken"],
        expires_in=int(tokens["ExpiresIn"]),
        client_id=env.guest_client_id,
    )


# ---------------------------------------------------------------- signed-in routes

SIGNED_IN: list[dict[str, list[str]]] = [{"cognito": []}]


@app.get(
    "/me",
    summary="Who is signed in, and reads left",
    tags=["account"],
    security=SIGNED_IN,
    responses=_responses(200, 401),
)
def me() -> Me:
    user = caller()
    now = now_utc()
    config = app_config()
    counter = own_counter(user.kind, user.user_id, today_ist(now), now, config.limits())
    email = None
    expires = None
    if user.is_guest:
        expires = datetime.fromtimestamp(_guest_expiry(user, now) or 0, IST).isoformat()
    else:
        found = clients().cognito.admin_get_user(
            UserPoolId=environment().user_pool_id, Username=user.user_id
        )
        email = next(
            (a["Value"] for a in found.get("UserAttributes", []) if a["Name"] == "email"), None
        )
    scope: Literal["guest", "member", "loadtest"] = (
        "guest" if user.is_guest else ("loadtest" if user.kind is Kind.LOADTEST else "member")
    )
    return Me(
        user_id=user.user_id,
        is_guest=user.is_guest,
        email=email,
        reads=Reads(
            used=counters.count(counter.key),
            limit=counter.limit,
            scope=scope,
            resets_at=resets_at(scope, now),
        ),
        guest_expires_at=expires,
    )


@app.get(
    "/bills",
    summary="List bills, newest first, or poll some by id",
    tags=["bills"],
    security=SIGNED_IN,
    responses=_responses(200, 401),
)
def list_bills(
    *,
    month: Annotated[str | None, Query(pattern=MONTH)] = None,
    category: Annotated[Category | None, Query()] = None,
    state: Annotated[BillState | None, Query()] = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    cursor: Annotated[str | None, Query(max_length=1000)] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    ids: Annotated[
        str | None, Query(max_length=26 * 25 + 24, description="Up to 25 bill ids, comma separated")
    ] = None,
) -> BillList:
    user = caller()
    now = now_utc().timestamp()
    if ids is not None:
        wanted = [i for i in ids.split(",") if i][:25]
        records = repo.get_bills(user.user_id, wanted)
        return BillList(
            bills=[bill_rules.summary(r) for r in records if not _expired(r, now)], next_cursor=None
        )
    filters = repo.ListFilter(
        month=month,
        category=category.value if category else None,
        state=state.value if state else None,
        query=(q or "").strip() or None,
    )
    try:
        records, next_cursor = repo.list_bills(user.user_id, filters, cursor, limit)
    except repo.BadCursor as error:
        raise ApiError(400, "bad_cursor", "This list has changed. Reload the page.") from error
    return BillList(
        bills=[bill_rules.summary(r) for r in records if not _expired(r, now)],
        next_cursor=next_cursor,
    )


def _expired(record: repo.BillRecord, now: float) -> bool:
    return record.expires_at is not None and record.expires_at < now


@app.post(
    "/bills",
    summary="Start adding a bill: counts one read and returns an upload form",
    tags=["bills"],
    security=SIGNED_IN,
    status_code=201,
    responses=_responses(201, 401, 409, 429),
)
def create_bill(body: CreateBillRequest) -> CreateBillResponse:
    user = caller()
    now = now_utc()
    today = today_ist(now)
    config = app_config()
    record = bill_rules.new_upload(user.user_id, body, now, today, _guest_expiry(user, now))
    record.photo_key = storage.photo_key(user.user_id, record.bill_id)
    to_count = read_counters(user.kind, user.user_id, today, now, config.limits())
    record.counted = [c.key for c in to_count]
    record.counted_day = today.isoformat()
    try:
        repo.create_bill(record, to_count)
    except repo.DuplicatePhoto as error:
        raise ApiError(
            409,
            "duplicate_photo",
            _added_on(error.added_at),
            {"billId": error.bill_id, "addedOn": error.added_at},
        ) from error
    except repo.LimitReached as error:
        counter = error.counter
        raise ApiError(
            429,
            "limit_reached",
            _limit_message(counter),
            {
                "scope": counter.scope,
                "limit": counter.limit,
                "resetsAt": resets_at(counter.scope, now),
            },
        ) from error
    except repo.AccountDeleted as error:
        raise ApiError(401, "account_deleted", "This account has been deleted.") from error
    logger.info("bill created", extra={"bill_id": record.bill_id, "source": record.source})
    return CreateBillResponse(
        bill=bill_rules.summary(record),
        upload=storage.upload_form(user.user_id, record.bill_id, now, guest=user.is_guest),
    )


@app.post(
    "/bills/<bill_id>/upload-form",
    summary="A fresh upload form for an upload that stopped. Does not count another read.",
    tags=["bills"],
    security=SIGNED_IN,
    responses=_responses(200, 401, 404, 409),
)
def new_upload_form(bill_id: BillId) -> UploadForm:
    user = caller()
    record = _record(user, bill_id)
    if record.state is not BillState.UPLOADING:
        raise ApiError(409, "already_uploaded", "This photo has already arrived.")
    return storage.upload_form(user.user_id, bill_id, now_utc(), guest=user.is_guest)


@app.post(
    "/bills/<bill_id>/uploaded",
    summary="Say the photo has arrived. Safe to send twice.",
    tags=["bills"],
    security=SIGNED_IN,
    responses=_responses(200, 401, 404),
)
def uploaded(bill_id: BillId) -> BillSummary:
    user = caller()
    record = _record(user, bill_id)
    if record.state is BillState.UPLOADING:
        repo.mark_uploaded(user.user_id, bill_id, now_utc().isoformat())
        record = _record(user, bill_id)
    return bill_rules.summary(record)


@app.get(
    "/bills/<bill_id>",
    summary="One bill, with a link to its photo",
    tags=["bills"],
    security=SIGNED_IN,
    responses=_responses(200, 401, 404),
)
def get_bill(bill_id: BillId) -> Bill:
    return _public(_record(caller(), bill_id))


@app.patch(
    "/bills/<bill_id>",
    summary="Correct a bill. The checks run again on the corrected lines.",
    tags=["bills"],
    security=SIGNED_IN,
    responses=_responses(200, 401, 404, 409),
)
def correct_bill(bill_id: BillId, body: BillCorrection, if_match: IfMatch) -> Bill:
    user = caller()
    version = _version(if_match)
    record = _record(user, bill_id)
    if record.state in UNFINISHED:
        raise ApiError(
            409, "still_reading", "This bill is still being read. Wait a moment, then try again."
        )
    if record.state is BillState.NOT_BILL:
        raise ApiError(
            409,
            "not_a_bill",
            "This photo is not a bill, so there is nothing to correct. You can delete it.",
        )
    if record.version != version:
        raise _conflict(record)
    now = now_utc()
    corrected = bill_rules.apply_correction(record, body, today_ist(now), now)
    try:
        repo.save_bill(corrected, version)
    except repo.VersionConflict as error:
        raise _conflict(error.current) from error
    if body.category and body.category != record.category and corrected.shop_norm:
        repo.remember_shop_category(
            user.user_id, corrected.shop_norm, body.category.value, record.expires_at
        )
    return _public(corrected)


@app.post(
    "/bills/<bill_id>/accept",
    summary="Accept a bill as it is: a total that does not add up, or a likely repeat",
    tags=["bills"],
    security=SIGNED_IN,
    responses=_responses(200, 401, 404, 409),
)
def accept_bill(bill_id: BillId, if_match: IfMatch) -> Bill:
    user = caller()
    version = _version(if_match)
    record = _record(user, bill_id)
    if record.version != version:
        raise _conflict(record)
    if not can_accept(record.state, list(record.reasons)):
        raise ApiError(409, "cannot_accept", "There is nothing to accept on this bill.")
    accepted = bill_rules.apply_accept(record, now_utc())
    try:
        repo.save_bill(accepted, version)
    except repo.VersionConflict as error:
        raise _conflict(error.current) from error
    return _public(accepted)


@app.post(
    "/bills/<bill_id>/retry",
    summary="Read a failed bill again. Does not count another read.",
    tags=["bills"],
    security=SIGNED_IN,
    responses=_responses(200, 401, 404, 409),
)
def retry_bill(bill_id: BillId) -> Bill:
    user = caller()
    record = _record(user, bill_id)
    config = app_config()
    if (
        record.state is not BillState.FAILED
        or bill_rules.retries_left(record, config.manual_retries) <= 0
    ):
        raise ApiError(
            409, "cannot_retry", "This bill cannot be read again. Type the details in yourself."
        )
    if not record.photo_key or not repo.start_retry(record, now_utc().isoformat()):
        raise _conflict(repo.get_bill(user.user_id, bill_id))
    message = {
        "Records": [
            {"eventSource": "receipt-lens:retry", "s3": {"object": {"key": record.photo_key}}}
        ]
    }
    clients().sqs.send_message(QueueUrl=environment().queue_url, MessageBody=json.dumps(message))
    logger.info("bill retried", extra={"bill_id": bill_id})
    return _public(_record(user, bill_id))


@app.delete(
    "/bills/<bill_id>",
    summary="Delete a bill and its photo. Gives the read back if the photo never arrived.",
    tags=["bills"],
    security=SIGNED_IN,
    status_code=204,
    responses=_responses(204, 401, 404),
)
def delete_bill(bill_id: BillId) -> Response[None]:
    user = caller()
    record = _record(user, bill_id)
    refund = []
    if record.state is BillState.UPLOADING:
        refund = [Counter(key, 0, "", 0) for key in record.counted]
    refunded = repo.delete_bill(record, refund)
    if record.photo_key:
        storage.delete_photo(record.photo_key)
    logger.info("bill deleted", extra={"bill_id": bill_id, "refunded": refunded})
    return Response(status_code=204)


@app.get(
    "/spending",
    summary="A month's spending, per currency",
    tags=["spending"],
    security=SIGNED_IN,
    responses=_responses(200, 401),
)
def get_spending(month: Annotated[str | None, Query(pattern=MONTH)] = None) -> Spending:
    user = caller()
    chosen = month or repo.newest_month(user.user_id) or today_ist().isoformat()[:7]
    this_month = repo.bills_in_month(user.user_id, chosen)
    last_month = repo.bills_in_month(user.user_id, spending.previous_month(chosen))
    return spending.summarise(chosen, this_month, last_month)


@app.get(
    "/spending/export",
    summary="A month's done bills as CSV",
    tags=["spending"],
    security=SIGNED_IN,
    responses={
        200: {"description": "CSV file", "content": {"text/csv": {"schema": {"type": "string"}}}},
        **_errors(400, 401),
    },
)
def export_spending(month: Annotated[str, Query(pattern=MONTH)]) -> Response[str]:
    user = caller()
    done = [b for b in repo.bills_in_month(user.user_id, month) if b.state is BillState.DONE]
    return Response(
        status_code=200,
        content_type="text/csv; charset=utf-8",
        body=csv_export.export(done),
        headers={"Content-Disposition": f'attachment; filename="receipt-lens-{month}.csv"'},
    )


@app.delete(
    "/account",
    summary="Delete the account: photos, bills, counters and sign-in. Safe to send again.",
    tags=["account"],
    security=SIGNED_IN,
    status_code=204,
    responses=_responses(204, 401),
)
def delete_account() -> Response[None]:
    user = caller()
    delete_user_data(user.user_id, now_utc())
    logger.info("account deleted", extra={"user_id": user.user_id})
    return Response(status_code=204)


def delete_user_data(user_id: str, now: datetime) -> None:
    """The tombstone goes first, so no new bill can be created while the rest is deleted."""
    counters.put_tombstone(user_id, int(now.timestamp()) + TOMBSTONE_SECONDS)
    storage.delete_user_photos(user_id)
    repo.delete_everything(user_id)
    today = today_ist(now)
    days = [(today - timedelta(days=n)).isoformat() for n in range(3)]
    counters.delete([f"READS#GUEST#{user_id}", *(f"READS#USER#{user_id}#{d}" for d in days)])
    cognito = clients().cognito
    with contextlib.suppress(cognito.exceptions.UserNotFoundException):
        cognito.admin_delete_user(UserPoolId=environment().user_pool_id, Username=user_id)


# ---------------------------------------------------------------- entry point


def _with_cache_header(response: dict[str, Any]) -> dict[str, Any]:
    headers = response.setdefault("headers", {})
    if not any(k.lower() == "cache-control" for k in headers):
        headers["Cache-Control"] = "no-store"
    return response


@logger.inject_lambda_context(clear_state=True)
@tracer.capture_lambda_handler(capture_response=False)
@publish_metrics
def handler(event: dict[str, Any], context: LambdaContext) -> dict[str, Any]:
    if not from_cloudfront(event.get("headers"), origin_secret()):
        logger.warning("request without the CloudFront header refused")
        body = ApiErrorBody(
            code="forbidden", message="Use the Receipt Lens website."
        ).model_dump_json(by_alias=True)
        return {
            "statusCode": HTTPStatus.FORBIDDEN,
            "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
            "body": body,
        }
    # The sign-in is checked before anything else looks at the request, as API Gateway's
    # authorizer does; this is the second layer behind it.
    http = event.get("requestContext", {}).get("http", {})
    if (http.get("method"), event.get("rawPath")) not in PUBLIC_ROUTES:
        claims = (event["requestContext"].get("authorizer") or {}).get("jwt", {}).get("claims")
        try:
            caller_from_claims(claims)
        except NotSignedIn:
            return _with_cache_header(_signed_out_response())
    return _with_cache_header(app.resolve(event, context))


def _signed_out_response() -> dict[str, Any]:
    body = ApiErrorBody(code="signed_out", message="Sign in to see this.").model_dump_json(
        by_alias=True
    )
    return {
        "statusCode": HTTPStatus.UNAUTHORIZED,
        "headers": {"Content-Type": "application/json"},
        "body": body,
    }


def openapi_json() -> str:
    """The API's OpenAPI document, written from the routes and models above."""
    document = json.loads(
        app.get_openapi_json_schema(
            title="Receipt Lens API",
            version="1.0.0",
            description=(
                "Bills are read by an AI model; amounts are integers in the currency's smallest unit."
            ),
            servers=[Server(url="/api")],
            security_schemes={"cognito": HTTPBearer(bearerFormat="JWT")},
        )
    )
    # Invalid requests get this API's own 400 error body, not the framework's 422.
    bad_request = _errors(400)[400]
    bad_request["content"]["application/json"] = {
        "schema": {"$ref": "#/components/schemas/ApiErrorBody"}
    }
    for operation in (op for path in document["paths"].values() for op in path.values()):
        responses = operation["responses"]
        if responses.pop("422", None) is not None:
            responses.setdefault("400", bad_request)
    # When API Gateway's JWT authorizer refuses a token it answers itself, with its own body.
    gateway_refusal = {
        "type": "object",
        "required": ["message"],
        "properties": {"message": {"type": "string"}},
    }
    for operation in (op for path in document["paths"].values() for op in path.values()):
        refused = operation["responses"].get("401")
        if refused:
            refused["content"]["application/json"]["schema"] = {
                "anyOf": [{"$ref": "#/components/schemas/ApiErrorBody"}, gateway_refusal]
            }
    for unused in ("HTTPValidationError", "ValidationError", "ResponseValidationError"):
        document["components"]["schemas"].pop(unused, None)
    return json.dumps(document)
