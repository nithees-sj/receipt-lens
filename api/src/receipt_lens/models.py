"""The API's request and response shapes. The OpenAPI file and the web app's
TypeScript types are generated from these, so they are the single source."""

from datetime import date
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from pydantic.alias_generators import to_camel

from receipt_lens.money import MAX_MINOR
from receipt_lens.states import BillState

MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_AMOUNT = MAX_MINOR


class Category(StrEnum):
    GROCERIES = "Groceries"
    FOOD = "Food"
    TRAVEL = "Travel"
    HEALTH = "Health"
    HOME = "Home"
    SHOPPING = "Shopping"
    BILLS = "Bills and utilities"
    OTHER = "Other"


Reason = Literal[
    "total_mismatch",
    "date_missing",
    "date_future",
    "date_ambiguous",
    "total_unreadable",
    "amount_unreadable",
    "two_bills",
    "possible_repeat",
    "currency_unclear",
]
Quality = Literal["blurry", "dark", "cut_off", "rotated", "handwritten"]
AdjustmentKind = Literal["tax", "charge", "discount", "round_off"]
TaxMode = Literal["added", "included", "none"]
Source = Literal["upload", "sample_photo", "sample"]
CategorySource = Literal["ai", "shop_rule", "person"]
Amount = Annotated[int, Field(ge=-MAX_AMOUNT, le=MAX_AMOUNT)]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class ApiModel(BaseModel):
    # In response schemas every field is required: the API always sends it, even when it is null.
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        serialize_by_alias=True,
        json_schema_serialization_defaults_required=True,
    )


class Item(ApiModel):
    description: ShortText
    quantity: ShortText | None = None
    amount_minor: Amount


class Adjustment(ApiModel):
    kind: AdjustmentKind
    label: ShortText
    amount_minor: Amount


class TotalCheck(ApiModel):
    matched: bool
    tax_mode: TaxMode | None
    items_minor: int
    expected_minor: int | None
    difference_minor: int | None
    accepted_by_person: bool = False


class ReadingInfo(ApiModel):
    model_id: str
    prompt_version: str
    input_tokens: int
    output_tokens: int
    latency_ms: int
    attempts: int
    read_at: str


class RepeatOf(ApiModel):
    bill_id: str
    shop_name: str | None
    bill_date: date | None


class Failure(ApiModel):
    code: str
    message: str


class BillSummary(ApiModel):
    bill_id: str
    state: BillState
    version: int
    shop_name: str | None = None
    bill_date: date | None = None
    effective_date: date
    currency: str = "INR"
    total_minor: int | None = None
    category: Category | None = None
    source: Source
    reasons: list[Reason] = []
    created_at: str
    updated_at: str


class Bill(BillSummary):
    bill_date_raw: str | None = None
    items: list[Item] = []
    adjustments: list[Adjustment] = []
    check: TotalCheck | None = None
    category_source: CategorySource | None = None
    repeat_of: RepeatOf | None = None
    quality: list[Quality] = []
    reading: ReadingInfo | None = None
    failure: Failure | None = None
    retries_left: int = 0
    photo_url: str | None = None


class BillList(ApiModel):
    bills: list[BillSummary]
    next_cursor: str | None


class Reads(ApiModel):
    used: int
    limit: int
    scope: Literal["guest", "member", "loadtest"]
    resets_at: str | None


class Me(ApiModel):
    user_id: str
    is_guest: bool
    email: str | None
    reads: Reads
    guest_expires_at: str | None


class UploadForm(ApiModel):
    url: str
    fields: dict[str, str]
    expires_at: str


class CreateBillRequest(ApiModel):
    model_config = ConfigDict(extra="forbid")
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    bytes: Annotated[int, Field(ge=1, le=MAX_PHOTO_BYTES)]
    width: Annotated[int, Field(ge=1, le=20000)]
    height: Annotated[int, Field(ge=1, le=20000)]
    source: Literal["upload", "sample_photo"] = "upload"


class CreateBillResponse(ApiModel):
    bill: BillSummary
    upload: UploadForm


class BillCorrection(ApiModel):
    model_config = ConfigDict(extra="forbid")
    shop_name: ShortText | None
    bill_date: date | None
    category: Category | None
    currency: CurrencyCode = "INR"
    items: Annotated[list[Item], Field(max_length=200)]
    adjustments: Annotated[list[Adjustment], Field(max_length=50)]
    total_minor: Amount | None


class CategoryTotal(ApiModel):
    category: Category
    total_minor: int
    bill_count: int


class DayTotal(ApiModel):
    date: date
    total_minor: int


class ShopTotal(ApiModel):
    shop_name: str
    total_minor: int
    bill_count: int


class CurrencySpending(ApiModel):
    currency: str
    total_minor: int
    previous_total_minor: int | None
    bill_count: int
    by_category: list[CategoryTotal]
    by_day: list[DayTotal]
    top_shops: list[ShopTotal]


class Spending(ApiModel):
    month: str
    currencies: list[CurrencySpending]
    not_counted_count: int


class Accuracy(ApiModel):
    total_percent: float
    date_percent: float
    shop_percent: float


class LiveTest(ApiModel):
    ran_at: str
    passed: bool
    summary: str
    bills_sent: int
    bills_finished: int
    duration_seconds: float
    accuracy: Accuracy | None = None
    cost_for_100_bills_usd: float | None = None


class Status(ApiModel):
    waiting: int
    reading: int
    done_today: int
    failed_today: int
    average_read_ms: int | None
    queue_depth: int | None = None
    dead_letters: int | None = None
    last_live_test: LiveTest | None
    measured_at: str


class GuestSession(ApiModel):
    access_token: str
    refresh_token: str
    expires_in: int
    client_id: str


class Health(ApiModel):
    ok: bool


class ApiErrorBody(ApiModel):
    code: str
    message: str
    details: dict[str, object] = {}
