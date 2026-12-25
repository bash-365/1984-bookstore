# The command line

> Every `bookstore` command, grouped by task: finding books, receiving and moving stock, selling, intake and review, the market, the channels, accounts and the server.

`bookstore` is Django's `manage.py` under the shop's name: the commands here sit beside `migrate`, `createsuperuser` and the rest of Django's. Run `bookstore COMMAND --help` for a command's full options, and `bookstore COMMAND SUBCOMMAND --help` inside a group such as `review`.

## Before you start

The command works on the database in `DATABASE_URL`, from the environment or `.env` ([.env.example](../.env.example) lists every setting). Where the shop runs in containers, run it inside the app's container:

```bash
bookstore report summary                                                      # in the development environment
docker compose exec app bookstore report summary                              # the local compose stack
docker compose -f compose.prod.yml exec app bookstore report summary          # on the server
```

Whoever can run it can do everything: the command line asks for no sign-in and checks no role. Its changes are in the audit trail, but with no name against them. Use the staff workbench or the API when it matters who did it.

## Conventions

| Thing | How it works |
| --- | --- |
| Book id | The number in the `ID` column of `bookstore search`: `12` |
| SKU | One physical copy, as `bookstore copies` lists it: `000012-01` |
| Order | Its number, `S-000001`, or its id |
| Money | Typed as `3.50` |
| Condition | `new`, `fine`, `very_good`, `good`, `fair` or `poor` |
| Shelf | A path, `Fiction/British/A-F`; shelves that do not exist yet are made |
| `--json` | On most commands that list or show something: JSON instead of a table, for scripts |
| `--offline` | On commands that look books up: use cached answers only, make no network requests |
| Exit status | 0 when it worked, 1 on an error, with the reason printed. `import_sqlite` also uses 2 ([its runbook](migrating-from-sqlite.md)) |

`shelve`, `review bulk` and `review verdicts` only show their plan until you add `--apply`.

## A book from the door to the till

```bash
bookstore add 9780141439518                                    # look it up and catalogue it
bookstore search austen                                        # find its id
bookstore receive 1 --qty 2 --price 3.50 --cost 1.00 --condition very_good --location Fiction/British
bookstore price 000001-01 4.25                                 # reprice one copy
bookstore move 000001-01 Fiction/British/A-F                   # shelve it somewhere else
bookstore sell 000001-01 --price 4.00                          # sell it, here for less than its ticket
bookstore return 000001-01                                     # take it back and refund it
bookstore history --sku 000001-01                              # everything that happened to it
```

## Finding books

| Command | What it does |
| --- | --- |
| `search [WORDS]` | Finds books, forgiving typos; with no words, lists the catalog. `--in-stock`, `--sort`, `--desc`/`--asc`, `--group`, `--limit` (25), `--json` |
| `show BOOK_ID` | Everything about one book: details, copies, inventory cards, likely editions, scanned pages. `--json` |
| `export books` or `export copies` | CSV to the screen, or to a file with `--out FILE`. `--status` narrows copies to one status |

`--sort` takes `relevance`, `title`, `author`, `year`, `publisher`, `value`, `added` or `rarity`. `--group` takes `letter`, `author`, `section`, `publisher`, `decade`, `binding`, `value` or `rarity`; a book is listed once under each of its authors or sections.

Words can be mixed with filters:

| Filter | Finds |
| --- | --- |
| `author:` `subject:` `tag:` `publisher:` `collection:` | Books with that author, subject, tag, publisher or collection |
| `isbn:` | One ISBN |
| `in:Fiction` | Books on that shelf |
| `year:1900-1950` | Published in those years; `year:1925` for one |
| `value:5-20` | Estimated market value in that range; `value:20-` and up, `value:-5` and under |
| `rarity:rare` | Books that read rare; `rarity:scarce` for at least scarce |
| `status:in_stock` | Books with a copy in stock, as `--in-stock` |

Put single quotes around a filter whose value has a space, or the shell drops the inner quotes and only the first word is filtered on:

```bash
bookstore search 'publisher:"T. Egerton"'
bookstore search in:Fiction year:1800-1850 --in-stock --sort year --desc
```

## The catalog

| Command | What it does |
| --- | --- |
| `edit BOOK_ID` | Corrects an entry: `--title`, `--author`, `--isbn`, `--publisher`, `--year`, `--binding`, `--subject`, `--verified`/`--unverified`. `--author` and `--subject` replace the whole list; repeat them for several |
| `tag BOOK_ID TAG...` | Adds tags; with `--remove`, takes those tags off |
| `collection create NAME` | Makes a hand-picked group, or changes its `--description` |
| `collection add NAME BOOK_ID...` | Puts books in it; `collection remove` takes them out |
| `collection show [NAME]` | Every collection, or the books in one |
| `dupes` | Lists probable duplicate books |
| `dupes --merge KEEP DROP` | Folds the second book into the first |
| `reindex` | Rebuilds the full-text search index |

A merge moves the dropped book's copies, order lines, scans, scanned text, tags and collections to the kept one, fills the kept one's empty fields, and deletes the dropped entry. **No command undoes it**, so check both with `bookstore show` first.

## Stock

| Command | What it does |
| --- | --- |
| `receive BOOK_ID` | Puts copies into stock and prints their SKUs: `--qty` (1), `--price`, `--cost`, `--condition` (`good`), `--location`, `--notes` (never shown to a buyer) |
| `copies` | Lists copies: `--status` (`in_stock`, `reserved`, `sold`, `withdrawn`), `--location` (that shelf and those below it), `--book`, `--limit` (100), `--json` |
| `price SKU AMOUNT` | Reprices a copy |
| `move SKU SHELF` | Shelves a copy |
| `shelve` | Suggests a section for each unshelved copy from its book's subjects; `--apply` moves them, `--root "Main Floor"` puts the sections under a path, `--all` includes copies already shelved |
| `locations` | The shelf tree with in-stock counts. `--json` |
| `withdraw SKU --reason TEXT` | Takes a copy out of stock for good: damaged, lost, donated. The reason is required |
| `history` | The audit trail, newest first: `--book`, `--sku`, `--limit` (50), `--json` |

A sold copy cannot be withdrawn: return it first. A copy held for an order has to come off the order first.

## Sales and orders

| Command | What it does |
| --- | --- |
| `sell SKU` | Records a sale as an order of one line, already paid and handed over: `--price` (else the ticket price), `--channel` (`store`) |
| `return SKU` | Takes a sold copy back into stock and refunds it on its order |
| `orders list` | The latest orders from every channel: `--status` (`open`, `placed`, `fulfilled`, `cancelled`), `--channel`, `--attention` (only those flagged for a person), `--limit` (50), `--json` |
| `orders show ORDER` | One order with its lines, payments and refunds. `--json` |
| `orders release-holds` | Puts back copies whose hold has run out; the worker does this every minute |

`sell` only records the sale: it charges no card. **`return` can move real money:** it refunds the way the order was paid, so a web order paid through Stripe is refunded through Stripe. Ring customers up at the till, which handles discounts, change and receipts ([orders-and-till.md](orders-and-till.md)).

## Intake and review

Everything that comes in is recorded as a scan and matched. A certain match is catalogued at once and an uncertain one waits in review. [intake.md](intake.md) explains the scores.

| Command | What it does |
| --- | --- |
| `add [ISBN]` | Catalogues one book by ISBN, or by `--title` and `--author`. `--receive N` also puts copies into stock, with `--price`, `--cost`, `--condition` and `--location`. `--offline`, `--json` |
| `scan` | Reads ISBNs from a barcode scanner until an empty line. `--receive`, `--price`, `--condition` and `--location` apply to every scan. `--offline` |
| `scan PHOTO...` | Reads the barcodes in photos instead |
| `import csv FILE` | A spreadsheet; `--map 'Book Name=title'` names a column it does not recognise, and `--receive` stocks each row's quantity |
| `import cards FOLDER` | Digitized inventory cards ([tools/digitize](../tools/digitize/README.md)) |
| `import docai FOLDER` | Google Document AI JSON files, one per card. `--receive` stocks each card's quantity |
| `import legacy [FILE]` | The 2023 output, re-matched from scratch |
| `process` | Matches the scans still pending: `--limit`, `--again` (also those in review), `--refresh` (ignore cached answers), `--offline` |

The imports only record their rows. Add `--process` to match them in the same run, or run `bookstore process` afterwards. A scan that could not be looked up stays pending until the next `process`.

```bash
bookstore scan --receive 1 --price 3.50 --location Fiction
bookstore import csv books.csv --map 'Book Name=title' --map 'Qty=quantity' --receive --process
```

### The review queue

| Command | What it does |
| --- | --- |
| `review list` | Scans waiting for a decision: `--status` (`review`, `pending`, `accepted`, `rejected`), `--limit` (50), `--json` |
| `review show SCAN_ID` | What the scan saw and its ranked candidates. `--json` |
| `review accept SCAN_ID` | Accepts it: `--candidate N` picks one from `review show`; `--title`, `--author` and `--isbn` catalogue it as typed; `--receive` overrides how many copies it stocks |
| `review reject SCAN_ID` | Sets it aside; `--note` says why |
| `review retry SCAN_ID` | Matches it again. `--offline` |
| `review reopen SCAN_ID...` | Sends accepted scans back to review. A book with nothing else on it is removed with its scan |
| `review bulk` | Plans to accept the best candidate of every scan scoring at least `--min` (0.75); `--apply` accepts them |
| `review rematch` | A local model's second opinion on each card in review; accepts those it and the matcher agree on. `--dry-run` changes nothing. Needs `BOOKSTORE_OLLAMA_URL` |
| `review sheet` | Writes every card in review as JSON lines for an outside reviewer. `--out FILE` |
| `review verdicts FILE --reviewer NAME` | Checks that reviewer's verdicts; `--apply` writes them |

`review rematch` is the odd one out: it writes unless you say `--dry-run`.

## The market

| Command | What it does |
| --- | --- |
| `market collect` | Asks the market sources for prices, keeps them and values every book: `--book`, `--limit`, `--refresh`, `--deeper`. It can be stopped and started again |
| `market value` | Values every book again from the prices already kept, with no network |
| `market show BOOK_ID` | One book's estimate, how it was reached and its latest prices |
| `market summary` | What the catalog is worth and the books worth most. `--top` (20) |
| `market rare` | Books that read rare or scarce, with the signs behind each: `--level`, `--limit` (30) |

All but `market value` take `--json`. [market-value.md](market-value.md) has the sources and the method.

## Reports

| Command | What it does |
| --- | --- |
| `report summary` | Stock, value, sales, intake and gaps in the catalog at a glance |
| `report by DIMENSION` | Titles, stock, value and sales by `subject`, `author`, `location`, `condition`, `decade`, `binding`, `publisher` or `source`. `--limit` (25) |
| `report sales` | Units, revenue and margin per `--period`: `day`, `week`, `month` or `year` |
| `report aging` | How long stock has been on the shelf; `--slow 365` lists the copies older than that many days |

Each takes `--json`.

## Sales channels

Setting each channel up is in [sales-channels.md](sales-channels.md).

| Command | What it does |
| --- | --- |
| `channels status` | Each channel: on or off, the settings it still needs, its listings and last errors. `--json` |
| `channels sync CHANNEL` | Lists, updates or ends its listings now; `--sku` for only some copies. `--purge` (Biblio) replaces the whole inventory there |
| `channels reconcile [CHANNEL]` | Fixes drift both ways; every channel that is on when none is named. The worker does this every 15 minutes |
| `channels poll CHANNEL` | Brings in new `ebay` or `abebooks` orders now. The worker does this every 5 minutes |
| `channels feed uiee` or `channels feed tsv` | Every copy that may be listed, as a file for any other marketplace, on standard output |
| `channels import-order biblio` | Enters an order from Biblio's email. `--order-id` and `--sku` are required; entering the same order again changes nothing |

`sync`, `reconcile` and `poll` talk to the live marketplace.

```bash
bookstore channels feed uiee > listings.txt
bookstore channels import-order biblio --order-id 12345 --sku 000012-01=18.50 --shipping 4.00
```

## Inside the books, Ask and AI

[book-text.md](book-text.md), [ai-and-graph.md](ai-and-graph.md) and [openlibrary-mirror.md](openlibrary-mirror.md) explain these.

| Command | What it does | Needs |
| --- | --- | --- |
| `text import PATH` | Attaches a book's pages from ocrmd: `--book`, `--isbn` or `--create`; `--doc` finds a document by its ocrmd name | |
| `text show BOOK_ID`, `text read BOOK_ID` | Its chapters; a run of its pages (at most 20) by `--chapter`, or `--start` and `--end` | |
| `text search WORDS` | Finds pages inside the books. `--book`, `--meaning`, `--limit` (20) | Ollama for `--meaning` |
| `text remove BOOK_ID DOCUMENT` | Detaches a scanned document | |
| `ask QUESTION` | Answers from the catalog and cites the books. `--json` | Ollama |
| `embed` | Prepares books and pages for search by meaning: `--force`, `--limit`, `--no-pages` | Ollama |
| `enrich` | Fills gaps in the books and ranks each card's likely editions: `--cards-only`, `--limit` | The mirror |
| `covers fetch FOLDER` | Downloads front covers; point `BOOKSTORE_COVERS` at the folder | |
| `mirror build DUMPS` | Builds the local Open Library from its dumps: allow an hour or two | The dumps |
| `mirror info`, `mirror search TITLE`, `mirror isbn ISBN` | What it holds; look things up in it | The mirror |
| `graph export OUT`, `graph sync-shop`, `graph schema`, `graph embed` | The Neo4j graph: write its files, refresh the shop's part, make its indexes, embed works | `export`: the mirror. `sync-shop` and `schema`: Neo4j. `embed`: all three |

Ollama is `BOOKSTORE_OLLAMA_URL`, the mirror `BOOKSTORE_OPENLIBRARY_MIRROR` and Neo4j `BOOKSTORE_NEO4J_URI`.

## Accounts and keys

| Command | What it does |
| --- | --- |
| `staff add EMAIL` | Makes a staff account and prints its first password once: `--role` (`Owner`, `Manager`, `Clerk`, `Cataloguer`; `Clerk` if you leave it out), `--name` |
| `staff list` | Every staff account, its roles and whether it is active |
| `staff disable EMAIL` | Stops it signing in; its history stays |
| `apikey issue EMAIL NAME` | Makes a key that acts as that account, and prints it once |
| `apikey list` | Every key, whose it is and when it was last used |
| `apikey revoke PREFIX` | Stops a key at once. The prefix is the 8 characters after `bk_` in `apikey list` |

On an account that exists, `staff add --role` **adds** the role and keeps the ones it had, and it does not turn a disabled account back on. Take a role away or re-enable an account in the back office at `/admin/`.

## Setup and the server

| Command | What it does |
| --- | --- |
| `init` | Creates or upgrades the database, then prints what to do next |
| `serve` | The web app and API on `127.0.0.1:8040`: `--host`, `--port`, `--reload` for development |
| `seed` | Fills an empty database with a small made-up shop: `--books` for fewer. `--force` adds the books a catalog lacks: never use it on the real one |
| `import_sqlite FILE` | Moves a 0.1 shop's database into this one, once. `--dry-run` checks it all and rolls back; `--replace` **empties every shop table first** ([runbook](migrating-from-sqlite.md)) |

Deploys, backups and restores are scripts, not commands: see [operations.md](operations.md).
