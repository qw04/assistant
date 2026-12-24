# Single-user API with one bearer token, for now

The API serves one owner. Every request must carry `Authorization: Bearer <API_TOKEN>`, compared in constant time; the token comes from an environment variable (Secrets Manager on AWS). Data is still keyed by `user_id`, so adding real accounts later changes how a request finds its user, not the tables. Real authentication must replace this before the API is shared with anyone else.

Accounts now exist beside the token, and ADR 0014 says when it goes.
