import { useState, useRef, useEffect } from "react";

const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://localhost:8000";

export default function App() {
  const [repoUrl, setRepoUrl] = useState("");
  const [session, setSession] = useState(null); // {session_id, repo_url, num_files, num_chunks}
  const [indexing, setIndexing] = useState(false);
  const [indexError, setIndexError] = useState(null);

  const [messages, setMessages] = useState([]); // {role, content, sources, toolTrace}
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);

  const scrollRef = useRef(null);

  useEffect(() => {
    scrollRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, asking]);

  async function handleIndex(e) {
    e.preventDefault();
    if (!repoUrl.trim()) return;
    setIndexing(true);
    setIndexError(null);
    setSession(null);
    setMessages([]);
    try {
      const res = await fetch(`${API_BASE}/index`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo_url: repoUrl.trim() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to index repo");
      setSession(data);
    } catch (err) {
      setIndexError(err.message);
    } finally {
      setIndexing(false);
    }
  }

  async function handleAsk(e) {
    e.preventDefault();
    if (!question.trim() || !session) return;
    const q = question.trim();
    setMessages((m) => [...m, { role: "user", content: q }]);
    setQuestion("");
    setAsking(true);
    try {
      const res = await fetch(`${API_BASE}/ask`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ session_id: session.session_id, question: q }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || "Failed to get answer");
      setMessages((m) => [
        ...m,
        {
          role: "assistant",
          content: data.answer,
          sources: data.sources,
          toolTrace: data.tool_trace,
        },
      ]);
    } catch (err) {
      setMessages((m) => [...m, { role: "error", content: err.message }]);
    } finally {
      setAsking(false);
    }
  }

  return (
    <div className="app">
      <header>
        <h1>Ask My Codebase Agent</h1>
        <p className="subtitle">
          Point it at a public GitHub repo, then ask questions about the code.
        </p>
      </header>

      <form className="index-form" onSubmit={handleIndex}>
        <input
          type="text"
          placeholder="https://github.com/owner/repo"
          value={repoUrl}
          onChange={(e) => setRepoUrl(e.target.value)}
          disabled={indexing}
        />
        <button type="submit" disabled={indexing || !repoUrl.trim()}>
          {indexing ? "Indexing…" : "Index this repo"}
        </button>
      </form>

      {indexError && <div className="error-banner">{indexError}</div>}

      {session && (
        <div className="session-banner">
          Indexed <strong>{session.repo_url}</strong> — {session.num_files} files,{" "}
          {session.num_chunks} chunks. Ask away.
        </div>
      )}

      <div className="chat">
        {messages.map((m, i) => (
          <div key={i} className={`bubble ${m.role}`}>
            {m.role === "user" && <div className="bubble-label">You</div>}
            {m.role === "assistant" && <div className="bubble-label">Agent</div>}
            {m.role === "error" && <div className="bubble-label">Error</div>}
            <div className="bubble-content">{m.content}</div>
            {m.sources && m.sources.length > 0 && (
              <details className="sources">
                <summary>Sources ({m.sources.length})</summary>
                <ul>
                  {m.sources.map((s, j) => (
                    <li key={j}>
                      {s.file}:{s.start_line}-{s.end_line}{" "}
                      <span className="score">score {s.score.toFixed(3)}</span>
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {m.toolTrace && m.toolTrace.length > 0 && (
              <details className="sources">
                <summary>Tool calls ({m.toolTrace.length})</summary>
                <ul>
                  {m.toolTrace.map((t, j) => (
                    <li key={j}>
                      <code>{t.tool}({JSON.stringify(t.args)})</code>
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        ))}
        {asking && <div className="bubble assistant thinking">Thinking…</div>}
        <div ref={scrollRef} />
      </div>

      <form className="ask-form" onSubmit={handleAsk}>
        <input
          type="text"
          placeholder={session ? "Ask a question about the repo…" : "Index a repo first"}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          disabled={!session || asking}
        />
        <button type="submit" disabled={!session || asking || !question.trim()}>
          Ask
        </button>
      </form>
    </div>
  );
}
