# authService4ever

**Author** · [Javid Shamsi](https://github.com/javidsun)

A FastAPI authentication service backed by PostgreSQL. It issues signed access and refresh tokens. Clients can revoke a single refresh token or revoke all refresh tokens for an account in one database update.

## Session lifecycle

Login issues a token pair. On refresh, the service checks the stored token ID, marks the old refresh token revoked and stores a replacement in the same commit. A subsequent request with the old token is rejected. Logout prevents future refreshes. Previously issued access tokens can remain valid until expiry.

The default signing algorithm is RS256. The JWKS endpoint returns an RSA public key in a custom PEM field. Clients expecting standard RSA modulus and exponent fields need an adapter.

**Development only.** Email verification and password reset requests return a development token in the response for an existing account. No email is sent. Keep the service local until these flows use private delivery and the development response is removed.

## HTTP endpoints

Use the indicated token as a bearer credential in the Authorization header. Interactive request schemas are available at `/docs`.

| Method | Path | Purpose | Bearer token |
| --- | --- | --- | --- |
| GET | /healthz | Application health | None |
| POST | /auth/register | Create an account | None |
| POST | /auth/login | Issue a token pair | None |
| GET | /auth/me | Read the current user | Access |
| POST | /auth/refresh | Rotate the refresh token | Refresh |
| POST | /auth/logout | Revoke one refresh token | Refresh |
| POST | /auth/logout-all | Revoke all refresh tokens for this account | Access |
| POST | /auth/change-password | Change the current password | Access |
| POST | /auth/verify-email/request | Request a verification token | None |
| POST | /auth/verify-email/confirm | Confirm verification with the request body | None |
| POST | /auth/reset-password/request | Request a password reset token | None |
| POST | /auth/reset-password/confirm | Submit the token and new password | None |
| GET | /auth/.well-known/jwks.json | Read public signing key metadata | None |

## Architecture

- `app/main.py` mounts the auth router and configures CORS. `app/routers/auth.py` handles HTTP requests and delegates to `app/services/auth_service.py`.
- `app/tokens.py` signs and verifies tokens. The service uses repositories in `app/repositories/` for persistence and SQLAlchemy models in `app/models.py`.
- `migrations/versions/` contains the Alembic revisions. Docker Compose runs PostgreSQL 16 only. Run FastAPI on the host.

## Local setup

Use Python 3.12, Docker Compose, OpenSSL and a fresh checkout. Run these commands from the repository root in a POSIX shell. Never reuse historical configuration or signing keys. Rotate all credentials previously committed, including database credentials and the signing pair, before use.

```sh
umask 077
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt 'bcrypt==4.0.1'
cp -n .env.example .env
mkdir -p .local-keys
test ! -e .local-keys/private.pem && test ! -e .local-keys/public.pem &&
  openssl genpkey -algorithm RSA -pkeyopt rsa_keygen_bits:3072 -out .local-keys/private.pem &&
  openssl pkey -in .local-keys/private.pem -pubout -out .local-keys/public.pem
```

Set `DB_URL` in the ignored `.env` for a new local database. Set `CORS_ORIGINS` to an explicit comma-separated list. Keep the key paths relative to the project root. The application loads both keys on startup.

Compose runs only the database. Supply a fresh database password through the shell, matching the credential configured privately in `DB_URL`. Do not add `POSTGRES_PASSWORD` to the application settings file. Use a fresh project volume. Changing an environment setting alone does not rotate a password in an existing database.

The following Bash commands use a local override to restrict PostgreSQL to loopback. Use Docker Compose 2.24.4 or newer for `!override`. Check that the port is free before starting.

```bash
read -rs -p "Local database password: " POSTGRES_PASSWORD
export POSTGRES_PASSWORD
docker compose -p auth-local -f docker-compose.yml -f - up -d --wait db <<'YAML'
services:
  db:
    ports: !override
      - "127.0.0.1:5432:5432"
YAML
unset POSTGRES_PASSWORD
```

### Database initialization

The initial and final migrations both create `users` and `refresh_tokens`. A full upgrade from the base revision can therefore fail. The following workaround is for a **new, empty, disposable database only**. It skips the initial schema and applies the full schema revision. Never stamp an existing database this way. The snippet overrides Alembic's separate connection setting in memory without printing it.

```sh
python - <<'PY'
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
from app.config import get_settings

url = get_settings().DB_URL
if inspect(create_engine(url)).get_table_names():
    raise SystemExit("Expected an empty local database")
cfg = Config("alembic.ini")
cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
command.stamp(cfg, "3652e118aabb")
command.upgrade(cfg, "head")
PY
TZ=UTC uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open [local API docs](http://127.0.0.1:8000/docs). Keep credentials, private keys, authorization headers and development token responses out of logs, screenshots and commits.

## Tests and known limits

The token code converts naive UTC datetimes to timestamps using the process time zone. On a CET host, newly issued access tokens can already appear expired. Run the server and tests in UTC. This is a runtime workaround, not a code fix.

```sh
python -m pip install -r requirements-test.txt
TZ=UTC python -m pytest -q --tb=no --show-capture=no
```

The tests cover registration and login, refresh rotation and reuse rejection, logout across two sessions, and verification of an access token against the published public key. They create a temporary SQLite database from model metadata and generate disposable keys. They do not exercise PostgreSQL or Alembic. GitHub Actions uses the same test suite.

## Copyright

Copyright © 2026 [Javid Shamsi](https://github.com/javidsun). All rights reserved.
