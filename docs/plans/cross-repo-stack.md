# Labels, the ERP and shared libraries: one stack across three repositories

> The plan to print labels from the shop with label-studio's engine, post the shop's sales to djangoerp's ledger, and keep the code the repositories share in packages: what goes where, in what order, and what the maintainer decides.

**Status:** proposed, 2026-12-24. Nothing here is built. It covers issues #12 and #53 (labels) and #77 (the ERP ledger). Its decisions become ADRs with the first pull request that implements each one.

## The decisions in short

1. **The shop runs label-studio's own engine.** label-studio publishes its engine as a Python package, and the shop calls it in-process. Nothing is rewritten in Python, and a template opens the same way in VS Code and in the shop.
2. **The shop and the ERP stay separate services.** They share packages and an API contract, never a database or each other's apps. This keeps to [ADR 0001](../adr/0001-django-postgres-and-commerce.md) here and ADR 0006 in djangoerp.
3. **What both Django projects need moves to a small package, `django-kit`.** It starts with code that already exists twice.
4. **Labels come first.** They are on the launch path (milestone M3); the kit and the ledger are not, and the launch does not wait for them.

In this plan "label-studio" is always [bash-365/label-studio](https://github.com/bash-365/label-studio), the thermal-label tool. Issues #10 and #11 mean a different product of the same name, HumanSignal's annotation tool. That work is not part of this plan.

## What each repository owns

| Repository | Owns | Publishes | Uses |
| --- | --- | --- | --- |
| `label-studio` | The label languages, templates and merging, barcodes, checks, previews, and sending to a printer | `bash365-labels` (Python) and the VS Code extension | |
| `django-kit` (new) | Request ids, JSON logs, the error envelope, health checks; later API keys and idempotency | `bash365-django` (Python) | |
| `1984-bookstore` | Books, copies, orders; which label to print and when; the day's ledger batch | The shop's image | Both packages, and the ERP's API |
| `djangoerp` | The ledger, accounts and reports | The ERP's image and its API contract | `bash365-django`; `bash365-labels` when its warehouse needs labels |

Both package names were free on PyPI on 2026-12-24.

## Labels

### What was tested

The engine's core (merge, checks, SVG preview, barcodes) was bundled from label-studio's `main` at `e8b2d23` and run inside Python with `mini-racer`, an embedded V8:

| Check | Result |
| --- | --- |
| Changes needed in label-studio's code | None. One missing browser function (`atob`) was supplied |
| Load time | 44 ms, once per process |
| Merge 1,000 labels | 6 ms |
| Merge and draw 100 previews | 0.3 s |
| A title containing printer commands (`^XZ^XA ~JA`) | Escaped, so it prints as text |
| Size | 1 MB for the engine, 22 MB for `mini-racer`; wheels exist for Linux on x86 and ARM |

Not tested: a physical printer, a scan of a printed label, and the shop's container image.

### Fix first, in label-studio

| Problem | Effect on the shop | Issue |
| --- | --- | --- |
| Previews draw QR codes at twice their printed size (126 dots instead of 63 in the test) | Wrong previews, and wrong labels on an office printer | [#83](https://github.com/bash-365/label-studio/issues/83) |
| Labels are sent as Latin-1, so `Ł` arrives as `A` and curly quotes as control characters | 29 of the shop's 3,381 titles have characters outside Latin-1. Templates need `^CI28` and a UTF-8 send | To be filed |
| The checker flags commas in titles, and a valid QR command | False warnings on ordinary books | [#84](https://github.com/bash-365/label-studio/issues/84), [#85](https://github.com/bash-365/label-studio/issues/85) |

### Creating a label

A new `labels` app stores templates as ZPL with label-studio's `{{field}}` placeholders. Three come built in:

- **Copy label:** the SKU as Code 128 and as a QR code, a short title, the author, the price and the shelf.
- **Shelf label:** the location, as text and as a QR code.
- **Slip:** the copy label on a loose card, for rare or fragile books that should not take an adhesive.

A Manager edits a template in the staff workbench beside a live preview, or in VS Code, and imports it. Saving makes a new version. A template with an unknown field or a blocking error cannot be activated. Titles need shortening: 869 of the 3,381 are over 30 characters, so the shop supplies a `short_title` field that breaks at a word. The codes hold the SKU or the location and nothing else.

### Invoking a label

| From | How |
| --- | --- |
| The workbench | Print on a copy, on all of a book's copies, or on a selection in Stock |
| Receiving stock | An option to queue labels for the new copies, on the receive form and in bulk receiving (#52) |
| A price or shelf change | The copy joins a "labels out of date" list; nothing prints by itself |
| The command line | `bookstore labels print SKU…`, `--received-since DATE`, `--location PATH`, `--stale` |
| The API | `POST /api/v1/labels/jobs`; a repeated request with the same key makes one job |

### Printing a label

The shop's server will be in the cloud and the label printer is on the shop's own network, so the server cannot reach it. There are two routes:

- **Any printer:** a print page of exact-size labels or sheets, printed from the browser. It needs only label-studio #83 fixed, so it ships first.
- **A thermal printer:** a small agent, part of `bash365-labels`, runs on a computer in the shop. It asks the server for jobs over HTTPS with an API key and sends them to the printer. The printer's address stays in the agent's own settings, so no request to the server can choose where data is sent.

Each job keeps its template version and the data it printed, which is how the shop knows a label is out of date. `copy.label_printed` is logged when the printer accepts the data; a raw network printer does not confirm that paper came out. If the agent stops between sending and reporting back, the job waits for a person instead of printing twice.

## The ERP

### Where the two stand

| | 1984 Bookstore | djangoerp | Alignment |
| --- | --- | --- | --- |
| Stock | One row per unique copy, at its own cost | Quantities at a moving average | Keep apart; send totals, not stock |
| Money | Whole cents | Decimals | Convert at the API |
| Users | Own model, sign-in by email | Django's default, sign-in by username | Keep apart; the shop gets a service account |
| API | `/api/v1`, OpenAPI 3, cursors, error envelope | Unversioned, OpenAPI 2, page numbers, DRF's errors | The ERP moves to `/api/v1` and OpenAPI 3, as its own plan says |
| Machine access | Hashed API keys | Passwords and JWT only | The ERP adopts the shop's key code through the kit |
| Request ids and JSON logs | Has them | Has its own copy | The first thing in the kit |
| Dependencies | Floating | Pinned exactly | The ERP should float, by fleet rule |

App names such as `accounts`, `core`, `inventory` and `sales` exist in both projects, which is one more reason not to install one inside the other.

### Posting a day's sales

**The ERP needs a change first.** Its ledger can refuse duplicates through `source_reference`, but the API makes that field read-only. A retry after a lost response would post the day twice. The ERP therefore adds `POST /api/v1/journal/postings/`, which:

- takes the reference, the date and lines by account code;
- goes through the ERP's existing `post_entry` service;
- returns the existing entry when the same posting is repeated, and a 409 when the reference is known but the amounts differ;
- accepts a service key that can do only this.

**The shop then builds a daily batch.** Every payment, fulfilled order and refund belongs to exactly one batch. Something that arrives late goes into the next batch, so a posted day never changes.

| Event | Debit | Credit |
| --- | --- | --- |
| Payment received | Clearing account for that method | Customer deposits |
| Order fulfilled | Customer deposits | Sales by channel, shipping income, sales tax payable |
| Cost of the books sold | Cost of goods sold | Inventory |
| Refund after the order was fulfilled | Sales returns, sales tax payable | Clearing account |
| Refund before it was fulfilled | Customer deposits | Clearing account |
| A returned book back on the shelf | Inventory | Cost of goods sold |

The account codes are settings, and the mapping needs an accountant's review before real books use it. Three gaps in the shop's data affect it:

- **Cost** is optional on a copy. A batch lists the books sold without one instead of posting zero silently.
- **Marketplace and card fees** are not recorded, so payouts will not match the clearing accounts until they are.
- **Tax in a refund** is not stored separately and has to be derived from the order's lines.

`contract/erp-posting.schema.json` is kept in both repositories with a test on each side, following fleet rule UPS-BE-32.

## The shared package

`bash365-django` takes code only when two projects use it.

| Release | Contents | Source |
| --- | --- | --- |
| 0.1 | Request-id middleware, JSON logs with secret redaction, the error envelope, health endpoints | Both projects' `core/`; the shop's redaction and envelope |
| 0.2 | API keys as an abstract model with scopes, and idempotency keys | The shop's `ApiKey`; idempotency is new |
| Later | Events and signed webhooks | The ERP's own plan, once a second project needs them |

It owns no tables: each project keeps its own models and migrations. The audit trails, roles, money types and pagination stay where they are, because the two projects differ there for good reasons.

The fleet's dependencies float, so a bad release reaches both projects at their next build. The kit's CI therefore runs both projects' test suites against a release candidate before publishing. `bash365-labels` does the same with the shop's label tests.

## Order of work

Each row is one pull request or a short series in one repository. L, K and E can run side by side.

| Step | Repository | Delivers | Done when |
| --- | --- | --- | --- |
| **L1** | label-studio | The fixes above | A QR preview matches its printed size; a `Ł` survives to the printer's data |
| **L2** | label-studio | `bash365-labels`: the engine and its Python wrapper | The wheel merges, checks and draws the sample labels in CI on x86 and ARM |
| **L3** | 1984-bookstore | The `labels` app: templates, jobs, API, commands, workbench, print page | A label printed on an office printer scans at the till (closes #53) |
| **L4** | label-studio, then 1984-bookstore | The print agent and its job queue | A label queued in the cloud prints on the shop's thermal printer (closes #12) |
| **K1** | django-kit, then both projects | Release 0.1, adopted by each project | Both suites pass and each project's own copy is deleted |
| **K2** | django-kit, then both projects | Release 0.2 | The ERP accepts a scoped key; the shop's existing keys still work |
| **E1** | djangoerp | `/api/v1`, OpenAPI 3 and the posting endpoint | The same posting sent twice makes one entry |
| **E2** | 1984-bookstore | The daily batch, `bookstore ledger preview` and `post` | A day of test sales balances in a test ERP (closes #77) |

E1 needs K2, and E2 needs E1. L3 should land before the stock is received (#52, #59): the database holds one copy today, so nearly every label is still to be printed.

## Reuse review

| Candidate | Verdict | Why |
| --- | --- | --- |
| label-studio's engine | Adopt | Ours, MIT, tested above |
| `mini-racer` | Adopt | Runs the engine without a Node service. If it stops being maintained, the same bundle runs under Node |
| A Python port of the engine | Reject | Two implementations would drift apart |
| `zpl`, `simple-zpl2`, `brother-ql-inventree` | Reject | AGPL; no release since 2020; GPL. Brother printers use the print page |
| ZPLab, ZPL-Label-Designer | Reference | MIT visual designers, worth studying if editing ZPL proves too hard for staff |
| `django-guid`, `django-structlog` | Reference | Maintained, but both projects already meet the fleet's header and log format in little code |
| `drf-standardized-errors` | Reject | Its error format is not the fleet's envelope |
| `djangorestframework-api-key` | Reference | The shop's keys act as a user and are already in use |

## Decisions for the maintainer

| | Decision | Recommendation |
| --- | --- | --- |
| **D1** | Which label printer and label size? L4 needs a model to test on | A Zebra-compatible network printer at 203 dpi, with 2.25 × 1.25 in removable labels (the size #12 proposes) |
| **D2** | Where does `django-kit` live? | A new `bash-365/django-kit` repository, which you create. The 42-repository cap covers only the `bamr87` account. Keeping it inside djangoerp would tie its releases to the ERP's |
| **D3** | May the packages be published on PyPI? | Yes, under a BASH account with trusted publishing. The alternative is wheels attached to GitHub releases, which cannot float |
| **D4** | Where does the ERP run, and who approves the account mapping? | Decide before E2; nothing earlier depends on it |

D1 blocks only L4, D2 blocks K1, and D3 blocks L3 and K1. L1 and L2 need no decision.
