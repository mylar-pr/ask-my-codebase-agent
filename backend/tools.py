"""Tool implementations the agent can call against a cloned repo: grep and file read."""
import os
import subprocess

from rag import SKIP_DIRS

TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "grep_repo",
            "description": (
                "Search the repository's file contents for a regex pattern. "
                "Use this to find where a symbol, function, class, or string is defined or used."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "pattern": {"type": "string", "description": "Regex pattern to search for (grep -E syntax)"},
                    "path_glob": {"type": "string", "description": "Optional glob to restrict search, e.g. '*.py'"},
                },
                "required": ["pattern"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a specific file (optionally a line range) from the repository.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File path relative to repo root"},
                    "start_line": {"type": "integer", "description": "1-indexed start line (optional)"},
                    "end_line": {"type": "integer", "description": "1-indexed end line, inclusive (optional)"},
                },
                "required": ["path"],
            },
        },
    },
]


def grep_repo(repo_dir: str, pattern: str, path_glob: str = None, max_results: int = 40) -> str:
    cmd = ["grep", "-rEn", "--include=" + (path_glob or "*")]
    for d in SKIP_DIRS:
        cmd.append(f"--exclude-dir={d}")
    cmd.extend([pattern, repo_dir])
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except subprocess.TimeoutExpired:
        return "grep timed out"

    lines = result.stdout.splitlines()[:max_results]
    if not lines:
        return "No matches found."
    out = [line.replace(repo_dir + os.sep, "") for line in lines]
    return "\n".join(out)


def read_file(repo_dir: str, path: str, start_line: int = None, end_line: int = None) -> str:
    abs_path = os.path.normpath(os.path.join(repo_dir, path))
    if not abs_path.startswith(os.path.normpath(repo_dir)):
        return "Error: path escapes repository root."
    if not os.path.isfile(abs_path):
        return f"Error: file not found: {path}"
    try:
        with open(abs_path, "r", encoding="utf-8", errors="ignore") as f:
            lines = f.readlines()
    except OSError as e:
        return f"Error reading file: {e}"

    start = (start_line or 1) - 1
    end = end_line if end_line else len(lines)
    start = max(0, start)
    end = min(len(lines), end)
    snippet = "".join(lines[start:end])
    if len(snippet) > 20_000:
        snippet = snippet[:20_000] + "\n... [truncated]"
    return f"--- {path} (lines {start + 1}-{end}) ---\n{snippet}"


def execute_tool_call(repo_dir: str, name: str, args: dict) -> str:
    if name == "grep_repo":
        return grep_repo(repo_dir, args.get("pattern", ""), args.get("path_glob"))
    if name == "read_file":
        return read_file(repo_dir, args.get("path", ""), args.get("start_line"), args.get("end_line"))
    return f"Unknown tool: {name}"
