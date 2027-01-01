# 1984 Bookstore review: simple user guide

> A plain-language guide for trying the 1984 Bookstore website on the Azure review copy.

## Before you begin

You only need a web browser and the review access details from the person who invited you.

Open the review website: <https://bash365-bookstore-dev.westus2.cloudapp.azure.com>.

If a small password box appears before the website opens, enter the review details you were given. This is the website's shared front door; it is separate from a customer sign-in.

You do not need to install anything.

## What you can try

The menu at the top of the page lets you move between the main parts of the site:

- **Home** shows the shop introduction, the search box, collections, and sections.

- **Books** shows the catalog.

- **Inside the books** searches text found in scanned books.

- **Ask** lets you try the question form.

- **Sign in** opens customer account pages.

- **Cart** shows the current shopping cart.

![The storefront home page](assets/azure-review/home.png)

## A short tour

### 1. Look at the home page

Check that the page opens and that you can see the shop name, the search box, and links to the catalog.

![The home page](assets/azure-review/home.png)

### 2. Browse the books

Select **Books** in the top menu.

Scroll through the cards. Each card may show a cover, title, author, publication details, and whether the book is available.

You can use the sorting and filter choices if you want to narrow the list.

![The books page](assets/azure-review/books.png)

### 3. Search for a book

Use the search box and enter `shakespeare`, then select **Search**.

You should see a results page with matching books and options for sorting or narrowing the results.

![Search results for a book](assets/azure-review/search.png)

### 4. Open a book

Select a book card, such as **1876**.

The book page shows the title, author, publication information, description, and any available inventory information.

![A book detail page](assets/azure-review/book.png)

Some books are not available to buy in this review copy. If that happens, seeing **Notify me** or an unavailable message is expected.

### 5. Search inside the books

Select **Inside the books**.

Enter `love` and select **Search**.

If matching text is available, the results show short passages and the book or page where the words were found.

![Search inside the books](assets/azure-review/inside.png)

### 6. Try the Ask page

Select **Ask** and enter a simple question about the books.

![The Ask page](assets/azure-review/ask.png)

The question form is available for review. On this temporary copy, the service that creates answers may be turned off, so an unavailable-service message is not necessarily a website problem.

### 7. Look at sign-in and sign-up

Select **Sign in** to see the customer sign-in page.

![The sign-in page](assets/azure-review/login.png)

You can also select the sign-up link and review the fields for creating a customer account.

![The sign-up page](assets/azure-review/signup.png)

The review copy may not send confirmation emails. If you create an account and do not receive an email, that is an expected limitation of this review environment; ask the review owner for help rather than trying the form repeatedly.

### 8. Check the cart

Open **Cart** from the menu, or use the cart link if one is shown.

![The cart page](assets/azure-review/cart.png)

Checkout is closed on this review copy, so a message saying that checkout is not open is expected.

## If you were given a staff account

If the review owner gave you staff sign-in details, use **Sign in** and then follow the link to the staff area.

The staff area is for searching the catalog, reviewing stock, scanning books, viewing reports, and using the till. Only use the actions the review owner asked you to test.

![The staff sign-in entry point](assets/azure-review/staff-login.png)

If the site asks for an authenticator code, use the code from the authenticator that was set up for your account. If you were not given one, ask the review owner; do not guess or create a new account.

## What to report

If something looks wrong, tell the review owner:

- which page you were on;

- what you clicked or typed;

- what you expected to happen;

- what happened instead; and

- a screenshot, if you can take one safely.

Please do not include passwords, authenticator codes, payment details, or private customer information in a screenshot or message.

## A quick checklist

- The home page opens.

- Books can be browsed.

- Searching for `shakespeare` shows results.

- A book page opens.

- Searching inside the books shows the search page and, where available, snippets.

- The Ask page opens.

- Sign-in and sign-up pages open.

- The cart page explains that checkout is closed.

For deployment, account administration, and other operator details, see the [full Azure review frontend guide](azure-review-user-guide.md).
