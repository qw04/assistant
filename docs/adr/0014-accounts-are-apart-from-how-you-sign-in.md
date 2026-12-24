# Accounts are kept apart from how you sign in

This replaces the single API token of ADR 0004. An **Account** has an id, an email address and a name, in the `accounts` schema that only `libs/accounts` touches. Every other schema keeps using the id alone, as `user_id`, and never learns an email address. How someone signs in is a record of its own that points at the account. The only way so far is Google, linked by Google's permanent id for the person, because an email address can change.

There is no sign-up. The command `python -m gateway.let_in <email>` makes the account, and the first sign-in with that address, confirmed by Google, links it. Anyone else is turned away and nothing about them is kept. The first account gets the id in `OWNER_USER_ID`, so everything saved before is its own without moving a row.

The gateway does the whole exchange with Google and keeps none of Google's tokens. The browser gets a random id in a cookie that scripts can't read, and the database holds its hash. A sign-in ends when it hasn't been used for 30 days, or when its row is deleted. A change made with the cookie must carry the app's own address as its `Origin`.

## When the API token goes

`API_TOKEN` keeps working, as the first account, until the app has a sign-in page. The ticket that adds the page, [#51](https://github.com/qw04/assistant/issues/51), removes the token, and ADR 0004 with it.

## Considered Options

- **Signed tokens (JWTs) in the browser instead of rows**: no lookup on each request, but a sign-in couldn't be ended before it ran out, or listed.
- **Google's id as the account's id**: one table fewer, but a second way to sign in would mean moving everyone's data.
- **A sign-in service such as Cognito or Auth0**: less code of our own, but one more company that holds email addresses, and one more thing to run and pay for.

## Consequences

- Each request with a cookie reads its sign-in, and writes to it at most once a minute.
- Attempts to sign in are counted in the gateway's memory by network address, so that nothing about anyone is kept. Several copies of the gateway each count for themselves, and behind a load balancer the gateway has to be told the real address (`docs/deploy/aws.md`).
- The planner service reads the ids of all accounts before each round of work, so a new account needs no restart. It also works for `OWNER_USER_ID`, who may have no account while `API_TOKEN` works; #51 removes that too.
