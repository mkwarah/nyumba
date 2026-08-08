"""Malawi-specific reference data and helpers."""

# Districts, plus Mzuzu — it sits inside Mzimba district, but nobody searching
# for a house in Mzuzu thinks to type "Mzimba", so it gets its own entry.
REGIONS = {
    "Northern": [
        "Chitipa", "Karonga", "Likoma", "Mzimba", "Mzuzu", "Nkhata Bay", "Rumphi",
    ],
    "Central": [
        "Dedza", "Dowa", "Kasungu", "Lilongwe", "Mchinji", "Nkhotakota",
        "Ntcheu", "Ntchisi", "Salima",
    ],
    "Southern": [
        "Balaka", "Blantyre", "Chikwawa", "Chiradzulu", "Machinga", "Mangochi",
        "Mulanje", "Mwanza", "Neno", "Nsanje", "Phalombe", "Thyolo", "Zomba",
    ],
}

DISTRICTS = [d for districts in REGIONS.values() for d in districts]

# The four cities where most formal rentals sit — shown as quick filters.
MAIN_CITIES = ["Lilongwe", "Blantyre", "Mzuzu", "Zomba"]

PROPERTY_TYPES = [
    "House",
    "Apartment / Flat",
    "Townhouse",
    "Self-contained room",
    "Single room",
    "Boys' quarters",
    "Shop / Office space",
    "Plot / Land",
]

PRICE_PERIODS = ["per month", "per year", "for sale"]

AMENITIES = [
    "ESCOM electricity",
    "Solar power",
    "Piped water",
    "Borehole",
    "Water tank",
    "Walled & gated",
    "Security guard",
    "Parking / garage",
    "Tiled floors",
    "Fitted kitchen",
    "Hot water / geyser",
    "Internet ready",
    "Furnished",
    "Garden",
    "Servant quarters",
]


class PhoneError(ValueError):
    """Raised when a phone number is not a usable Malawian mobile number."""


def normalise_phone(raw: str) -> str:
    """Return a Malawian mobile number in bare E.164 digits, e.g. 265991234567.

    Accepts the shapes people actually type: 0991234567, 099 123 4567,
    +265 991 234 567, 265991234567.
    """
    digits = "".join(ch for ch in (raw or "") if ch.isdigit())
    if digits.startswith("265"):
        digits = digits[3:]
    elif digits.startswith("0"):
        digits = digits[1:]
    if len(digits) != 9 or digits[0] not in "789":
        raise PhoneError(
            "Enter a Malawian mobile number, e.g. 0991234567 or +265991234567."
        )
    return "265" + digits


def display_phone(e164: str) -> str:
    """265991234567 -> +265 991 234 567"""
    if not e164 or len(e164) != 12:
        return e164 or ""
    n = e164[3:]
    return f"+265 {n[0:3]} {n[3:6]} {n[6:9]}"


def format_mwk(amount: int) -> str:
    """250000 -> MK 250,000"""
    try:
        return "MK " + f"{int(amount):,}"
    except (TypeError, ValueError):
        return "MK -"
