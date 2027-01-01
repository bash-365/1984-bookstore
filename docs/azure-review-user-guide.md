# Azure review frontend guide

> A screenshot-led walkthrough of the 1984 Bookstore frontend on the temporary Azure review deployment.

## Scope

This guide is for the live review copy at `https://bash365-bookstore-dev.westus2.cloudapp.azure.com`.

The screenshots were captured from the review site on 31 December 2026, running application version `0.1.0` at commit `9578f49`.

The guide covers the public storefront, catalog browsing, book details, inventory-card images, inside-book search, Ask, accounts, the closed checkout, and the entry points for the staff workbench and admin.

## Before you start

Open the site in a browser and enter the shared review-gate credentials when prompted.

The gate username is `review`; get its password from the deploy output or from `/srv/1984-bookstore/gate-password` on the VM.

The gate protects the site before the application sees the request, so it is separate from a customer or staff account.

Do not put the review password, a staff password, an API key, or customer information in screenshots or notes.

The review copy has no Stripe or marketplace credentials, no mail server, and no Ollama service, so checkout, outbound email, marketplace listings, and AI-backed answers are intentionally limited.

## Quick route map

| Route | Purpose |
| --- | --- |
| `/` | Storefront home, catalog count, collections, sections, and search |
| `/books/` | Browse the catalog with sorting and facets |
| `/search/?q=shakespeare` | Search by title, author, ISBN, or filters |
| `/collections/1/inventory-cards-1978-1984/` | Browse the inventory-card collection |
| `/books/1760/1876/` | A book detail page with edition and inventory-card evidence |
| `/library/inside/?q=love` | Search scanned book text and read short snippets |
| `/ask/` | Ask a question of the catalog and scanned pages |
| `/accounts/login/` | Customer and staff sign-in |
| `/accounts/signup/` | Customer sign-up |
| `/cart/` | Cart state; checkout is closed on this review copy |
| `/staff/` | Staff workbench; requires a staff account |
| `/staff/till/` | Staff till; requires a staff account |
| `/admin/` | Django back office; requires a staff account and MFA when enabled |

## 1. Enter the review site

1. Visit `https://bash365-bookstore-dev.westus2.cloudapp.azure.com`.
2. Enter the shared gate username `review` and the password supplied by the operator.
3. You should land on the storefront home page.

![Storefront home page](assets/azure-review/home.png)

The home page shows the 3,381-book catalog count, the main search box, the inventory-card collection, and the shop sections.

The header links take you to Books, Inside the books, Ask, and Sign in.

## 2. Browse the catalog

Select **Books** or visit `/books/`.

Use **Sort by** and **Order** to change the list, then select **Sort**.

Use the right-hand facets to narrow by stock status, rarity, section, subject, author, publisher, decade, binding, or collection.

![Catalog browse page](assets/azure-review/books.png)

The cards show the cover when one exists, title, author, publication details, and whether a copy is currently in stock.

## 3. Search the catalog

Enter a term in either the header search box or the search box on the home page.

For a repeatable review, use `shakespeare` and visit `/search/?q=shakespeare`.

Search results show the active query, result count, sort controls, book cards, and facets that describe the result set.

![Catalog search results](assets/azure-review/search.png)

The search accepts normal words and the documented filters, such as `author:austen`, `year:1900-1950`, `tag:signed`, `in:Fiction`, and `isbn:9780141439518`.

## 4. Open a collection, section, author, or subject

Click a collection on the home page, a section chip, an author name, or a subject chip.

The collection used in this review is `/collections/1/inventory-cards-1978-1984/`.

![Inventory-card collection](assets/azure-review/collection.png)

These pages use the same book-card layout as the main catalog, but the heading explains why the books are grouped.

## 5. Read a book detail page

Open a card such as `1876` or visit `/books/1760/1876/`.

Review the cover, title, author links, publisher, publication year, binding, probable edition, section, subjects, description, and inventory-card evidence.

![Book detail page](assets/azure-review/book.png)

If a copy is in stock, the page shows its buyer-facing condition and price and offers **Add to cart** when checkout is enabled.

If no copy is in stock, the page shows **Notify me**; entering an address starts the want-list confirmation flow.

The inventory card is the shop's own evidence and is distinct from the public description supplied by a metadata provider.

## 6. Search inside scanned books

Select **Inside the books** or visit `/library/inside/?q=love`.

Enter a word or short phrase, then select **Search**.

![Search inside the books](assets/azure-review/inside.png)

Results are grouped by book and show short snippets around the matching text with page and chapter labels.

The review site deliberately shows snippets rather than whole scanned pages; the page also explains the copyright and rate-limit boundaries.

## 7. Try Ask

Select **Ask** or visit `/ask/`.

Enter a question about the catalog, then select **Ask**.

![Ask page](assets/azure-review/ask.png)

On the Azure review copy, no Ollama or Anthropic key is configured, so the page is useful for reviewing the interface but an answer is expected to report that the answering service is unavailable.

Do not add a production model key just for this review; production AI configuration belongs in the operations runbook and server secret store.

## 8. Customer accounts

Select **Sign in** or visit `/accounts/login/`.

![Sign-in page](assets/azure-review/login.png)

Select **sign up first** or visit `/accounts/signup/` to create a customer account.

![Sign-up page](assets/azure-review/signup.png)

Customer sign-up requires an email address and a password of at least 12 characters, followed by email confirmation before the first sign-in.

The review copy writes mail to the application log instead of sending it, so an operator must retrieve the confirmation link from the app logs if a customer-account test is needed.

After sign-in, `/account/` contains the customer's orders, want list, email-address settings, password settings, and two-factor settings.

Staff accounts are different: the owner creates them with `bookstore staff add EMAIL --role Clerk` or another role, and staff sign in through the same `/accounts/login/` page.

## 9. Check the cart and checkout boundary

Visit `/cart/` directly, even though the cart link is hidden while checkout is closed.

![Closed review checkout](assets/azure-review/cart.png)

The review copy has no Stripe keys, so it correctly says that checkout is not open and does not expose **Add to cart** actions on book pages.

This is an expected review limitation, not a frontend error.

## 10. Staff workbench, till, and admin

Visit `/staff/`, `/staff/till/`, or `/admin/` after creating or receiving a staff account.

![Staff sign-in entry point](assets/azure-review/staff-login.png)

The staff workbench has Search, Browse, Ask, Scan, Review, Stock, Insights, and Till sections.

Use Search and Browse to find catalog records, Scan to intake an ISBN or barcode photo, Review to resolve uncertain matches, Stock to inspect copies and shelves, Insights to inspect reports, and Till to ring up a sale.

The till supports SKU or ISBN lookup, discounts, cash or recorded payment, sale completion, cancellation, and returns for roles that have refund permission.

The admin is the back office for settings and records, including shipping rates and account administration.

When `BOOKSTORE_STAFF_MFA` is enabled, staff must configure an authenticator at `/accounts/2fa/` before the workbench, till, admin, or session-based API opens.

For a temporary review environment, disabling staff MFA is a global configuration change, not a per-user option; see [storefront.md](storefront.md#accounts-and-staff-two-factor) before changing it.

## 11. What to record during review

Record the route, the action taken, the expected result, the observed result, and a screenshot filename.

Useful checks are catalog search, facets, a collection page, a book detail page, inventory-card rendering, inside-book snippets, Ask's unavailable-service response, customer sign-in, customer sign-up, closed checkout, staff login, and the staff workbench after MFA.

Do not record passwords, API keys, recovery codes, full customer addresses, or private staff notes.

## Limitations of this Azure copy

The review copy is a temporary data copy, not production; changes made through the UI are not a durable source of truth.

There are no backups for this deployment, and `infra/azure/deploy.sh --data` replaces the review data after backing it up on the VM.

Stripe checkout and marketplace listings are disabled because their credentials are absent.

Mail is written to logs, not delivered to customers.

Ask, semantic search, and related-book features that depend on Ollama are unavailable.

The deployment and teardown procedures remain in [azure-review.md](azure-review.md); the production account and server sequence remains in [operations.md](operations.md).
