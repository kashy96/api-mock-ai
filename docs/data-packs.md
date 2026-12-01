# Countries, regions and banking data

`--locale` decides what the generated people, addresses, phone numbers, prices, currencies
and bank details look like.

```bash
api-mock-ai serve openapi.yaml --locale pk     # Pakistan
api-mock-ai serve openapi.yaml --locale in     # India
api-mock-ai serve openapi.yaml --locale eu     # euro area: every record from another country
api-mock-ai serve openapi.yaml --locale de_DE  # any Faker locale
```

## Accepted values

| Kind | Values |
|---|---|
| Country shortcut | `pk`, `in` / `ind`, `us`, `uk` / `gb`, `de`, `fr`, `es`, `it`, `nl` (also full names like `india`) |
| Region | `eu` (also `europe`): Germany, France, Spain, Italy, Netherlands, Belgium, Portugal, Austria, Finland, Ireland; `south_asia`: Pakistan, India |
| Faker locale | any of [Faker's locales](https://faker.readthedocs.io/en/master/locales.html), e.g. `ja_JP`, `pt_BR`, `ar_SA` |

With a region, each **record** comes from one randomly chosen country, so a customer's
name, phone number, city, bank and IBAN all belong to the same country.

## Country packs

Faker's locales vary in quality. For example, `en_PK` produces US phone numbers, and its
"current country" is the United States. Country packs fill those gaps:

| Pack | Currency | Phone | Banks (examples) | Extras |
|---|---|---|---|---|
| Pakistan `en_PK` | PKR | `+92 3xx xxxxxxx` | HBL, UBL, MCB, Meezan, Allied, Bank Alfalah | real cities and provinces, IBAN `PKkk BANK ...`, CNIC `xxxxx-xxxxxxx-x` |
| India `en_IN` | INR | `+91 9xxxx xxxxx` | SBI, HDFC, ICICI, Axis, Kotak, PNB | IFSC `HDFC0123456`, PAN `ABCDE1234F`, UPI `name@oksbi` |
| United States `en_US` | USD | `+1 (xxx) xxx-xxxx` | Chase, Bank of America, Wells Fargo, Citi | 9-digit routing number |
| United Kingdom `en_GB` | GBP | `+44 7xxx xxxxxx` | Barclays, HSBC UK, Lloyds, NatWest | sort code `12-34-56` |
| Euro area (10 countries) | EUR | Faker's local formats | Deutsche Bank, BNP Paribas, Santander, UniCredit, ING, ... | country-specific IBANs |

Each pack also sets a **price scale**. A product that costs 40 in EUR costs about 11,000 in
PKR, so amounts look right for the currency.

Locales without a pack still work, with Faker's data and a random currency.

## Banking fields

These field names are recognised in any API (camelCase, snake_case and kebab-case all work):

| Field | Example (`--locale pk`) |
|---|---|
| `bankName`, `bank`, `institution` | `Allied Bank` |
| `iban` | `PK46ABPA6426212997220033` (valid check digits) |
| `bic`, `swift`, `swiftCode` | `ABPAPKAN` |
| `ifsc`, `ifscCode` | (India) `HDFC0642621` |
| `accountNumber`, `accountNo`, `acctNo` | `5807302157368193` |
| `accountTitle`, `accountHolder`, `cardHolderName` | `Wafa Wadood` |
| `routingNumber`, `sortCode` | (US / UK formats) |
| `cardNumber`, `expiry`, `cvv`, `network` | 16-digit Visa/Mastercard number, `08/29`, `123`, `Visa` (`RuPay` in India, `PayPak` in Pakistan) |
| `currency` | the country's currency |
| `balance`, `amount`, `available`, `ledger`, `dailyLimit` | money, scaled to the currency |

Within one record, bank fields are consistent: `bankName`, `bic` and the bank code inside
the `iban` describe the same bank.

### Transactions

On resources named like transactions, transfers or payments:

| Field | Value |
|---|---|
| `type`, `direction` | `debit` / `credit` |
| `narration`, `memo`, `description` | matches the type: "Salary credit" or "Transfer from …" for credits, "ATM cash withdrawal" or "Card payment - …" for debits |
| `reference` | `TXN4493909266` |
| `channel` | `Mobile App`, `Online`, `ATM`, `POS`, `Branch` |
| `status` | `completed`, `pending`, `failed` |
| `merchant`, `payee` | a company name |

## Banking example

`examples/banking.yaml` is a complete retail-banking API (customers, accounts, statements,
transfers, cards, payees, exchange rates):

```bash
api-mock-ai serve examples/banking.yaml --locale pk
```

Every account has its own statement with several transactions. A transfer
(`POST /v1/accounts/{accountId}/transactions` with an amount and a payee) is stored with a
generated reference, currency, channel and status, the fields a real bank would add.
