"""Thin wrapper around MiniMax's OpenAI-compatible chat completions API,
with a manual tool-calling loop for grep/read_file against a cloned repo."""
import json
import os
import re

from openai import OpenAI

from tools import TOOL_SCHEMAS, execute_tool_call

# MiniMax M2.x models always emit a <think>...</think> block and it cannot be
# disabled (per MiniMax docs); strip it before returning the answer to users.
_THINK_RE = re.compile(r"<think>.*?</think>\s*", re.DOTALL)


def _strip_thinking(text: str) -> str:
    return _THINK_RE.sub("", text or "").strip()

MINIMAX_BASE_URL = os.environ.get("MINIMAX_BASE_URL", "https://api.minimax.io/v1")
MINIMAX_MODEL = os.environ.get("MINIMAX_MODEL", "MiniMax-M2.7")
MAX_TOOL_ROUNDS = 4

SYSTEM_PROMPT = """You are a codebase Q&A agent. You are given retrieved code chunks \
relevant to the user's question, plus tools to grep the repository and read specific \
files when the retrieved context isn't enough (e.g. to see a full function, follow an \
import, or check something not surfaced by retrieval).

Rules:
- Ground every claim in the actual code you were shown or fetched via tools.
- Always cite sources as `path:start_line-end_line` inline or in a "Sources" section.
- If you can't find an answer in the repo, say so plainly instead of guessing.
- Be concise and technical.
"""


def _client() -> OpenAI:
    api_key = os.environ.get("MINIMAX_API_KEY")
    if not api_key:
        raise RuntimeError("MINIMAX_API_KEY is not set (check your .env file)")
    return OpenAI(api_key=api_key, base_url=MINIMAX_BASE_URL)


def _build_context_block(chunks: list) -> str:
    parts = []
    for c in chunks:
        parts.append(f"### {c['file']}:{c['start_line']}-{c['end_line']} (score={c['score']:.3f})\n```\n{c['text']}\n```")
    return "\n\n".join(parts)


def answer_question(question: str, retrieved_chunks: list, repo_dir: str) -> dict:
    client = _client()

    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                f"Question: {question}\n\n"
                f"Retrieved code context:\n{_build_context_block(retrieved_chunks)}\n\n"
                "Use the tools if you need more context (e.g. to see more of a file, "
                "or to find other usages). Otherwise answer directly, citing sources."
            ),
        },
    ]

    tool_trace = []

    for _ in range(MAX_TOOL_ROUNDS):
        response = client.chat.completions.create(
            model=MINIMAX_MODEL,
            messages=messages,
            tools=TOOL_SCHEMAS,
            tool_choice="auto",
            temperature=0.2,
        )
        choice = response.choices[0]
        msg = choice.message

        if not msg.tool_calls:
            return {
                "answer": _strip_thinking(msg.content),
                "tool_trace": tool_trace,
            }

        messages.append({
            "role": "assistant",
            "content": msg.content or "",
            "tool_calls": [tc.model_dump() for tc in msg.tool_calls],
        })

        for tc in msg.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = execute_tool_call(repo_dir, tc.function.name, args)
            tool_trace.append({"tool": tc.function.name, "args": args, "result": result[:2000]})
            messages.append({
                "role": "tool",
                "tool_call_id": tc.id,
                "content": result,
            })

    # Ran out of tool rounds; force a final answer without tools.
    final = client.chat.completions.create(
        model=MINIMAX_MODEL,
        messages=messages + [{"role": "user", "content": "Please give your final answer now, citing sources."}],
        temperature=0.2,
    )
    return {
        "answer": _strip_thinking(final.choices[0].message.content),
        "tool_trace": tool_trace,
    }
