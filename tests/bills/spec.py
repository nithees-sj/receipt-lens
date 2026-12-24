"""What is printed on each code-drawn sample bill.

Every shop here is invented. Amounts are whole minor units (paise for INR,
cents for USD) so that the ground truth never touches floating point.
A spec states what the paper says, including mistakes: the Lakeview bill
prints a total that is twelve rupees too high on purpose.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

AdjustmentKind = Literal["tax", "charge", "discount", "round_off"]
TaxMode = Literal["added", "included", "none"]
Category = Literal[
    "Groceries",
    "Food",
    "Travel",
    "Health",
    "Home",
    "Shopping",
    "Bills and utilities",
    "Other",
]


@dataclass(frozen=True)
class Item:
    description: str
    quantity: str
    rate_minor: int
    amount_minor: int


@dataclass(frozen=True)
class Adjustment:
    kind: AdjustmentKind
    label: str
    # Discounts are stored as a positive amount that is taken away; round-off
    # keeps its printed sign.
    amount_minor: int


@dataclass(frozen=True)
class BillSpec:
    sample_id: str
    slug: str
    shop_name: str
    address: str
    bill_number: str
    bill_date: date
    currency: Literal["INR", "USD"]
    category: Category
    tax_mode: TaxMode
    items: tuple[Item, ...]
    adjustments: tuple[Adjustment, ...]
    printed_total_minor: int
    title: str = "TAX INVOICE"
    footer: str = "Thank you. Visit again."
    seed: int = 0
    notes: tuple[str, ...] = field(default_factory=tuple)

    @property
    def items_minor(self) -> int:
        return sum(item.amount_minor for item in self.items)

    def adjustments_of(self, kind: AdjustmentKind) -> int:
        return sum(a.amount_minor for a in self.adjustments if a.kind == kind)

    @property
    def subtotal_after_discount_minor(self) -> int:
        return self.items_minor - self.adjustments_of("discount")


def item(description: str, quantity: int | str, rate_minor: int) -> Item:
    """An item line whose amount is quantity times rate, worked out in paise."""
    count = quantity if isinstance(quantity, int) else int(quantity.split()[0])
    return Item(description, str(quantity), rate_minor, count * rate_minor)


def _tax(label: str, amount_minor: int) -> Adjustment:
    return Adjustment("tax", label, amount_minor)


def _round(amount_minor: int) -> Adjustment:
    return Adjustment("round_off", "Round off", amount_minor)


GUEST_SAMPLES: tuple[BillSpec, ...] = (
    BillSpec(
        sample_id="guest-01",
        slug="shree-ganesh-kirana",
        shop_name="Shree Ganesh Kirana Stores",
        address="14, Laxmi Road, Pune 411030",
        bill_number="4471",
        bill_date=date(2026, 12, 21),
        currency="INR",
        category="Groceries",
        tax_mode="included",
        items=(
            item("Toor dal 1 kg", 1, 16500),
            item("Basmati rice 5 kg", 1, 54500),
            item("Sunflower oil 1 L", 2, 15200),
            item("Atta 10 kg", 1, 38900),
            item("Sugar 1 kg", 2, 4600),
            item("Tea powder 500 g", 1, 26000),
            item("Bath soap 4 pc", 1, 12800),
            item("Haldi 100 g", 1, 3250),
        ),
        adjustments=(_tax("CGST 2.5%", 4561), _tax("SGST 2.5%", 4560), _round(-50)),
        printed_total_minor=191500,
        title="CASH MEMO",
        notes=("Prices include GST",),
        seed=101,
    ),
    BillSpec(
        sample_id="guest-02",
        slug="annapurna-tiffin-centre",
        shop_name="Annapurna Tiffin Centre",
        address="22, Usman Road, T. Nagar, Chennai 600017",
        bill_number="T-2208",
        bill_date=date(2026, 12, 20),
        currency="INR",
        category="Food",
        tax_mode="added",
        items=(
            item("Masala dosa", 2, 9000),
            item("Idli (2 pc)", 1, 5000),
            item("Ven pongal", 1, 7500),
            item("Filter coffee", 3, 3000),
            item("Medu vada", 2, 2500),
        ),
        adjustments=(_tax("CGST 2.5%", 1113), _tax("SGST 2.5%", 1113), _round(-26)),
        printed_total_minor=46700,
        seed=102,
    ),
    BillSpec(
        sample_id="guest-03",
        slug="kaveri-medicals",
        shop_name="Kaveri Medicals",
        address="8, Sayyaji Rao Road, Mysuru 570001",
        bill_number="KM/1187",
        bill_date=date(2026, 12, 18),
        currency="INR",
        category="Health",
        tax_mode="included",
        items=(
            item("Paracetamol 650 (15)", 2, 3050),
            item("Cough syrup 100 ml", 1, 11800),
            item("Vitamin C tablets", 1, 19900),
            item("Antiseptic liquid", 1, 9600),
            item("Bandage roll", 2, 3500),
        ),
        adjustments=(
            Adjustment("discount", "Discount 10%", 5440),
            _tax("CGST 6%", 2623),
            _tax("SGST 6%", 2623),
            _round(40),
        ),
        printed_total_minor=49000,
        notes=("MRP includes GST",),
        seed=103,
    ),
    BillSpec(
        sample_id="guest-04",
        slug="lakeview-stationers",
        shop_name="Lakeview Stationers",
        address="5, Upper Lake Road, Bhopal 462001",
        bill_number="1093",
        bill_date=date(2026, 12, 16),
        currency="INR",
        category="Shopping",
        tax_mode="none",
        items=(
            item("Notebook A4 200 pg", 4, 8500),
            item("Gel pens (10)", 2, 12000),
            item("Geometry box", 1, 14500),
            item("Art paper sheet", 20, 600),
            item("Glue stick", 3, 2500),
        ),
        adjustments=(),
        # The items add up to 920.00; the shop printed 932.00.
        printed_total_minor=93200,
        title="ESTIMATE",
        seed=104,
    ),
    BillSpec(
        sample_id="guest-05",
        slug="sahyadri-travels",
        shop_name="Sahyadri Travels",
        address="Old CBS, Nashik 422001",
        bill_number="ST-56021",
        bill_date=date(2026, 11, 26),
        currency="INR",
        category="Travel",
        tax_mode="added",
        items=(item("Nashik-Pune AC sleeper", 2, 65000),),
        adjustments=(Adjustment("charge", "Booking fee", 4000), _tax("GST 5%", 6500)),
        printed_total_minor=140500,
        title="TICKET RECEIPT",
        footer="Happy journey.",
        seed=105,
    ),
    BillSpec(
        sample_id="guest-06",
        slug="hill-road-home-centre",
        shop_name="Hill Road Home Centre",
        address="31, Hill Road, Bandra West, Mumbai 400050",
        bill_number="CN-0412",
        bill_date=date(2026, 12, 9),
        currency="INR",
        category="Home",
        tax_mode="none",
        items=(
            item("Return: kadai 28 cm", 1, -149900),
            item("Return: steel ladle", 1, -19900),
        ),
        adjustments=(),
        printed_total_minor=-169800,
        title="CREDIT NOTE",
        footer="Refund paid to card.",
        seed=106,
    ),
    BillSpec(
        sample_id="guest-07",
        slug="terminal-two-duty-free",
        shop_name="Terminal Two Duty Free",
        address="Departures, Bengaluru",
        bill_number="DF-88213",
        bill_date=date(2026, 12, 5),
        currency="USD",
        category="Shopping",
        tax_mode="none",
        items=(
            item("Chocolate gift box", 2, 1850),
            item("Perfume 50 ml", 1, 6400),
            item("Keychain", 3, 450),
        ),
        adjustments=(),
        printed_total_minor=11450,
        title="SALES RECEIPT",
        footer="Prices in US dollars.",
        seed=107,
    ),
    BillSpec(
        sample_id="guest-08",
        slug="kshitij-broadband",
        shop_name="Kshitij Broadband",
        address="44, MI Road, Jaipur 302001",
        bill_number="KB-2611-0457",
        bill_date=date(2026, 11, 28),
        currency="INR",
        category="Bills and utilities",
        tax_mode="added",
        items=(
            item("Fibre 100 Mbps, Dec", 1, 69900),
            item("Static IP add-on", 1, 10000),
        ),
        adjustments=(_tax("CGST 9%", 7191), _tax("SGST 9%", 7191), _round(18)),
        printed_total_minor=94300,
        footer="Pay by 10 Dec to avoid late fee.",
        seed=108,
    ),
)

TRY_SAMPLES: tuple[BillSpec, ...] = (
    BillSpec(
        sample_id="try-01",
        slug="nandini-fruits",
        shop_name="Nandini Fruits and Vegetables",
        address="Erragadda Market, Hyderabad 500018",
        bill_number="311",
        bill_date=date(2026, 12, 22),
        currency="INR",
        category="Groceries",
        tax_mode="none",
        items=(
            item("Bananas (dozen)", 1, 6000),
            item("Apples 1 kg", 1, 18000),
            item("Tomatoes", "2 kg", 3000),
            item("Onions", "3 kg", 3500),
            item("Coriander bunch", 1, 1500),
            item("Green chillies 250 g", 1, 2000),
        ),
        adjustments=(),
        printed_total_minor=44000,
        title="CASH BILL",
        seed=201,
    ),
    BillSpec(
        sample_id="try-02",
        slug="gulmohar-sweets",
        shop_name="Gulmohar Sweets",
        address="12, Aminabad, Lucknow 226018",
        bill_number="G-7730",
        bill_date=date(2026, 12, 19),
        currency="INR",
        category="Food",
        tax_mode="added",
        items=(
            item("Kaju katli 500 g", 1, 48000),
            item("Motichoor laddoo 1 kg", 1, 42000),
            item("Samosa", 6, 1800),
        ),
        adjustments=(_tax("CGST 2.5%", 2520), _tax("SGST 2.5%", 2520), _round(-40)),
        printed_total_minor=105800,
        seed=202,
    ),
    BillSpec(
        sample_id="try-03",
        slug="thakur-dhaba",
        shop_name="Thakur Dhaba",
        address="Near Hall Gate, Amritsar 143001",
        bill_number="1588",
        bill_date=date(2026, 12, 14),
        currency="INR",
        category="Food",
        tax_mode="added",
        items=(
            item("Amritsari kulcha", 4, 7000),
            item("Dal makhani", 1, 22000),
            item("Paneer tikka", 1, 26000),
            item("Sweet lassi", 2, 8000),
        ),
        adjustments=(
            Adjustment("charge", "Service charge 5%", 4600),
            _tax("CGST 2.5%", 2415),
            _tax("SGST 2.5%", 2415),
            _round(-30),
        ),
        printed_total_minor=101400,
        seed=203,
    ),
    BillSpec(
        sample_id="try-04",
        slug="neelgiri-hardware",
        shop_name="Neelgiri Hardware",
        address="Raja Street, Coimbatore 641001",
        bill_number="NH-2290",
        bill_date=date(2026, 12, 11),
        currency="INR",
        category="Home",
        tax_mode="included",
        items=(
            item("PVC pipe 1 in, 3 m", 4, 9500),
            item("Wall putty 5 kg", 1, 41000),
            item("Paint brush 2 in", 2, 6500),
            item("Screws (box of 50)", 1, 9000),
        ),
        adjustments=(_tax("CGST 9%", 7704), _tax("SGST 9%", 7703)),
        printed_total_minor=101000,
        notes=("Prices include GST",),
        seed=204,
    ),
)


def expected_total_minor(spec: BillSpec) -> int:
    """What the printed lines add up to, given how the bill treats tax."""
    taxes = spec.adjustments_of("tax") if spec.tax_mode == "added" else 0
    return (
        spec.subtotal_after_discount_minor
        + spec.adjustments_of("charge")
        + taxes
        + spec.adjustments_of("round_off")
    )
