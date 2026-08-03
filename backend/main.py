import os

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

import rag
from minimax_client import answer_question

app = FastAPI(title="Ask My Codebase Agent")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory session store: session_id -> {repo_dir, repo_url, chunks, embeddings, ...}
SESSIONS: dict = {}


class IndexRequest(BaseModel):
    repo_url: str


class AskRequest(BaseModel):
    session_id: str
    question: str


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/index")
def index_repo(req: IndexRequest):
    if not req.repo_url.startswith(("https://github.com/", "http://github.com/", "git@github.com:")):
        raise HTTPException(400, "Only public GitHub repo URLs are supported")

    try:
        session = rag.build_index(req.repo_url)
    except RuntimeError as e:
        raise HTTPException(400, str(e))

    SESSIONS[session["session_id"]] = session
    return {
        "session_id": session["session_id"],
        "repo_url": session["repo_url"],
        "num_files": session["num_files"],
        "num_chunks": session["num_chunks"],
    }


@app.post("/ask")
def ask(req: AskRequest):
    session = SESSIONS.get(req.session_id)
    if not session:
        raise HTTPException(404, "Unknown session_id — index a repo first via /index")

    retrieved = rag.retrieve(session, req.question, top_k=6)

    if not os.environ.get("MINIMAX_API_KEY"):
        raise HTTPException(500, "MINIMAX_API_KEY is not configured on the server")

    result = answer_question(req.question, retrieved, session["repo_dir"])

    return {
        "answer": result["answer"],
        "sources": [
            {"file": c["file"], "start_line": c["start_line"], "end_line": c["end_line"], "score": c["score"]}
            for c in retrieved
        ],
        "tool_trace": result["tool_trace"],
    }


@app.delete("/session/{session_id}")
def delete_session(session_id: str):
    session = SESSIONS.pop(session_id, None)
    if not session:
        raise HTTPException(404, "Unknown session_id")
    rag.cleanup_session(session)
    return {"status": "deleted"}
