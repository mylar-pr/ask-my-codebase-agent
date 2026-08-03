"""Repo cloning, chunking, embedding, and retrieval."""
import os
import re
import shutil
import subprocess
import tempfile
import uuid

import numpy as np
from sentence_transformers import SentenceTransformer

CODE_EXTENSIONS = {
    ".py", ".js", ".jsx", ".ts", ".tsx", ".go", ".java", ".rb", ".rs",
    ".c", ".h", ".cpp", ".hpp", ".cc", ".cs", ".php", ".swift", ".kt",
    ".scala", ".sh", ".md", ".yaml", ".yml", ".json", ".toml", ".sql",
    ".html", ".css", ".vue", ".svelte",
}

SKIP_DIRS = {
    ".git", "node_modules", "venv", ".venv", "__pycache__", "dist",
    "build", ".next", "target", "vendor", ".idea", ".vscode", "coverage",
}

MAX_FILE_BYTES = 400_000
CHUNK_LINES = 100
CHUNK_OVERLAP = 20

_embedder = None


def get_embedder():
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer("all-MiniLM-L6-v2")
    return _embedder


def clone_repo(repo_url: str) -> str:
    dest = tempfile.mkdtemp(prefix="amcbagent-")
    result = subprocess.run(
        ["git", "clone", "--depth", "1", repo_url, dest],
        capture_output=True, text=True, timeout=120,
    )
    if result.returncode != 0:
        shutil.rmtree(dest, ignore_errors=True)
        raise RuntimeError(f"git clone failed: {result.stderr.strip()}")
    return dest


def iter_source_files(repo_dir: str):
    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fname in files:
            ext = os.path.splitext(fname)[1].lower()
            if ext not in CODE_EXTENSIONS:
                continue
            path = os.path.join(root, fname)
            try:
                if os.path.getsize(path) > MAX_FILE_BYTES:
                    continue
            except OSError:
                continue
            yield path


def chunk_file(path: str, repo_dir: str):
    rel_path = os.path.relpath(path, repo_dir)
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except OSError:
        return []

    if not lines:
        return []

    chunks = []
    start = 0
    n = len(lines)
    while start < n:
        end = min(start + CHUNK_LINES, n)
        text = "".join(lines[start:end])
        if text.strip():
            chunks.append({
                "file": rel_path,
                "start_line": start + 1,
                "end_line": end,
                "text": text,
            })
        if end == n:
            break
        start = end - CHUNK_OVERLAP
    return chunks


def build_index(repo_url: str) -> dict:
    repo_dir = clone_repo(repo_url)
    all_chunks = []
    for path in iter_source_files(repo_dir):
        all_chunks.extend(chunk_file(path, repo_dir))

    if not all_chunks:
        raise RuntimeError("No indexable source files found in repo")

    embedder = get_embedder()
    texts = [f"# {c['file']}\n{c['text']}" for c in all_chunks]
    embeddings = embedder.encode(texts, batch_size=32, show_progress_bar=False, normalize_embeddings=True)

    session_id = str(uuid.uuid4())
    return {
        "session_id": session_id,
        "repo_dir": repo_dir,
        "repo_url": repo_url,
        "chunks": all_chunks,
        "embeddings": np.asarray(embeddings, dtype=np.float32),
        "num_files": len({c["file"] for c in all_chunks}),
        "num_chunks": len(all_chunks),
    }


def retrieve(session: dict, query: str, top_k: int = 6):
    embedder = get_embedder()
    q_emb = embedder.encode([query], normalize_embeddings=True)[0]
    sims = session["embeddings"] @ q_emb
    top_idx = np.argsort(-sims)[:top_k]
    results = []
    for idx in top_idx:
        chunk = session["chunks"][idx]
        results.append({**chunk, "score": float(sims[idx])})
    return results


def cleanup_session(session: dict):
    shutil.rmtree(session["repo_dir"], ignore_errors=True)
