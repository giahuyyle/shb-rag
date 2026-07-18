# SHB RAG Interface Prototype

An interface-first prototype for a banking-document knowledge assistant. It includes a
Streamlit chat application and a versioned FastAPI service with Swagger UI as the initial
administration surface.

> **Demo only:** every bundled document and answer is fictional. The application performs
> no retrieval, document parsing, embedding, LLM call, or compliance analysis.

## What is included

- A deterministic chat contract with citations, document versions, clauses, and warnings.
- Four synthetic banking-document fixtures.
- Metadata-only PDF, DOCX, and TXT registration through FastAPI's `/docs` page.
- In-memory state that resets when the API or Streamlit session restarts.
- Docker Compose and direct Python development workflows.

## Run with Docker Compose

```bash
docker compose up --build
```

Then open:

- Chat interface: <http://localhost:8501>
- Admin API (Swagger): <http://localhost:8000/docs>
- API health: <http://localhost:8000/health>

Stop the services with `Ctrl+C`, followed by `docker compose down` if needed.

## Run locally

Python 3.12 or newer is required.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
cp .env.example .env
```

Run the API in one terminal:

```bash
source .venv/bin/activate
uvicorn backend.app.main:app --reload --host 0.0.0.0 --port 8000
```

Run Streamlit in another terminal:

```bash
source .venv/bin/activate
API_BASE_URL=http://localhost:8000 streamlit run frontend/app.py
```

## Admin workflow

Open <http://localhost:8000/docs>, expand `POST /api/v1/documents`, select **Try it out**,
and choose a PDF, DOCX, or TXT file up to 20 MB. The API reads the stream only to validate
its size, discards the bytes, and retains this metadata in process memory:

- safe filename, title, media type, and byte size;
- upload timestamp and generated document ID;
- `user_upload` source and `not_indexed` status.

The uploaded entry is visible from `GET /api/v1/documents` until the API restarts. No upload
directory is created and no document content is persisted.

## API example

```bash
curl -s http://localhost:8000/api/v1/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"Which version of the retail lending policy is currently effective?"}'
```

The response includes an answer, structured citations, warnings, a conversation ID, and
`"mock": true`. Passing that conversation ID in the next request preserves the identifier;
the backend does not store message history.

## Tests

```bash
pytest
```

The tests cover API contracts, deterministic answer routing, citation and warning fields,
Unicode input, metadata-only uploads, validation errors, API client failures, and rendering
helpers.

## Deferred work

Real ingestion and parsing, hybrid retrieval, embeddings, a vector store, knowledge graphs,
version/supersession analysis, an LLM, persistent storage, authentication, streaming, and a
custom admin frontend are intentionally outside this milestone.

