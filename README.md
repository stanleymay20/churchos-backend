# ChurchOS backend

FastAPI service for ChurchOS ministry tools. The immersive and learning areas run in the
[frontend](https://github.com/stanleymay20/churchos-frontend) and do not need this server.

```sh
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
alembic upgrade head
uvicorn app.main:app --reload
pytest && ruff check .
```

- `GET /health/live` answers when the process is running.
- `GET /health/ready` answers 200 only when the database is migrated and sign-in is configured.
- `docs/openapi.json` is the API contract. Sign-in, roles and deployment are in `docs/OPERATIONS.md`.
