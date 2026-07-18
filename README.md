# SHB RAG Interface Prototype

An interface-first banking-document knowledge assistant with a Streamlit chat, a versioned
FastAPI service, and an authenticated local document administration panel.

> **Demo only:** bundled documents and chat answers are fictional. Uploaded files are stored
> locally but are not parsed, indexed, retrieved, or sent to a language model.

## What is included

- Deterministic chat responses with citations, versions, clauses, and warnings.
- A FastAPI document admin at `/admin`, protected with HTTP Basic authentication.
- Persistent PDF, DOCX, and TXT storage with SQLite-backed compliance metadata.
- Upload, search, filter, metadata editing, original-file download, and permanent deletion.
- Four synthetic read-only banking fixtures for the mock chat examples.
- Docker Compose and direct local workflows managed with `uv`.

## Configure the application

Copy the example configuration and set non-empty administrator credentials:

```bash
cp .env.example .env
```

At minimum, edit these values in `.env`:

```dotenv
ADMIN_USERNAME=admin
ADMIN_PASSWORD=choose-a-local-password
```

If either value is missing, chat and public API routes remain available, but `/admin` and
all document mutations/downloads return `503 admin_not_configured`.

## Run with Docker Compose

```bash
docker compose up --build
```

Then open:

- Chat interface: <http://localhost:8501>
- Document admin: <http://localhost:8000/admin>
- Swagger API: <http://localhost:8000/docs>
- API health: <http://localhost:8000/health>

Enter the configured admin credentials when the browser displays its Basic-auth prompt.
Uploaded files and metadata are retained under `./data`, which is bind-mounted into the API
container and excluded from Git and Docker build contexts.

Stop and remove the containers after use:

```bash
docker compose down
```

## Run locally

Python 3.12 or newer and `uv` are required.

```bash
uv sync --all-extras
cp .env.example .env
```

Export the values from `.env` with your preferred environment loader, then run the API:

```bash
uv run --env-file .env --all-extras uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

Run Streamlit in another terminal:

```bash
uv run --env-file .env --all-extras streamlit run frontend/app.py
```

The local storage default is `./data`. Set `DATA_DIR` to use another absolute or relative
directory.

## Document administration

Open <http://localhost:8000/admin> to:

- upload a PDF, DOCX, or TXT file up to 20 MB;
- search and filter uploaded and synthetic catalog records;
- edit title, category, issuer, version, effective date, regulatory status, tags, and notes;
- download the exact original file;
- permanently delete both the metadata row and local file after confirmation.

Files are streamed into a temporary location while size and SHA-256 are calculated, then
atomically moved to UUID-based names under `data/uploads`. Original filenames are retained
for display and downloads. SQLite metadata is stored at `data/documents.db`.

Synthetic fixtures are displayed separately and cannot be edited, deleted, or downloaded.
All real uploads retain the `not_indexed` ingestion status until a later RAG milestone.

## API examples

Chat remains public:

```bash
curl -s http://localhost:8000/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"Which version of the retail lending policy is currently effective?"}'
```

Document writes and content downloads require Basic authentication:

```bash
curl -u "$ADMIN_USERNAME:$ADMIN_PASSWORD" \
  -F 'file=@./example.pdf' \
  -F 'title=Example policy' \
  -F 'category=policy' \
  -F 'regulatory_status=effective' \
  http://localhost:8000/api/v1/documents
```

Public catalog metadata is available at `GET /api/v1/documents`. Authenticated mutation
routes are documented in Swagger.

## Dependency workflow

Add dependencies without manually editing `pyproject.toml`:

```bash
uv add --no-sync package-name
uv sync --all-extras
```

Commit both `pyproject.toml` and `uv.lock`.

## Tests

```bash
uv run --all-extras pytest
```

Tests cover authentication, persistent uploads, metadata CRUD, exact downloads, safe paths,
read-only fixtures, validation, chat contracts, Streamlit behavior, and admin HTML pages.

## Deferred work

Document parsing, hybrid retrieval, embeddings, vector storage, knowledge graphs, automated
supersession analysis, LLM answers, replacement/version history, recovery trash, production
identity and authorization, and streaming responses remain outside this milestone.
