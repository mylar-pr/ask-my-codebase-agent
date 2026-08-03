# Ask My Codebase Agent

Point this at any public GitHub repo and ask natural-language questions about the
code. It's a working RAG + tool-calling agent: the repo gets shallow-cloned and
chunked, chunks are embedded locally and retrieved by similarity, and the LLM can
additionally grep the repo or read specific files when retrieval alone isn't enough
— then it answers with inline file:line citations.

**Who'd use it:** Engineers onboarding onto an unfamiliar codebase, or FDEs doing
rapid discovery on a customer's repo during an engagement, without needing to
manually read through the whole thing first.

## How it works

1. **Index** — `POST /index {repo_url}` shallow-clones the repo to a temp dir, walks
   source files (skipping `node_modules`, `.git`, build output, etc.), and splits
   each file into overlapping ~100-line chunks. Chunks are embedded with a local
   `sentence-transformers` model (`all-MiniLM-L6-v2` — no paid embeddings API
   needed) and held in an in-memory vector store (cosine similarity over numpy
   arrays) for the session.
2. **Ask** — `POST /ask {session_id, question}` retrieves the top-k most similar
   chunks, then hands them to the LLM along with two tools:
   - `grep_repo(pattern, path_glob)` — regex search across the cloned repo
   - `read_file(path, start_line, end_line)` — read a specific file/range
   The model can call these tools (e.g. to see a full function, follow an import,
   or find other usages) before producing a final answer with source citations.

## Tech stack

- **Backend:** FastAPI, `sentence-transformers` for local embeddings, numpy for
  similarity search, MiniMax API (OpenAI-compatible) for answer generation with
  function calling.
- **Frontend:** React + Vite. Repo URL input → index → chat-style Q&A.
- **LLM:** [MiniMax](https://platform.minimax.io) `MiniMax-M2.7` via its
  OpenAI-compatible endpoint (`https://api.minimax.io/v1`).
- **Docker:** separate images for backend and frontend, plus a `docker-compose.yml`.

## Setup

### Backend

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env
# edit .env and set MINIMAX_API_KEY=<your key>
# get a key at https://platform.minimax.io

uvicorn main:app --reload --port 8000
```

The first request will download the `all-MiniLM-L6-v2` embedding model (~90MB),
so indexing a repo for the first time takes a little longer.

### Frontend

```bash
cd frontend
npm install
npm run dev   # http://localhost:5173
```

If the backend isn't on `http://localhost:8000`, copy `frontend/.env.example` to
`frontend/.env` and set `VITE_API_BASE_URL`.

### Docker

```bash
# put your key in backend/.env first (see above)
docker compose up --build
```

## Environment variables

| Var | Where | Default | Purpose |
|---|---|---|---|
| `MINIMAX_API_KEY` | `backend/.env` | *(required)* | MiniMax API key — **never commit this** |
| `MINIMAX_BASE_URL` | `backend/.env` | `https://api.minimax.io/v1` | MiniMax OpenAI-compatible endpoint |
| `MINIMAX_MODEL` | `backend/.env` | `MiniMax-M2.7` | Chat model used for answer generation |
| `VITE_API_BASE_URL` | `frontend/.env` | `http://localhost:8000` | Where the frontend finds the backend |

`.env` files are git-ignored; `.env.example` files show the shape without real
secrets.

## Status

Working end-to-end against real public repos (verified locally with
[`karpathy/micrograd`](https://github.com/karpathy/micrograd) — correct,
source-cited answers about its autograd engine, including questions that require
the agent to grep and read files beyond what retrieval alone surfaced).

Not yet deployed anywhere — no live demo link. Deploying (e.g. to Fly.io / Cloud
Run + Vercel) is a manual follow-up.

**Demo GIF/video:** _TODO — add a short recording of indexing a repo and asking a
question here._

### Known rough edges

- In-memory vector store means indexed repos don't survive a backend restart, and
  memory grows with each indexed repo (no eviction). Fine for a demo, not for
  production multi-tenant use.
- Chunking is fixed-size by line count, not AST-aware — it doesn't align chunk
  boundaries to function/class definitions.
- The frontend Docker image bakes `VITE_API_BASE_URL` in at build time (standard
  Vite behavior for static builds); pointing a built frontend image at a different
  backend URL requires rebuilding it.
