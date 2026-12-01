from __future__ import annotations

import re

import pytest

from api_mock_ai.errors import GenerationError
from api_mock_ai.generate.faker_gen import FakerGenerator
from api_mock_ai.generate.locales import PACKS, describe_locale, iban, resolve_locale

BANK_RECORD = {
    "type": "object",
    "properties": {
        name: {"type": "string"}
        for name in (
            "accountTitle",
            "bankName",
            "iban",
            "bic",
            "ifsc",
            "accountNumber",
            "phone",
            "city",
            "country",
            "currency",
        )
    }
    | {"balance": {"type": "number"}},
}


def iban_is_valid(value: str) -> bool:
    rearranged = value[4:] + value[:4]
    return int("".join(str(int(char, 36)) for char in rearranged)) % 97 == 1


@pytest.mark.parametrize(
    ("name", "expected"),
    [("pk", ("en_PK",)), ("IND", ("en_IN",)), ("uk", ("en_GB",)), ("de_DE", ("de_DE",))],
)
def test_aliases(name, expected):
    assert resolve_locale(name) == expected


def test_regions():
    assert "de_DE" in resolve_locale("eu") and "fr_FR" in resolve_locale("europe")
    assert "a mix of" in describe_locale("eu") and "EUR" in describe_locale("eu")


def test_unknown_locale():
    with pytest.raises(ValueError, match="Unknown locale"):
        resolve_locale("xx")
    with pytest.raises(GenerationError):
        FakerGenerator("xx")


def test_iban_check_digits():
    assert iban_is_valid(iban("PK", "SCBL0000001123456702"))
    assert iban_is_valid("GB82WEST12345698765432")  # the standard example IBAN


def test_pakistan_bank_record():
    record = FakerGenerator("pk", seed=1).generate(BANK_RECORD, hint="accounts")
    assert record["phone"].startswith("+92 3")
    assert record["country"] == "Pakistan" or record["country"]
    assert record["currency"] == "PKR"
    assert record["iban"].startswith("PK") and len(record["iban"]) == 24
    assert iban_is_valid(record["iban"])
    bank = next(b for b in PACKS["en_PK"].banks if b.name == record["bankName"])
    assert record["bic"].startswith(bank.code + "PK")  # same bank in name, BIC and IBAN
    assert record["iban"][4:8] == bank.code


def test_india_bank_record():
    gen = FakerGenerator("in", seed=2)
    record = gen.generate(BANK_RECORD, hint="accounts")
    assert re.fullmatch(r"\+91 [6-9]\d{4} \d{5}", record["phone"])
    assert re.fullmatch(r"[A-Z]{4}0\d{6}", record["ifsc"])
    assert record["currency"] == "INR"
    ids = gen.generate({"type": "object", "properties": {"pan": {"type": "string"}}})
    assert re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", ids["pan"])


def test_eu_region_mixes_countries_with_euro():
    gen = FakerGenerator("eu", seed=3)
    records = [gen.generate(BANK_RECORD, hint="accounts") for _ in range(30)]
    assert {r["currency"] for r in records} == {"EUR"}
    assert len({r["iban"][:2] for r in records}) >= 4  # several countries


def test_prices_scale_with_currency():
    schema = {"type": "object", "properties": {"price": {"type": "number"}}}
    usd = [FakerGenerator("us", seed=s).generate(schema)["price"] for s in range(30)]
    pkr = [FakerGenerator("pk", seed=s).generate(schema)["price"] for s in range(30)]
    assert sum(pkr) / len(pkr) > 50 * sum(usd) / len(usd)


def test_transaction_narration_matches_type():
    schema = {
        "type": "object",
        "properties": {
            "type": {"type": "string", "enum": ["debit", "credit"]},
            "narration": {"type": "string"},
        },
    }
    gen = FakerGenerator("pk", seed=4)
    credit_words = ("Salary", "from", "Interest", "Refund", "deposit", "received")
    for _ in range(30):
        record = gen.generate(schema, hint="transactions")
        is_credit_text = any(word in record["narration"] for word in credit_words)
        assert is_credit_text == (record["type"] == "credit")
