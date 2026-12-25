-- What the copy must match: the local shop's counts, taken with the dump (deploy.sh, host-up.sh).
select 'books=' || count(*) from books;
select 'cards=' || count(*) from scans;
select 'in_review=' || count(*) from scans where status = 'review';
select 'copies=' || count(*) from copies;
select 'orders=' || count(*) from orders;
select 'pages=' || count(*) from book_pages;
select 'editions=' || count(*) from book_editions;
select 'quotes=' || count(*) from market_quotes;
select 'events=' || count(*) from events;
select 'users=' || count(*) from users;
