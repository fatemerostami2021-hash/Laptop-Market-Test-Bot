"""Offer detection and field validation (step 1: no deletion, no database)."""
import hashlib
import re
from dataclasses import dataclass, field

# internal field name -> accepted labels (Persian / English)
FIELD_LABELS: dict[str, list[str]] = {
    "brand": ["برند", "brand"],
    "model": ["مدل", "model"],
    "ram": ["رم", "ram"],
    "storage": ["حافظه", "storage", "ssd", "هارد"],
    "price": ["قیمت", "price"],
    "condition": ["وضعیت", "condition"],
    "contact": ["شماره تماس", "تماس", "تلفن", "contact"],
}

FIELD_NAMES_FA: dict[str, str] = {
    "brand": "برند",
    "model": "مدل",
    "ram": "رم",
    "storage": "حافظه",
    "price": "قیمت",
    "condition": "وضعیت",
    "contact": "تماس",
}

REQUIRED_FIELDS = list(FIELD_LABELS.keys())

# a message counts as an offer when it has at least this many known labels
MIN_LABELS_TO_BE_OFFER = 2

VALID_CONDITIONS = {"نو", "استوک", "استاک", "new", "used", "stock"}

_LABEL_TO_FIELD = {
    label.lower(): name for name, labels in FIELD_LABELS.items() for label in labels
}
_ALTERNATION = "|".join(
    re.escape(label) for label in sorted(_LABEL_TO_FIELD, key=len, reverse=True)
)
_LINE_RE = re.compile(
    rf"^[\W_]*(?P<label>{_ALTERNATION})\s*[:：]\s*(?P<value>.*)$",
    re.IGNORECASE,
)

_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_CHAR_MAP = str.maketrans({"ك": "ک", "ي": "ی", "\u200f": "", "\u200e": ""})

_PHONE_RE = re.compile(r"^(?:\+98|0098|0)?9\d{9}$")
_USERNAME_RE = re.compile(r"^@[A-Za-z0-9_]{5,}$")


def normalize(text: str) -> str:
    return text.translate(_DIGIT_MAP).translate(_CHAR_MAP)


@dataclass
class OfferCheck:
    is_offer: bool
    fields: dict[str, str] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    invalid: dict[str, str] = field(default_factory=dict)

    @property
    def is_valid(self) -> bool:
        return self.is_offer and not self.missing and not self.invalid


def _validate(name: str, value: str) -> str | None:
    """Return a Persian reason if the value is invalid, else None."""
    if name == "price":
        if not re.search(r"\d", value):
            return "قیمت باید عدد داشته باشد"
    elif name == "condition":
        if value.strip().lower() not in VALID_CONDITIONS:
            return "وضعیت باید «نو» یا «استوک» باشد"
    elif name == "contact":
        compact = re.sub(r"[\s\-]", "", value)
        if not (_PHONE_RE.match(compact) or _USERNAME_RE.match(compact)):
            return "شماره موبایل (مثل 09121234567) یا آیدی تلگرام (@id) وارد کنید"
    return None


def validate_field(name: str, value: str) -> str | None:
    """Public wrapper: a Persian reason if the value is invalid for this field, else None."""
    return _validate(name, normalize(value).strip())


def check_offer(text: str | None) -> OfferCheck:
    if not text:
        return OfferCheck(is_offer=False)

    found: dict[str, str] = {}
    for line in normalize(text).splitlines():
        m = _LINE_RE.match(line.strip())
        if not m:
            continue
        name = _LABEL_TO_FIELD[m.group("label").lower()]
        found.setdefault(name, m.group("value").strip())

    if len(found) < MIN_LABELS_TO_BE_OFFER:
        return OfferCheck(is_offer=False)

    missing = [f for f in REQUIRED_FIELDS if not found.get(f)]
    invalid: dict[str, str] = {}
    for name, value in found.items():
        if value:
            reason = _validate(name, value)
            if reason:
                invalid[name] = reason

    return OfferCheck(is_offer=True, fields=found, missing=missing, invalid=invalid)


# ---- duplicate detection: a "fingerprint" of what is being sold -----------------
# The contact is NOT part of it: the same laptop with another phone number is still a duplicate.
FINGERPRINT_FIELDS = ["brand", "model", "ram", "storage", "price", "condition"]

_CONDITION_CANON = {
    "نو": "new", "new": "new",
    "استوک": "used", "استاک": "used", "used": "used", "stock": "used",
}
_STRIP_RE = re.compile(r"[\s\-_.,،٬/\\]+")


def _canon_text(value: str) -> str:
    """Lower case, no spaces or punctuation: 'ThinkPad T14-Gen 3' == 'thinkpad t14 gen3'."""
    return _STRIP_RE.sub("", normalize(value)).casefold()


def offer_fingerprint(fields: dict[str, str]) -> str:
    """Same laptop, same price, same condition -> same fingerprint, however it is written."""
    parts = []
    for name in FINGERPRINT_FIELDS:
        value = normalize(fields.get(name, ""))
        if name == "price":
            canon = re.sub(r"\D", "", value)  # 45,000,000 == 45000000 == ۴۵٬۰۰۰٬۰۰۰
        elif name == "condition":
            canon = _CONDITION_CANON.get(value.strip().casefold(), _canon_text(value))
        else:
            canon = _canon_text(value)
        parts.append(canon)
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
