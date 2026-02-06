import React, { useState, useEffect, useRef } from 'react'
import {
  createSession,
  listSessions,
  getSessionMessages,
  cleanText,
  cleanFile,
} from './api.js'

const App = () => {
  const [sessions, setSessions] = useState([])
  const [activeSessionId, setActiveSessionId] = useState(null)
  const [messages, setMessages] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [mode, setMode] = useState('paste') // 'paste' or 'file'
  const [inputType, setInputType] = useState('auto') // 'auto', 'email', 'transcript', 'plain'
  const [pasteText, setPasteText] = useState('')
  const [selectedFile, setSelectedFile] = useState(null)
  const messagesEndRef = useRef(null)

  // Load sessions on mount
  useEffect(() => {
    loadSessions()
  }, [])

  // Auto-scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  const loadSessions = async () => {
    try {
      const data = await listSessions()
      setSessions(data)
      setError('')
    } catch (err) {
      setError('Failed to load sessions')
      console.error(err)
    }
  }

  const loadSessionMessages = async (sessionId) => {
    try {
      const data = await getSessionMessages(sessionId)
      setMessages(data)
      setError('')
    } catch (err) {
      setError('Failed to load messages')
      console.error(err)
    }
  }

  const handleNewChat = async () => {
    try {
      setLoading(true)
      const newSession = await createSession('New chat')
      setActiveSessionId(newSession.id)
      setMessages([])
      setPasteText('')
      setSelectedFile(null)
      await loadSessions()
      setError('')
    } catch (err) {
      setError('Failed to create new session')
      console.error(err)
    } finally {
      setLoading(false)
    }
  }

  const handleSelectSession = (sessionId) => {
    setActiveSessionId(sessionId)
    loadSessionMessages(sessionId)
    setError('')
  }

  const handleCleanText = async () => {
    if (!pasteText.trim()) {
      setError('Please enter some text to clean')
      return
    }

    if (!activeSessionId) {
      try {
        setLoading(true)
        const newSession = await createSession('New chat')
        setActiveSessionId(newSession.id)
        await loadSessions()
        await performCleanText(newSession.id)
      } catch (err) {
        setError('Failed to create session')
        console.error(err)
      } finally {
        setLoading(false)
      }
    } else {
      try {
        setLoading(true)
        await performCleanText(activeSessionId)
      } catch (err) {
        setError(err.response?.data?.detail || 'Cleaning failed')
        console.error(err)
      } finally {
        setLoading(false)
      }
    }
  }

  const performCleanText = async (sessionId) => {
    try {
      const response = await cleanText(pasteText, sessionId, inputType)
      setPasteText('')
      await loadSessionMessages(sessionId)
      await loadSessions()
      setError('')
    } catch (err) {
      throw err
    }
  }

  const handleCleanFile = async () => {
    if (!selectedFile) {
      setError('Please select a PDF file')
      return
    }

    if (!activeSessionId) {
      try {
        setLoading(true)
        const newSession = await createSession('New chat')
        setActiveSessionId(newSession.id)
        await loadSessions()
        await performCleanFile(newSession.id)
      } catch (err) {
        setError('Failed to create session')
        console.error(err)
      } finally {
        setLoading(false)
      }
    } else {
      try {
        setLoading(true)
        await performCleanFile(activeSessionId)
      } catch (err) {
        setError(err.response?.data?.detail || 'File cleaning failed')
        console.error(err)
      } finally {
        setLoading(false)
      }
    }
  }

  const performCleanFile = async (sessionId) => {
    try {
      await cleanFile(selectedFile, sessionId)
      setSelectedFile(null)
      const fileInput = document.querySelector('input[type="file"]')
      if (fileInput) fileInput.value = ''
      await loadSessionMessages(sessionId)
      await loadSessions()
      setError('')
    } catch (err) {
      throw err
    }
  }

  const activeSession = sessions.find((s) => s.id === activeSessionId)
  const formattedDate = activeSession
    ? new Date(activeSession.created_at).toLocaleString()
    : ''

  return (
    <div className="container">
      {/* Sidebar */}
      <div className="sidebar">
        <div className="sidebar-header">
          <button className="new-chat-btn" onClick={handleNewChat} disabled={loading}>
            + New Chat
          </button>
        </div>
        <div className="sessions-list">
          {sessions.length === 0 ? (
            <div style={{ padding: '16px', textAlign: 'center', color: '#888', fontSize: '13px' }}>
              No sessions yet
            </div>
          ) : (
            sessions.map((session) => (
              <div
                key={session.id}
                className={`session-item ${activeSessionId === session.id ? 'active' : ''}`}
                onClick={() => handleSelectSession(session.id)}
                title={session.title}
              >
                <div>{session.title}</div>
                <div className="session-date">{new Date(session.created_at).toLocaleDateString()}</div>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Main Content */}
      <div className="main-content">
        {/* Header */}
        {activeSession && (
          <div className="chat-header">
            <h2>{activeSession.title}</h2>
            <div style={{ fontSize: '12px', color: '#888', marginTop: '4px' }}>
              Created: {formattedDate}
            </div>
          </div>
        )}

        {/* Messages Area */}
        <div className="messages-area">
          {!activeSessionId && (
            <div className="empty-state">
              <h3>Welcome to Backlog Builder</h3>
              <p>Start a new chat or select an existing one to begin.</p>
            </div>
          )}
          {activeSessionId && messages.length === 0 && (
            <div className="empty-state">
              <h3>No messages yet</h3>
              <p>Paste text or upload a PDF below to get started.</p>
            </div>
          )}
          {messages.map((msg, idx) => (
            <div key={msg.id} className={`message ${msg.role}`}>
              <div>
                <div className="message-content">{msg.content}</div>
                {msg.source_type && (
                  <div className="message-meta">
                    {msg.role === 'user' ? 'Input' : 'Cleaned'}: {msg.source_type}
                    {msg.origin && msg.origin !== 'INLINE_TEXT' && ` • ${msg.origin}`}
                  </div>
                )}
              </div>
            </div>
          ))}
          <div ref={messagesEndRef} />
        </div>

        {/* Input/Cleaner Area */}
        <div className="input-area">
          {error && <div className="error-message">{error}</div>}

          {activeSessionId && (
            <>
              <div className="input-header">
                <h3>Clean Document</h3>
                <div className="mode-toggle">
                  <button
                    className={`mode-btn ${mode === 'paste' ? 'active' : ''}`}
                    onClick={() => setMode('paste')}
                  >
                    Paste Text
                  </button>
                  <button
                    className={`mode-btn ${mode === 'file' ? 'active' : ''}`}
                    onClick={() => setMode('file')}
                  >
                    Upload PDF
                  </button>
                </div>
              </div>

              {mode === 'paste' ? (
                <>
                  <label style={{ display: 'block', fontSize: '13px', marginBottom: '8px' }}>
                    Document Type:{' '}
                    <select
                      className="input-type-select"
                      value={inputType}
                      onChange={(e) => setInputType(e.target.value)}
                    >
                      <option value="auto">Auto-detect</option>
                      <option value="email">Email</option>
                      <option value="transcript">Meeting Transcript</option>
                      <option value="plain">Plain Text</option>
                    </select>
                  </label>
                  <textarea
                    placeholder="Paste email, meeting transcript, or any text here..."
                    value={pasteText}
                    onChange={(e) => setPasteText(e.target.value)}
                    disabled={loading}
                  />
                  <button
                    className={`clean-btn ${loading ? 'loading' : ''}`}
                    onClick={handleCleanText}
                    disabled={loading}
                  >
                    {loading && <span className="loading-spinner" />}
                    {loading ? 'Cleaning...' : 'Clean Text'}
                  </button>
                </>
              ) : (
                <>
                  <div className="file-input-wrapper">
                    <input
                      type="file"
                      accept=".pdf"
                      onChange={(e) => setSelectedFile(e.target.files?.[0] || null)}
                      disabled={loading}
                    />
                  </div>
                  <button
                    className={`clean-btn ${loading ? 'loading' : ''}`}
                    onClick={handleCleanFile}
                    disabled={loading}
                  >
                    {loading && <span className="loading-spinner" />}
                    {loading ? 'Processing...' : 'Clean PDF'}
                  </button>
                </>
              )}
            </>
          )}

          {!activeSessionId && (
            <div style={{ padding: '16px', textAlign: 'center', color: '#888' }}>
              <p>Create a new chat to get started.</p>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

export default App
