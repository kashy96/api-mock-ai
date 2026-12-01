"""Country data packs, regions and aliases on top of Faker's locales.

Faker's locales differ a lot in quality: ``de_DE`` has German IBANs and phone
numbers, while ``en_PK`` falls back to US phone numbers and "United States".
A :class:`LocalePack` fills those gaps and adds things Faker doesn't know
about at all: the local currency, typical price levels, and real bank names
with matching BIC/IFSC codes.
"""

from __future__ import annotations

import string
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from faker.config import AVAILABLE_LOCALES

if TYPE_CHECKING:
    from api_mock_ai.generate.faker_gen import FakerGenerator

Generator = Callable[["FakerGenerator"], str]


@dataclass(frozen=True)
class Bank:
    name: str
    code: str  # 4-letter BIC institution code / IFSC prefix


@dataclass(frozen=True)
class LocalePack:
    country: str
    country_code: str
    currency: str
    money_scale: float = 1.0  # typical prices relative to EUR/USD
    banks: tuple[Bank, ...] = ()
    cities: tuple[str, ...] = ()
    provinces: tuple[str, ...] = ()
    phone: Generator | None = None
    account_digits: tuple[int, int] = (10, 12)
    uses_iban: bool = True
    extra: dict[str, Generator] = field(default_factory=dict)


def _digits(gen: FakerGenerator, count: int) -> str:
    return "".join(str(gen.random.randint(0, 9)) for _ in range(count))


def iban(country_code: str, bban: str) -> str:
    """Build an IBAN with valid ISO 7064 mod-97 check digits."""
    rearranged = bban + country_code + "00"
    number = int("".join(str(int(char, 36)) for char in rearranged.upper()))
    return f"{country_code}{98 - number % 97:02d}{bban}"


def _pk_iban(gen: FakerGenerator, bank: Bank) -> str:
    return iban("PK", bank.code + _digits(gen, 16))


def _ifsc(gen: FakerGenerator, bank: Bank) -> str:
    return f"{bank.code}0{_digits(gen, 6)}"


def _alnum(gen: FakerGenerator, count: int) -> str:
    return "".join(gen.random.choice(string.ascii_uppercase + string.digits) for _ in range(count))


def _bic(gen: FakerGenerator, bank: Bank, country_code: str) -> str:
    return f"{bank.code}{country_code}{_alnum(gen, 2)}"


PACKS: dict[str, LocalePack] = {
    "en_PK": LocalePack(
        country="Pakistan",
        country_code="PK",
        currency="PKR",
        money_scale=280,
        banks=(
            Bank("HBL", "HABB"),
            Bank("United Bank Limited", "UNIL"),
            Bank("MCB Bank", "MUCB"),
            Bank("Meezan Bank", "MEZN"),
            Bank("Allied Bank", "ABPA"),
            Bank("Bank Alfalah", "ALFH"),
            Bank("National Bank of Pakistan", "NBPA"),
            Bank("Standard Chartered Pakistan", "SCBL"),
        ),
        cities=(
            "Lahore",
            "Karachi",
            "Islamabad",
            "Rawalpindi",
            "Faisalabad",
            "Multan",
            "Peshawar",
            "Quetta",
            "Sialkot",
            "Gujranwala",
            "Hyderabad",
            "Bahawalpur",
            "Sargodha",
            "Abbottabad",
            "Sukkur",
        ),
        provinces=(
            "Punjab",
            "Sindh",
            "Khyber Pakhtunkhwa",
            "Balochistan",
            "Islamabad Capital Territory",
            "Gilgit-Baltistan",
            "Azad Kashmir",
        ),
        phone=lambda g: f"+92 3{g.random.randint(0, 4)}{g.random.randint(0, 9)} {_digits(g, 7)}",
        account_digits=(14, 16),
        extra={"cnic": lambda g: f"{_digits(g, 5)}-{_digits(g, 7)}-{_digits(g, 1)}"},
    ),
    "en_IN": LocalePack(
        country="India",
        country_code="IN",
        currency="INR",
        money_scale=85,
        banks=(
            Bank("State Bank of India", "SBIN"),
            Bank("HDFC Bank", "HDFC"),
            Bank("ICICI Bank", "ICIC"),
            Bank("Axis Bank", "UTIB"),
            Bank("Kotak Mahindra Bank", "KKBK"),
            Bank("Punjab National Bank", "PUNB"),
            Bank("Bank of Baroda", "BARB"),
        ),
        phone=lambda g: f"+91 {g.random.randint(6, 9)}{_digits(g, 4)} {_digits(g, 5)}",
        account_digits=(11, 16),
        uses_iban=False,
        extra={
            "pan": lambda g: (
                "".join(g.random.choice(string.ascii_uppercase) for _ in range(5))
                + _digits(g, 4)
                + g.random.choice(string.ascii_uppercase)
            ),
            "aadhaar": lambda g: (
                f"{g.random.randint(2, 9)}{_digits(g, 3)} {_digits(g, 4)} {_digits(g, 4)}"
            ),
            "upi": lambda g: (
                f"{g.text.user_name()}@{g.random.choice(['okhdfcbank', 'oksbi', 'ybl', 'paytm'])}"
            ),
        },
    ),
    "en_US": LocalePack(
        country="United States",
        country_code="US",
        currency="USD",
        banks=(
            Bank("JPMorgan Chase", "CHAS"),
            Bank("Bank of America", "BOFA"),
            Bank("Wells Fargo", "WFBI"),
            Bank("Citibank", "CITI"),
            Bank("U.S. Bank", "USBK"),
        ),
        phone=lambda g: f"+1 ({g.random.randint(201, 989)}) {_digits(g, 3)}-{_digits(g, 4)}",
        uses_iban=False,
        extra={"routing_number": lambda g: _digits(g, 9)},
    ),
    "en_GB": LocalePack(
        country="United Kingdom",
        country_code="GB",
        currency="GBP",
        money_scale=0.85,
        banks=(
            Bank("Barclays", "BARC"),
            Bank("HSBC UK", "HBUK"),
            Bank("Lloyds Bank", "LOYD"),
            Bank("NatWest", "NWBK"),
            Bank("Santander UK", "ABBY"),
        ),
        phone=lambda g: f"+44 7{_digits(g, 3)} {_digits(g, 6)}",
        account_digits=(8, 8),
        extra={"sort_code": lambda g: f"{_digits(g, 2)}-{_digits(g, 2)}-{_digits(g, 2)}"},
    ),
    "de_DE": LocalePack(
        country="Germany",
        country_code="DE",
        currency="EUR",
        banks=(
            Bank("Deutsche Bank", "DEUT"),
            Bank("Commerzbank", "COBA"),
            Bank("DZ Bank", "GENO"),
            Bank("Sparkasse", "SPKA"),
        ),
    ),
    "de_AT": LocalePack(
        country="Austria",
        country_code="AT",
        currency="EUR",
        banks=(
            Bank("Erste Bank", "GIBA"),
            Bank("Raiffeisen Bank", "RZBA"),
            Bank("Bank Austria", "BKAU"),
        ),
    ),
    "fr_FR": LocalePack(
        country="France",
        country_code="FR",
        currency="EUR",
        banks=(
            Bank("BNP Paribas", "BNPA"),
            Bank("Société Générale", "SOGE"),
            Bank("Crédit Agricole", "AGRI"),
            Bank("La Banque Postale", "PSST"),
        ),
    ),
    "es_ES": LocalePack(
        country="Spain",
        country_code="ES",
        currency="EUR",
        banks=(
            Bank("Banco Santander", "BSCH"),
            Bank("BBVA", "BBVA"),
            Bank("CaixaBank", "CAIX"),
            Bank("Banco Sabadell", "BSAB"),
        ),
    ),
    "it_IT": LocalePack(
        country="Italy",
        country_code="IT",
        currency="EUR",
        banks=(
            Bank("UniCredit", "UNCR"),
            Bank("Intesa Sanpaolo", "BCIT"),
            Bank("Banco BPM", "BAPP"),
        ),
    ),
    "nl_NL": LocalePack(
        country="Netherlands",
        country_code="NL",
        currency="EUR",
        banks=(Bank("ING", "INGB"), Bank("Rabobank", "RABO"), Bank("ABN AMRO", "ABNA")),
    ),
    "nl_BE": LocalePack(
        country="Belgium",
        country_code="BE",
        currency="EUR",
        banks=(Bank("KBC", "KRED"), Bank("Belfius", "GKCC"), Bank("BNP Paribas Fortis", "GEBA")),
    ),
    "pt_PT": LocalePack(
        country="Portugal",
        country_code="PT",
        currency="EUR",
        banks=(
            Bank("Millennium bcp", "BCOM"),
            Bank("Caixa Geral de Depósitos", "CGDI"),
            Bank("Novo Banco", "BESC"),
        ),
    ),
    "fi_FI": LocalePack(
        country="Finland",
        country_code="FI",
        currency="EUR",
        banks=(Bank("Nordea", "NDEA"), Bank("OP Financial Group", "OKOY")),
    ),
    "en_IE": LocalePack(
        country="Ireland",
        country_code="IE",
        currency="EUR",
        banks=(Bank("AIB", "AIBK"), Bank("Bank of Ireland", "BOFI")),
        phone=lambda g: f"+353 8{g.random.randint(3, 9)} {_digits(g, 3)} {_digits(g, 4)}",
    ),
}

REGIONS: dict[str, tuple[str, ...]] = {
    # Euro-area countries, so every record can use EUR consistently.
    "eu": (
        "de_DE",
        "fr_FR",
        "es_ES",
        "it_IT",
        "nl_NL",
        "nl_BE",
        "pt_PT",
        "de_AT",
        "fi_FI",
        "en_IE",
    ),
    "south_asia": ("en_PK", "en_IN"),
}

ALIASES: dict[str, str] = {
    "pk": "en_PK",
    "pakistan": "en_PK",
    "in": "en_IN",
    "ind": "en_IN",
    "india": "en_IN",
    "us": "en_US",
    "usa": "en_US",
    "uk": "en_GB",
    "gb": "en_GB",
    "de": "de_DE",
    "germany": "de_DE",
    "fr": "fr_FR",
    "france": "fr_FR",
    "es": "es_ES",
    "spain": "es_ES",
    "it": "it_IT",
    "italy": "it_IT",
    "nl": "nl_NL",
    "netherlands": "nl_NL",
    "europe": "eu",
}


def resolve_locale(name: str) -> tuple[str, ...]:
    """Turn ``"pk"``, ``"eu"`` or ``"de_DE"`` into the Faker locales to use.

    Raises ``ValueError`` for unknown names.
    """
    key = name.strip()
    key = ALIASES.get(key.lower(), key)
    if key.lower() in REGIONS:
        return REGIONS[key.lower()]
    if key in AVAILABLE_LOCALES:
        return (key,)
    raise ValueError(
        f"Unknown locale '{name}'. Use a Faker locale (en_US, de_DE, ...), a country alias "
        f"({', '.join(sorted(ALIASES)[:8])}, ...) or a region ({', '.join(REGIONS)})."
    )


def available_locale_names() -> list[str]:
    """Short names shown in help texts and docs."""
    return sorted({*ALIASES, *REGIONS})


def describe_locale(name: str) -> str:
    """Human-readable description, used in LLM prompts and the CLI banner."""
    locales = resolve_locale(name)
    packs = [PACKS[loc] for loc in locales if loc in PACKS]
    if len(locales) > 1:
        countries = ", ".join(pack.country for pack in packs) or ", ".join(locales)
        currencies = sorted({pack.currency for pack in packs})
        return f"a mix of {countries} (currency {'/'.join(currencies)})"
    if packs:
        return f"{packs[0].country} ({locales[0]}, currency {packs[0].currency})"
    return locales[0]


def pack_for(locale: str) -> LocalePack | None:
    return PACKS.get(locale)


def bank_details(gen: FakerGenerator, pack: LocalePack | None, ctx: dict[str, Any]) -> dict:
    """One consistent bank per object: name, BIC, IBAN/IFSC and account number."""
    if "bank" in ctx:
        return ctx["bank"]
    faker = gen.faker
    if pack and pack.banks:
        bank = gen.random.choice(pack.banks)
        low, high = pack.account_digits
        account = _digits(gen, gen.random.randint(low, high))
        details = {
            "name": bank.name,
            "bic": _bic(gen, bank, pack.country_code),
            "account": account,
            "iban": _pk_iban(gen, bank)
            if pack.country_code == "PK"
            else (faker.iban() if pack.uses_iban else ""),
            "ifsc": _ifsc(gen, bank) if pack.country_code == "IN" else "",
        }
    else:
        details = {
            "name": f"{faker.last_name()} Bank",
            "bic": faker.swift(length=8),
            "account": _digits(gen, gen.random.randint(10, 12)),
            "iban": faker.iban(),
            "ifsc": "",
        }
    if not details["iban"]:  # countries without IBAN still get a plausible value
        details["iban"] = details["account"]
    ctx["bank"] = details
    return details
