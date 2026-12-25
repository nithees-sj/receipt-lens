"""What the model must hand back: the bill copied as printed. No sums, no guesses."""

from typing import Annotated, Any, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from receipt_lens.models import Category

AmountText = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        max_length=24,
        pattern=r"^[-−]?[0-9][0-9, ]*(\.[0-9]{1,3})?-?$",  # noqa: RUF001
    ),
]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
PhotoProblem = Literal["blurry", "dark", "cut_off", "rotated", "handwritten"]


class ReadItem(BaseModel):
    model_config = ConfigDict(extra="ignore")
    description: Text = Field(description="The item's name exactly as printed.")
    quantity: Text | None = Field(
        default=None, description="The quantity as printed, such as '2' or '1.5 kg'. Null if none."
    )
    amount: AmountText = Field(
        description="The line's amount as printed, digits only, such as '1,250.00'. Negative for a returned item."
    )


class ReadAdjustment(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["tax", "charge", "discount", "round_off"] = Field(
        description="tax: GST, CGST, SGST, IGST, VAT or cess. charge: service charge, delivery, packing or fees. discount: any amount taken off. round_off: rounding."
    )
    label: Text = Field(description="The line's label as printed, such as 'CGST 2.5%'.")
    amount: AmountText = Field(
        description="As printed. A discount is written without a minus sign. A round-off keeps its printed sign."
    )


class ReadAnswer(BaseModel):
    model_config = ConfigDict(extra="ignore")
    is_bill: bool = Field(description="True if the photo shows a bill, receipt or invoice.")
    bill_count: int = Field(ge=0, le=20, description="How many separate bills are in the photo.")
    shop_name: Text | None = Field(
        description="The shop or business name as printed. Null if not printed."
    )
    date_text: Text | None = Field(
        description="The bill date exactly as printed, such as '03/04/26'. Do not reformat it. Null if no date."
    )
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = Field(
        description="ISO 4217 code of the currency printed, such as INR for Rs or ₹. Null if no currency is printed."
    )
    currency_sure: bool = Field(
        description="False if the printed symbol could mean more than one currency, such as a bare $."
    )
    items: list[ReadItem] = Field(max_length=200, description="Every item line, top to bottom.")
    adjustments: list[ReadAdjustment] = Field(
        max_length=50, description="Tax, charges, discounts and round-off lines."
    )
    total_text: AmountText | None = Field(
        description="The final total as printed. Negative for a refund. Null if it cannot be read."
    )
    category: Category = Field(description="The best category for this bill.")
    quality: list[PhotoProblem] = Field(
        default_factory=list, max_length=5, description="Problems with the photo, if any."
    )

    # A slip in naming a category or a photo problem must not cost a second model call or the
    # bill: the person can fix a category, and photo notes are only hints.
    @field_validator("category", mode="before")
    @classmethod
    def _known_category(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value
        wanted = value.strip().casefold()
        return next((c for c in Category if c.value.casefold() == wanted), Category.OTHER)

    @field_validator("quality", mode="before")
    @classmethod
    def _known_problems(cls, value: Any) -> Any:
        if not isinstance(value, list):
            return value
        known = get_args(PhotoProblem)
        return list(dict.fromkeys(v for v in value if v in known))[:5]


def _inline(schema: dict[str, Any]) -> dict[str, Any]:
    """Replace $ref with the definitions they point to, so the tool schema is one plain object."""
    definitions = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(definitions[node["$ref"].split("/")[-1]])
            return {k: resolve(v) for k, v in node.items() if k != "title"}
        if isinstance(node, list):
            return [resolve(v) for v in node]
        return node

    resolved: dict[str, Any] = resolve(schema)
    return resolved


def tool_schema() -> dict[str, Any]:
    return _inline(ReadAnswer.model_json_schema())
