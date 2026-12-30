# Operating the ChurchOS backend

## Security model

| Rule | Where |
|---|---|
| Every route needs a verified Firebase token, except health, the character list and the access-request form | `tests/test_api.py::test_every_route_is_protected_unless_listed` |
| A new account is a `Member` with no ministry access until an administrator raises it | `app/auth.py` |
| Nobody can change a person at or above their own level, or grant their own level | `test_role_rules` |
| Prayers are private to their author by default, including from administrators in the app | `test_private_prayers_stay_private` |
| Activation tokens are stored hashed, expire after 7 days, work once, and only for the approved, verified email | `test_activation_needs_the_right_person_and_a_live_token` |
| Production refuses SQLite and wildcard origins | `test_production_refuses_unsafe_settings` |

EXOUSIA roles are software permissions. They are not a measure of anyone's standing before God.

## Not ready for real church data

- **One church only.** There is no tenant separation. Do not put two churches on one database.
- **No rate limiting.** Add it at the host or gateway before the access-request form is public.
- **No account deletion or export, retention schedule or privacy notice.** Prayer requests can reveal
  religion and health, which are special-category data under GDPR Article 9.
- Someone with direct database access can read private prayers. They are not encrypted per person.

## First deployment

1. Create a PostgreSQL database and a Firebase project (Email/Password sign-in).
2. Set the variables in `.env.example`. Use `ENVIRONMENT=staging`.
3. Start with `./start.sh`, which migrates and then serves.
4. Put your own Firebase UID in `BOOTSTRAP_ADMIN_UIDS`, sign in once, then clear it.

If an older ChurchOS database is found, back it up and stop. Migration `0001` creates tables and does not
upgrade the July 2025 layout. It fails, without changing data, when those tables already exist.

## Backup and rollback

`pg_dump -Fc` and `pg_restore` were rehearsed on 30 December 2026 with a local PostgreSQL 16 database.
To roll back the code, redeploy the previous commit. `main` was `89e642357d6818845de392ecb160db3ec17df131`.
