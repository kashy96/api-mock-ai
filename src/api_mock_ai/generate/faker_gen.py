"""Rule-based data generation with Faker.

Values are chosen from three signals, in order of priority:

1. Hard constraints in the schema (``enum``, ``const``, ``pattern``, ``format``,
   min/max). A string that doesn't match its ``pattern`` is regenerated from the
   regular expression itself.
2. The field name (``email``, ``city``, ``price``, ``iban``, ``createdAt`` ...).
3. The resource the field belongs to (``name`` of a *user* is a person's name,
   ``name`` of a *product* is a product name, ``name`` of a *bank* is a bank).
4. The spec's own ``example`` / ``examples`` values, when nothing above applies:
   a list of examples is used as a set of choices, a code-like example
   (``INV-2041``) keeps its shape with new digits and letters, and numeric
   examples set the range.

Within one object, related fields stay consistent: ``firstName``, ``lastName``,
``email`` and ``username`` describe the same person, and ``bankName``, ``bic``
and ``iban`` describe the same bank. Country-specific values (phone formats,
cities, currency, banks, price levels) come from :mod:`.locales`.
"""

from __future__ import annotations

import base64
import random
import re
import string
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from faker import Faker

from api_mock_ai.errors import GenerationError
from api_mock_ai.generate.locales import bank_details, pack_for, resolve_locale
from api_mock_ai.generate.regex_gen import from_pattern, matches
from api_mock_ai.spec.schema import flatten

MAX_DEPTH = 6


def _words(text: str) -> frozenset[str]:
    return frozenset(text.split())


PERSON_HINTS = _words(
    "user customer person people author owner employee member contact student patient "
    "driver staff account profile client teacher doctor seller buyer admin manager agent "
    "guest holder beneficiary payee"
)
PET_HINTS = _words("pet animal dog cat")
COMPANY_HINTS = _words(
    "company organization organisation org vendor supplier brand merchant store shop "
    "business tenant partner"
)
PRODUCT_HINTS = _words("product item article sku good listing variant")
LABEL_HINTS = _words("category tag genre type department label group team")
ORDER_HINTS = _words("order shipment delivery invoice")
TRANSACTION_HINTS = _words("transaction transfer payment payout deposit withdrawal charge")

CATEGORY_NAMES = (
    "Electronics", "Books", "Home & Kitchen", "Fashion", "Sports & Outdoors", "Toys & Games",
    "Beauty", "Groceries", "Garden", "Automotive", "Health", "Music", "Office Supplies",
    "Pet Supplies", "Travel", "Baby", "Jewelry", "Computers",
)  # fmt: skip
PRODUCT_NOUNS = (
    "Backpack", "Headphones", "Lamp", "Keyboard", "Water Bottle", "Sneakers", "Watch",
    "Notebook", "Jacket", "Mug", "Speaker", "Sunglasses", "Wallet", "Chair", "Kettle",
)  # fmt: skip
PRODUCT_ADJECTIVES = (
    "Classic", "Wireless", "Ergonomic", "Compact", "Premium", "Eco", "Smart", "Vintage",
    "Ultra", "Lightweight", "Handmade", "Portable",
)  # fmt: skip
DEBIT_NARRATIONS = (
    "ATM cash withdrawal", "Card payment - {company}", "Transfer to {person}",
    "Utility bill payment", "Mobile top-up", "Online purchase - {company}", "Rent payment",
    "Subscription - {company}",
)  # fmt: skip
CREDIT_NARRATIONS = (
    "Salary credit", "Transfer from {person}", "Interest credit", "Refund - {company}",
    "Cash deposit", "Payment received - {company}",
)  # fmt: skip


class FakerGenerator:
    """Generate values that satisfy a JSON schema and look realistic.

    ``locale`` accepts a Faker locale (``de_DE``), a country alias (``pk``,
    ``in``, ``uk``) or a region (``eu``). With a region, each generated record
    comes from one randomly chosen country of that region.
    """

    def __init__(self, locale: str = "en_US", seed: int | None = None) -> None:
        try:
            self.locales = resolve_locale(locale)
        except ValueError as exc:
            raise GenerationError(str(exc)) from None
        self.locale = locale
        self.random = random.Random(seed)
        self.fakers = {name: Faker(name) for name in self.locales}
        self.text = Faker("en_US")  # words/sentences: many locales only have Latin lorem
        self._use(self.locales[0])
        self._seed_fakers(seed)

    # ------------------------------------------------------------------ public API

    def reseed(self, seed: int) -> None:
        self.random.seed(seed)
        self._seed_fakers(seed)

    def generate(self, schema: dict[str, Any] | None, field: str = "", hint: str = "") -> Any:
        """Generate one value for ``schema``.

        Args:
            schema: OpenAPI/JSON schema with ``$ref``s already resolved.
            field: Name of the property being generated, used for heuristics.
            hint: Name of the resource being generated (e.g. ``"users"``).
        """
        if len(self.locales) > 1:
            self._use(self.random.choice(self.locales))
        return self._value(schema or {}, field, _hint_word(hint), 0, {})

    def uuid(self) -> str:
        return str(uuid.UUID(int=self.random.getrandbits(128), version=4))

    # ------------------------------------------------------------------ dispatch

    def _use(self, locale: str) -> None:
        self.faker = self.fakers[locale]
        self.pack = pack_for(locale)

    def _seed_fakers(self, seed: int | None) -> None:
        for faker in self.fakers.values():
            faker.seed_instance(seed)
        self.text.seed_instance(seed)

    def _value(
        self, schema: dict[str, Any], field: str, hint: str, depth: int, ctx: dict[str, Any]
    ) -> Any:
        if "const" in schema:
            return schema["const"]
        if schema.get("enum"):
            options = [value for value in schema["enum"] if value is not None] or schema["enum"]
            value = self.random.choice(options)
            ctx[_snake(field)] = value  # lets later fields agree, e.g. narration vs. type
            return value

        schema = flatten(schema)
        kind = _schema_type(schema)
        if kind == "object":
            return self._object(schema, field, hint, depth)
        if kind == "array":
            return self._array(schema, field, hint, depth)
        if kind == "integer":
            return self._integer(schema, field)
        if kind == "number":
            return self._number(schema, field)
        if kind == "boolean":
            return self._boolean(field)
        if kind == "null":
            return None
        return self._string(schema, field, hint, ctx)

    def _object(self, schema: dict[str, Any], field: str, hint: str, depth: int) -> dict[str, Any]:
        if depth >= MAX_DEPTH:
            return {}
        properties: dict[str, Any] = schema.get("properties") or {}
        required = set(schema.get("required") or [])
        # Deeply nested optional fields add noise without adding realism.
        names = [n for n in properties if depth < 3 or n in required]
        object_hint = _hint_word(field) if field and depth > 0 else hint
        ctx: dict[str, Any] = {}
        result: dict[str, Any] = {}
        for name in names:
            prop = properties[name] if isinstance(properties[name], dict) else {}
            result[name] = self._value(prop, name, object_hint, depth + 1, ctx)

        extra = schema.get("additionalProperties")
        if not properties and isinstance(extra, dict):
            for _ in range(self.random.randint(1, 3)):
                result[self.text.word()] = self._value(extra, "", hint, depth + 1, {})
        return result

    def _array(self, schema: dict[str, Any], field: str, hint: str, depth: int) -> list[Any]:
        if depth >= MAX_DEPTH:
            return []
        low = int(schema.get("minItems", 1 if depth < 3 else 0))
        high = int(schema.get("maxItems", max(low, 3)))
        count = self.random.randint(low, max(low, high))
        items = schema.get("items") if isinstance(schema.get("items"), dict) else {}
        item_field = _singular_field(field)
        values = [self._value(items, item_field, hint, depth + 1, {}) for _ in range(count)]
        if schema.get("uniqueItems"):
            unique: list[Any] = []
            for value in values:
                if value not in unique:
                    unique.append(value)
            values = unique
        return values

    # ------------------------------------------------------------------ numbers

    def _range(self, kind: str, default: tuple[float, float]) -> tuple[float, float]:
        low, high = _NUMBER_RANGES.get(kind, default)
        if kind == "money" and self.pack is not None:
            # 315 EUR is a normal price; 315 PKR is not.
            low, high = low * self.pack.money_scale, high * self.pack.money_scale
        return low, high

    def _integer(self, schema: dict[str, Any], field: str) -> int:
        low, high = self._range(_numeric_kind(field), _example_range(schema, (1, 1000)))
        low, high = _apply_bounds(schema, low, high, integer=True)
        value = self.random.randint(int(low), int(high))
        step = schema.get("multipleOf")
        if isinstance(step, int) and step > 0:
            value = max(int(low), value - value % step)
        return value

    def _number(self, schema: dict[str, Any], field: str) -> float:
        kind = _numeric_kind(field)
        if kind == "latitude":
            return float(self.faker.latitude())
        if kind == "longitude":
            return float(self.faker.longitude())
        low, high = self._range(kind, _example_range(schema, (0, 1000)))
        low, high = _apply_bounds(schema, low, high, integer=False)
        decimals = 1 if kind == "rating" else 2
        return round(self.random.uniform(low, high), decimals)

    def _boolean(self, field: str) -> bool:
        name = _snake(field)
        if re.search(r"deleted|archived|banned|blocked|locked|disabled|suspended|frozen", name):
            return self.random.random() < 0.1
        if re.search(r"active|enabled|verified|available|visible|published|in_stock", name):
            return self.random.random() < 0.85
        return self.random.random() < 0.5

    # ------------------------------------------------------------------ strings

    def _string(self, schema: dict[str, Any], field: str, hint: str, ctx: dict[str, Any]) -> str:
        value = _fit_length(self._string_value(schema, field, hint, ctx), schema, self.faker)
        pattern = schema.get("pattern")
        if isinstance(pattern, str) and not matches(pattern, value):
            # The pattern is a hard constraint: a realistic value that breaks it
            # is replaced by one built from the regular expression.
            min_length, max_length = schema.get("minLength"), schema.get("maxLength")
            generated = from_pattern(
                pattern,
                self.random,
                min_length=min_length if isinstance(min_length, int) else None,
                max_length=max_length if isinstance(max_length, int) else None,
            )
            if generated is not None:
                return generated
        return value

    def _string_value(
        self, schema: dict[str, Any], field: str, hint: str, ctx: dict[str, Any]
    ) -> str:
        if schema.get("format") == "email":
            return self._person(ctx)["email"]
        if schema.get("format") in (None, "date") and _is_birth_date(_snake(field)):
            return self._birth_date()
        value = self._string_by_format(schema.get("format"), field)
        if value is None:
            value = self._string_by_name(_snake(field), hint, ctx)
        if value is None:
            value = self._from_examples(schema)
        if value is None:
            value = self._fallback_string(schema)
        return value

    def _from_examples(self, schema: dict[str, Any]) -> str | None:
        """Use the spec's ``example``/``examples`` when no other signal applies."""
        values = [
            str(v)
            for v in _examples(schema)
            if isinstance(v, (str, int, float)) and not isinstance(v, bool)
        ]
        if not values:
            return None
        if len(values) > 1:
            return self.random.choice(values)
        value = values[0]
        if _is_code_like(value):
            return self._vary_like(value)
        return value

    def _vary_like(self, value: str) -> str:
        """'INV-2041' -> 'KQT-7305': same shape, new digits and capital letters."""
        out = []
        for i, char in enumerate(value):
            if char.isdigit() and char.isascii():
                leading = char != "0" and (i == 0 or not value[i - 1].isdigit())
                out.append(str(self.random.randint(1 if leading else 0, 9)))
            elif char.isupper() and char.isascii():
                out.append(self.random.choice(string.ascii_uppercase))
            else:
                out.append(char)  # lowercase words and punctuation are kept
        return "".join(out)

    def _string_by_format(self, fmt: str | None, field: str) -> str | None:
        if not fmt:
            return None
        formats = {
            "date-time": self._datetime,
            "date": lambda: self._datetime()[:10],
            "time": lambda: self._datetime()[11:19],
            "uri": self._url_for_field(field),
            "url": self._url_for_field(field),
            "uri-reference": lambda: "/" + self.faker.uri_path(),
            "uuid": self.uuid,
            "hostname": self.faker.domain_name,
            "ipv4": self.faker.ipv4,
            "ipv6": self.faker.ipv6,
            "password": lambda: self.faker.password(length=12),
            "byte": lambda: base64.b64encode(self.faker.binary(length=12)).decode(),
            "binary": lambda: "",
            "phone": self._phone,
            "iban": lambda: bank_details(self, self.pack, {})["iban"],
        }
        generator = formats.get(fmt)
        return generator() if generator else None

    def _string_by_name(self, name: str, hint: str, ctx: dict[str, Any]) -> str | None:
        if not name:
            return None
        return (
            self._banking(name, hint, ctx)
            or self._people(name, hint, ctx)
            or self._location(name)
            or self._technical(name)
            or self._business(name, hint)
            or self._text(name, hint)
            or self._date(name)
        )

    def _people(self, name: str, hint: str, ctx: dict[str, Any]) -> str | None:
        tokens, last = _tokens(name)
        if last == "email" or name in {"mail", "email_address"}:
            return self._person(ctx)["email"]
        if name in {"first_name", "firstname", "given_name", "forename"}:
            return self._person(ctx)["first"]
        if name in {"last_name", "lastname", "surname", "family_name"}:
            return self._person(ctx)["last"]
        if name in _words(
            "full_name fullname display_name contact_name author_name customer_name owner_name "
            "account_title account_holder holder_name card_holder cardholder cardholder_name "
            "card_holder_name beneficiary_name payee_name"
        ):
            return self._person(ctx)["full"]
        if name in {"username", "user_name", "login", "handle", "nickname", "screen_name"}:
            return self._person(ctx)["username"]
        if name == "name":
            return self._name_for(hint, ctx)
        if last == "name" and len(tokens) == 2:
            return self._name_for(name.split("_")[0], ctx)
        if name in {"gender", "sex"}:
            return self.random.choice(["female", "male"])
        if tokens & {"phone", "mobile", "telephone", "tel", "cell", "fax", "whatsapp"}:
            return self._phone()
        # National ids: only the country's own format, never a made-up one.
        for key, aliases in (
            ("cnic", {"cnic"}),
            ("pan", {"pan", "pan_number", "pan_no"}),
            ("aadhaar", {"aadhaar", "aadhar"}),
            ("upi", {"upi", "upi_id", "vpa"}),
        ):
            if (tokens & aliases or name in aliases) and self.pack and key in self.pack.extra:
                return self.pack.extra[key](self)
        if "cnic" in tokens:
            return f"{self.faker.numerify('#####-#######-#')}"
        return None

    def _banking(self, name: str, hint: str, ctx: dict[str, Any]) -> str | None:
        tokens, last = _tokens(name)
        bank = lambda: bank_details(self, self.pack, ctx)  # noqa: E731
        if name in {"bank", "bank_name", "bank_title", "institution", "institution_name"}:
            return bank()["name"]
        if "iban" in tokens:
            return bank()["iban"]
        if tokens & {"bic", "swift"}:
            return bank()["bic"]
        if "ifsc" in tokens:
            return bank()["ifsc"] or bank()["bic"]
        if ("account" in tokens or "acct" in tokens) and tokens & {"number", "no", "num"}:
            return bank()["account"]
        if name in {"acct", "acct_no", "account_no", "bban"}:
            return bank()["account"]
        if tokens & {"routing", "aba"}:
            extra = self.pack.extra.get("routing_number") if self.pack else None
            return extra(self) if extra else self.faker.numerify("#########")
        if name == "sort_code":
            extra = self.pack.extra.get("sort_code") if self.pack else None
            return extra(self) if extra else self.faker.numerify("##-##-##")
        if "card" in tokens and tokens & {"number", "no", "num", "pan"}:
            return self.faker.credit_card_number(self.random.choice(["visa16", "mastercard"]))
        if name in {"card_type", "card_brand", "card_network", "network", "scheme", "brand"} and (
            "card" in tokens or hint == "card"
        ):
            return self.random.choice(self._card_networks())
        if tokens & {"expiry", "expiration", "exp", "valid_thru"} and "card" in tokens | {hint}:
            return self.faker.credit_card_expire()
        if name in {"cvv", "cvc", "cvv2", "security_code"}:
            return self.faker.numerify("###")
        if (
            hint == "account" and name in {"type", "account_type", "kind"}
        ) or name == "account_type":
            local = "checking" if self.pack and self.pack.country_code == "US" else "current"
            return self.random.choice(["savings", local])
        if hint in TRANSACTION_HINTS:
            if name in {"type", "transaction_type", "direction", "kind"}:
                ctx[name] = self.random.choice(["debit", "credit"])
                return ctx[name]
            if name == "channel":
                return self.random.choice(["Mobile App", "Online", "ATM", "POS", "Branch"])
            if tokens & {"narration", "memo", "remarks", "description", "details"}:
                return self._narration(ctx)
            if tokens & {"reference", "ref"}:
                return "TXN" + self.faker.numerify("##########")
            if "status" in tokens:
                return self.random.choice(["completed", "completed", "pending", "failed"])
        if tokens & {"merchant", "payee", "counterparty"} and last != "id":
            return self.faker.company()
        return None

    def _location(self, name: str) -> str | None:
        tokens, last = _tokens(name)
        f = self.faker
        pack = self.pack
        if name in _words(
            "address street street_address address_line address_line1 address1 line1"
        ):
            return f.street_address()
        if last == "city" or name == "town":
            return self.random.choice(pack.cities) if pack and pack.cities else f.city()
        if name in {"state", "province", "region", "county"}:
            if pack and pack.provinces:
                return self.random.choice(pack.provinces)
            return _try(f, "state", "administrative_unit", "city")
        if "country" in tokens:
            return self._country(code=bool(tokens & {"code", "iso"}))
        if tokens & {"zip", "zipcode", "postcode", "postal", "pin", "pincode"}:
            return f.postcode()
        if tokens & {"latitude", "lat"}:
            return str(f.latitude())
        if tokens & {"longitude", "lng", "lon"}:
            return str(f.longitude())
        if tokens & {"timezone", "tz"}:
            return f.timezone()
        return None

    def _technical(self, name: str) -> str | None:
        tokens, last = _tokens(name)
        f = self.faker
        if tokens & _words("avatar image photo picture thumbnail logo icon cover banner"):
            return f"https://picsum.photos/seed/{self.random.randint(1, 9999)}/400/300"
        if tokens & {"url", "website", "homepage", "link", "href", "uri"}:
            return f.url()
        if tokens & {"domain", "hostname", "host"}:
            return f.domain_name()
        if tokens & {"ip", "ipv4"} or name == "ip_address":
            return f.ipv4()
        if "mac" in tokens:
            return f.mac_address()
        if tokens & {"uuid", "guid"} or last == "id":
            return self.uuid()
        if tokens & {"token", "secret", "hash", "checksum", "signature"} or name == "api_key":
            return f.sha256()
        if "password" in tokens:
            return f.password(length=12)
        if "slug" in tokens:
            return self.text.slug()
        if tokens & {"version", "semver"}:
            major, minor, patch = (self.random.randint(0, n) for n in (5, 20, 30))
            return f"{major}.{minor}.{patch}"
        if "user_agent" in name:
            return f.user_agent()
        if tokens & {"mime", "mimetype", "content_type"}:
            return f.mime_type()
        if tokens & {"file", "filename", "path"}:
            return f.file_name()
        return None

    def _business(self, name: str, hint: str) -> str | None:
        tokens, _ = _tokens(name)
        f = self.faker
        if tokens & _words(
            "company organization organisation employer brand vendor supplier manufacturer"
        ):
            return f.company()
        if tokens & {"job", "occupation", "profession", "position", "designation"}:
            return f.job()
        if "role" in tokens:
            return self.random.choice(["admin", "editor", "viewer", "member"])
        if "currency" in tokens:
            if self.pack:
                return self.pack.currency
            return f.currency_code()
        if tokens & {"sku", "code", "reference", "ref", "barcode", "serial"}:
            return f.bothify("??-#####").upper()
        if tokens & {"color", "colour"}:
            return f.color_name()
        if tokens & {"language", "lang", "locale"}:
            return f.language_code()
        if "status" in tokens:
            if hint in ORDER_HINTS:
                return self.random.choice(["pending", "processing", "shipped", "delivered"])
            return self.random.choice(["active", "pending", "inactive"])
        if "priority" in tokens:
            return self.random.choice(["low", "medium", "high"])
        return None

    def _text(self, name: str, hint: str) -> str | None:
        tokens, _ = _tokens(name)
        sentence = lambda: self.text.sentence(nb_words=self.random.randint(3, 6)).rstrip(".")  # noqa: E731
        if name == "title":
            return self.faker.job() if hint in PERSON_HINTS else sentence()
        if tokens & {"title", "headline", "subject", "caption"}:
            return sentence()
        if tokens & _words("description summary bio about excerpt overview"):
            return self.text.paragraph(nb_sentences=2)
        if tokens & _words("content body text message comment notes note review feedback"):
            return self.text.paragraph(nb_sentences=3)
        if tokens & {"tag", "keyword", "label", "category", "genre"}:
            return self.text.word()
        return None

    def _date(self, name: str) -> str | None:
        tokens, last = _tokens(name)
        if last in {"at", "timestamp", "time", "datetime"} or tokens & _words(
            "created updated modified deleted"
        ):
            return self._datetime()
        if last in {"date", "on"}:
            return self._datetime()[:10]
        return None

    def _fallback_string(self, schema: dict[str, Any]) -> str:
        max_length = schema.get("maxLength")
        if isinstance(max_length, int) and max_length > 40:
            return self.text.sentence(nb_words=6).rstrip(".")
        return self.text.word()

    # ------------------------------------------------------------------ helpers

    def _person(self, ctx: dict[str, Any]) -> dict[str, str]:
        """One consistent person per object, created on first use."""
        if "person" not in ctx:
            first = self.faker.first_name()
            last = self.faker.last_name()
            ascii_first, ascii_last = _ascii(first) or "user", _ascii(last) or "name"
            number = self.random.randint(1, 99)
            ctx["person"] = {
                "first": first,
                "last": last,
                "full": f"{first} {last}",
                "username": f"{ascii_first}{ascii_last[:1]}{number}",
                "email": f"{ascii_first}.{ascii_last}{number}@{self.faker.free_email_domain()}",
            }
        return ctx["person"]

    def _name_for(self, hint: str, ctx: dict[str, Any]) -> str:
        if hint in PERSON_HINTS:
            return self._person(ctx)["full"]
        if hint == "bank":
            return bank_details(self, self.pack, ctx)["name"]
        if hint in PET_HINTS:
            return self.faker.first_name()
        if hint in COMPANY_HINTS:
            return self.faker.company()
        if hint in PRODUCT_HINTS:
            return f"{self.random.choice(PRODUCT_ADJECTIVES)} {self.random.choice(PRODUCT_NOUNS)}"
        if hint in {"category", "genre", "department"}:
            return self.random.choice(CATEGORY_NAMES)
        if hint in LABEL_HINTS:
            return self.text.word().capitalize()
        if hint in {"city", "location", "place"}:
            return self.faker.city()
        if hint == "country":
            return self._country()
        if hint in {"project", "campaign", "event", "course", "plan"}:
            return self.faker.catch_phrase()
        return " ".join(self.text.words(nb=2)).title()

    def _phone(self) -> str:
        if self.pack and self.pack.phone:
            return self.pack.phone(self)
        return self.faker.phone_number()

    def _country(self, code: bool = False) -> str:
        """The locale's own country almost always, occasionally a foreign one."""
        if self.random.random() < 0.9:
            if self.pack:
                return self.pack.country_code if code else self.pack.country
            try:
                return self.faker.current_country_code() if code else self.faker.current_country()
            except (AttributeError, ValueError):
                pass
        return self.faker.country_code() if code else self.faker.country()

    def _card_networks(self) -> list[str]:
        local = {"IN": "RuPay", "PK": "PayPak"}.get(self.pack.country_code if self.pack else "")
        return ["Visa", "Mastercard", local or "American Express"]

    def _narration(self, ctx: dict[str, Any]) -> str:
        direction = next(
            (ctx[key] for key in ("type", "transaction_type", "direction", "kind") if key in ctx),
            None,
        )
        if direction == "credit":
            templates = CREDIT_NARRATIONS
        elif direction == "debit":
            templates = DEBIT_NARRATIONS
        else:
            templates = DEBIT_NARRATIONS + CREDIT_NARRATIONS
        template = self.random.choice(templates)
        return template.format(
            company=self.faker.company(),
            person=f"{self.faker.first_name()} {self.faker.last_name()}",
        )

    def _datetime(self) -> str:
        # Anchored to the start of today, so a seed gives the same data all day.
        now = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        moment = now - timedelta(seconds=self.random.randint(0, 2 * 365 * 24 * 3600))
        return moment.isoformat().replace("+00:00", "Z")

    def _birth_date(self) -> str:
        # An adult aged 18 to 80, anchored to today like _datetime.
        today = datetime.now(timezone.utc).date()
        return (today - timedelta(days=self.random.randint(18 * 365 + 5, 80 * 365))).isoformat()

    def _url_for_field(self, field: str):
        tokens = set(_snake(field).split("_"))
        if tokens & {"avatar", "image", "photo", "picture", "thumbnail", "logo", "icon"}:
            return lambda: f"https://picsum.photos/seed/{self.random.randint(1, 9999)}/400/300"
        return self.faker.url


# ---------------------------------------------------------------------- module helpers

_NUMBER_RANGES: dict[str, tuple[float, float]] = {
    "money": (5, 2000),
    "age": (18, 80),
    "year": (2000, 2026),
    "quantity": (0, 250),
    "rating": (1, 5),
    "percent": (0, 100),
    "duration": (1, 240),
    "small": (1, 50),
    "weight": (1, 100),
}

_MONEY = _words(
    "price amount total cost salary balance fee subtotal revenue budget tax discount income "
    "payment credit debit deposit withdrawal available ledger overdraft"
)


def _numeric_kind(field: str) -> str:
    tokens = set(_snake(field).split("_"))
    if tokens & {"lat", "latitude"}:
        return "latitude"
    if tokens & {"lng", "lon", "longitude"}:
        return "longitude"
    if tokens & {"rate", "percent", "percentage", "progress"}:
        return "percent"
    if "limit" in tokens and tokens & _words("daily monthly credit spending transfer withdrawal"):
        return "money"
    if tokens & _MONEY and not tokens & {"count", "page", "size"}:
        return "money"
    if "age" in tokens:
        return "age"
    if "year" in tokens:
        return "year"
    if tokens & _words("quantity qty stock inventory count views likes followers"):
        return "quantity"
    if tokens & {"rating", "stars", "score"}:
        return "rating"
    if tokens & {"duration", "minutes", "seconds", "hours"}:
        return "duration"
    if tokens & _words("page limit size per_page level rank position"):
        return "small"
    if tokens & _words("weight height width length depth"):
        return "weight"
    return "default"


def _apply_bounds(
    schema: dict[str, Any], low: float, high: float, *, integer: bool
) -> tuple[float, float]:
    step = 1 if integer else 0.01
    minimum = schema.get("minimum")
    maximum = schema.get("maximum")
    ex_min = schema.get("exclusiveMinimum")
    ex_max = schema.get("exclusiveMaximum")
    if isinstance(ex_min, bool):  # OpenAPI 3.0 style
        ex_min = minimum + step if ex_min and minimum is not None else None
    elif isinstance(ex_min, (int, float)):
        ex_min = ex_min + step
    if isinstance(ex_max, bool):
        ex_max = maximum - step if ex_max and maximum is not None else None
    elif isinstance(ex_max, (int, float)):
        ex_max = ex_max - step

    lower = ex_min if ex_min is not None else minimum
    upper = ex_max if ex_max is not None else maximum
    span = high - low
    if lower is not None and upper is not None:
        # The schema says exactly what is allowed; narrow it with the heuristic
        # range only when the two overlap.
        low, high = (
            (max(low, lower), min(high, upper)) if low < upper and high > lower else (lower, upper)
        )
    elif lower is not None:
        low = max(low, lower)
        high = max(high, low + span)
    elif upper is not None:
        high = min(high, upper)
        low = min(low, high - span)
    if integer:
        low, high = int(-(-low // 1)), int(high // 1)  # ceil / floor
        if low > high:
            high = low
    return low, high


def _examples(schema: dict[str, Any]) -> list[Any]:
    """``examples`` (JSON Schema / OpenAPI 3.1 list) or ``example`` (OpenAPI 3.0)."""
    examples = schema.get("examples")
    if isinstance(examples, list):
        found = [value for value in examples if value is not None]
        if found:
            return found
    example = schema.get("example")
    return [] if example is None or isinstance(example, (dict, list)) else [example]


def _example_range(schema: dict[str, Any], default: tuple[float, float]) -> tuple[float, float]:
    """A number range around the schema's examples, or ``default`` if it has none."""
    values = [
        v for v in _examples(schema) if isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    if not values:
        return default
    low, high = min(values), max(values)
    if low == high:
        low, high = (low * 0.5, low * 1.5) if low else (0, 10)
    return (min(low, high), max(low, high))


def _is_code_like(value: str) -> bool:
    """'INV-2041', 'PK-LHR-0042', 'user_17' -> True; 'Free text here' -> False."""
    return (
        0 < len(value) <= 64
        and not any(char.isspace() for char in value)
        and any(char.isdigit() for char in value)
        and "://" not in value
        and "@" not in value
    )


def _schema_type(schema: dict[str, Any]) -> str:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "null")
    if kind:
        return str(kind)
    if "properties" in schema or "additionalProperties" in schema:
        return "object"
    if "items" in schema:
        return "array"
    return "string"


def _fit_length(value: str, schema: dict[str, Any], faker: Faker) -> str:
    max_length = schema.get("maxLength")
    min_length = schema.get("minLength")
    if isinstance(max_length, int) and len(value) > max_length:
        value = value[:max_length]
    if isinstance(min_length, int) and len(value) < min_length:
        value = value + faker.pystr(min_chars=min_length - len(value), max_chars=min_length)
        value = value[:max_length] if isinstance(max_length, int) else value
    return value


def _tokens(name: str) -> tuple[set[str], str]:
    parts = name.split("_")
    return set(parts), parts[-1]


def _is_birth_date(name: str) -> bool:
    """'date_of_birth', 'birth_date', 'dob', 'birthday' -> True."""
    tokens, _ = _tokens(name)
    return bool(tokens & {"birth", "dob", "birthday", "birthdate"})


def _snake(name: str) -> str:
    name = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name)
    return re.sub(r"[^a-zA-Z0-9]+", "_", name).strip("_").lower()


def _hint_word(hint: str) -> str:
    """'/users/{id}/orders' -> 'order', 'Customers' -> 'customer'."""
    word = _snake(hint.rstrip("/").split("/")[-1]) if hint else ""
    word = word.split("_")[-1] if word else ""
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _singular_field(field: str) -> str:
    return _hint_word(field) if field else ""


def _ascii(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", normalized.lower())


def _try(faker: Faker, *methods: str) -> str:
    for method in methods:
        if hasattr(faker, method):
            try:
                return str(getattr(faker, method)())
            except AttributeError:
                continue
    return faker.word()
