import React, { useEffect, useState } from "react";
import {
  createSession,
  listSessions,
  getSessionMessages,
  pipelineText,
  pipelineFile,
  renameSession,
  deleteSession,
  pipelineEdit,
  exportBacklogXlsx, // ✅ NEW
} from "./api";
import "./styles.css";

function Badge({ children }) {
  return <span className="badge">{children}</span>;
}

function ACBlock({ ac }) {
  return (
    <div className="acBlock">
      <div><b>Given:</b> {ac.given}</div>
      <div><b>When:</b> {ac.when}</div>
      <div><b>Then:</b> {ac.then}</div>
    </div>
  );
}

function StoryCard({ story }) {
  return (
    <div className="card">
      <div className="cardHeader">
        <div className="cardTitle">
          <b>{story.story_id}</b>
          {story.epic ? <span className="muted"> · {story.epic}</span> : null}
        </div>
        <Badge>{story.priority || "Should"}</Badge>
      </div>

      <div className="cardBody">
        <div className="storyLine">{story.user_story}</div>
        {story.description ? <div className="muted">{story.description}</div> : null}

        <div className="sectionTitle">Acceptance Criteria</div>
        <div className="acList">
          {(story.acceptance_criteria || []).map((ac, i) => (
            <ACBlock key={i} ac={ac} />
          ))}
        </div>

        {story.linked_requirements?.length ? (
          <div className="muted small">
            Linked Requirements: {story.linked_requirements.join(", ")}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function BacklogBlock({ backlog }) {
  if (!backlog) return null;

  return (
    <div className="panel backlogPanel">
      <div className="panelHeader">
        <div className="panelTitle">Product Backlog</div>
      </div>

      <div className="panelBody">
        <div className="sectionTitle">Epics</div>
        <ul className="epicList">
          {(backlog.epics || []).filter(Boolean).map((e, i) => (
            <li key={i}>{e}</li>
          ))}
        </ul>

        <div className="sectionTitle">User Stories</div>
        <div className="storyGrid">
          {(backlog.user_stories || []).map((s) => (
            <StoryCard key={s.story_id} story={s} />
          ))}
        </div>

        <div className="sectionTitle">Open Questions</div>
        {backlog.open_questions?.length ? (
          <ul className="epicList">
            {backlog.open_questions.map((q, i) => (
              <li key={i}>{q}</li>
            ))}
          </ul>
        ) : (
          <div className="muted">No open questions.</div>
        )}
      </div>
    </div>
  );
}

export default function App() {
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(null);
  const [messages, setMessages] = useState([]);

  const [docType, setDocType] = useState("auto");
  const [text, setText] = useState("");
  const [file, setFile] = useState(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const [editText, setEditText] = useState("");
  const [editExtraText, setEditExtraText] = useState("");

  async function refreshSessions() {
    const data = await listSessions();
    setSessions(data);
    if (!activeSessionId && data?.length) setActiveSessionId(data[0].id);
  }

  async function loadMessages(sessionId) {
    if (!sessionId) return;
    const data = await getSessionMessages(sessionId);
    setMessages(data);
  }

  useEffect(() => {
    refreshSessions();
    // eslint-disable-next-line
  }, []);

  useEffect(() => {
    loadMessages(activeSessionId);
    // eslint-disable-next-line
  }, [activeSessionId]);

  async function handleNewChat() {
    const created = await createSession({ title: "New chat" });
    await refreshSessions();
    setActiveSessionId(created.id);
    setMessages([]);
    setError("");
    setText("");
    setFile(null);
  }

  async function handleGenerate() {
    setError("");
    setLoading(true);
    try {
      if (!activeSessionId) throw new Error("Create/select a session first.");

      if (file) {
        await pipelineFile(file, activeSessionId);
      } else {
        if (!text.trim()) throw new Error("Paste some text first.");
        await pipelineText({
          session_id: activeSessionId,
          input_type: docType,
          text,
        });
      }

      await loadMessages(activeSessionId);
      setText("");
      setFile(null);
    } catch (e) {
      setError(e?.message || "Pipeline failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleEditBacklog() {
    setError("");
    setLoading(true);
    try {
      if (!activeSessionId) throw new Error("Select a session first.");
      if (!editText.trim()) throw new Error("Enter edit instruction first.");

      await pipelineEdit({
        session_id: activeSessionId,
        instruction: editText,
        extra_text: editExtraText || null,
        input_type: "auto",
      });

      await loadMessages(activeSessionId);
      setEditText("");
      setEditExtraText("");
    } catch (e) {
      setError(e?.message || "Edit failed");
    } finally {
      setLoading(false);
    }
  }

  // ✅ NEW: Export handler
  async function handleExportXlsx() {
    setError("");
    try {
      if (!activeSessionId) throw new Error("Select a session first.");
      await exportBacklogXlsx(activeSessionId);
    } catch (e) {
      setError(e?.message || "Export failed");
    }
  }

  function tryParseBacklog(content) {
    try {
      const obj = JSON.parse(content);
      if (obj && obj.user_stories && obj.epics) return obj;
      return null;
    } catch {
      return null;
    }
  }

  return (
    <div className="appShell">
      {/* LEFT: Sessions */}
      <aside className="sidebar">
        <button className="btnPrimary" onClick={handleNewChat}>
          + New Chat
        </button>

        <div className="sessionList">
          {sessions.map((s) => (
            <div key={s.id} className={`sessionRow ${s.id === activeSessionId ? "active" : ""}`}>
              <button
                className="sessionItem sessionMain"
                onClick={() => {
                  setActiveSessionId(s.id);
                  setError("");
                }}
                title={s.title}
              >
                <div className="sessionTitle">{s.title || "Untitled"}</div>
                <div className="sessionDate">{s.created_at?.slice(0, 10)}</div>
              </button>

              <div className="sessionActions">
                <button
                  className="iconBtn"
                  title="Rename"
                  onClick={async () => {
                    const next = window.prompt("Rename session:", s.title || "");
                    if (next == null) return;
                    const title = next.trim();
                    if (!title) return;
                    await renameSession(s.id, title);
                    await refreshSessions();
                  }}
                >
                  ✏️
                </button>

                <button
                  className="iconBtn danger"
                  title="Delete"
                  onClick={async () => {
                    const ok = window.confirm("Delete this session and all messages?");
                    if (!ok) return;

                    await deleteSession(s.id);

                    const remaining = sessions.filter((x) => x.id !== s.id);
                    if (s.id === activeSessionId) {
                      setActiveSessionId(remaining.length ? remaining[0].id : null);
                      setMessages([]);
                    }

                    await refreshSessions();
                  }}
                >
                  🗑️
                </button>
              </div>
            </div>
          ))}
        </div>
      </aside>

      {/* MAIN */}
      <main className="mainStack">
        <div className="chatPanel">
          {messages.length ? (
            messages.map((m, idx) => {
              const backlogObj = m.role === "assistant" ? tryParseBacklog(m.content) : null;

              if (backlogObj) {
                return (
                  <div key={idx} className="chatRow">
                    <BacklogBlock backlog={backlogObj} />
                  </div>
                );
              }

              return (
                <div key={idx} className={`chatRow ${m.role === "user" ? "userRow" : "assistantRow"}`}>
                  <div className="chatBubble">
                    <div className="chatMeta muted small">
                      {m.role} · {m.created_at?.replace("T", " ").slice(0, 16)}
                    </div>
                    <pre className="chatText">{m.content}</pre>
                  </div>
                </div>
              );
            })
          ) : (
            <div className="muted">No messages yet. Paste text below and generate backlog.</div>
          )}
        </div>

        {/* Input panel */}
        <div className="panel">
          <div className="panelHeader">
            <div className="panelTitle">Generate Product Backlog</div>
          </div>

          <div className="panelBody">
            <div className="toolbar">
              <label className="label">Document Type:</label>
              <select className="select" value={docType} onChange={(e) => setDocType(e.target.value)}>
                <option value="auto">Auto Detect</option>
                <option value="email">Email</option>
                <option value="transcript">Meeting Transcript</option>
                <option value="plain">Plain Text</option>
              </select>

              <div className="spacer" />

              <label className="fileBtn">
                Upload File
                <input
                  type="file"
                  accept=".pdf,.msg,application/pdf,application/vnd.ms-outlook"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                />
              </label>

              <button className="btnPrimary" onClick={handleGenerate} disabled={loading}>
                {loading ? "Generating..." : "Generate Backlog"}
              </button>

              {/* ✅ NEW: Export button */}
              <button className="btnPrimary" onClick={handleExportXlsx} disabled={loading || !activeSessionId}>
                Export XLSX
              </button>
            </div>

            <div className="sectionTitle">Edit / Append Backlog</div>

            <input
              className="textarea"
              style={{ minHeight: 42 }}
              placeholder="Type instruction: e.g. 'add 3 more user stories', 'add WhatsApp reminders', 'add more AC for US2'"
              value={editText}
              onChange={(e) => setEditText(e.target.value)}
            />

            <button className="btnPrimary" onClick={handleEditBacklog} disabled={loading}>
              {loading ? "Updating..." : "Update Backlog"}
            </button>

            {!file ? (
              <textarea
                className="textarea"
                placeholder="Paste email / meeting transcript / text here..."
                value={text}
                onChange={(e) => setText(e.target.value)}
              />
            ) : (
              <div className="muted">
                Selected File: <b>{file.name}</b>
                <button className="btnLink" onClick={() => setFile(null)}>Clear</button>
              </div>
            )}

            {error ? <div className="errorBox">{error}</div> : null}
          </div>
        </div>
      </main>
    </div>
  );
}
