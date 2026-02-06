# Backlog Builder - Document Cleaning Web App

A Copilot-like web application for cleaning and extracting key information from emails, meeting transcripts, and PDF documents using Ollama's gemma3:1b model.

## Features

✅ **Chat Sessions**: Save and manage multiple cleaning sessions with full message history  
✅ **Multi-Format Support**: Clean emails, meeting transcripts, plain text, and PDFs  
✅ **Auto-Detection**: Automatically detect document type (email/transcript/plain)  
✅ **Persistent Storage**: SQLite database for sessions and messages  
✅ **Modern UI**: Copilot-inspired interface with sidebar and chat layout  
✅ **Offline Model**: Uses local Ollama gemma3:1b (no cloud dependencies)  

## Architecture

### Backend (FastAPI + SQLite)
- **Framework**: FastAPI
- **Database**: SQLite with SQLAlchemy ORM
- **Model**: Ollama gemma3:1b for text cleaning
- **Text Processing**: pdfplumber for PDF extraction

### Frontend (React + Vite)
- **Framework**: React 18
- **Build Tool**: Vite
- **HTTP Client**: Axios
- **Styling**: CSS (Copilot-inspired layout)

## Prerequisites

### Required
- **Python 3.10+** for backend
- **Node.js 16+** for frontend
- **Ollama** running locally at `http://localhost:11434`
  - Model: `gemma3:1b`
  - Install from: https://ollama.ai

### Setup Ollama
```bash
# On Windows, Mac, or Linux:
ollama pull gemma3:1b
ollama serve  # Keep running in a separate terminal
```

## Installation & Setup

### Backend Setup

1. **Navigate to backend directory**
```bash
cd backend
```

2. **Create virtual environment (optional but recommended)**
```bash
# Windows
python -m venv venv
venv\Scripts\activate

# Mac/Linux
python3 -m venv venv
source venv/bin/activate
```

3. **Install dependencies**
```bash
pip install -r requirements.txt
```

4. **Run FastAPI server**
```bash
uvicorn app.main:app --reload --port 8000
```

The backend will:
- Start at `http://localhost:8000`
- Auto-create SQLite database at `backend/data/chat.db`
- Auto-create uploads directory at `backend/data/uploads/`
- Show API docs at `http://localhost:8000/docs`

### Frontend Setup

1. **Navigate to frontend directory** (in a new terminal)
```bash
cd frontend
```

2. **Install dependencies**
```bash
npm install
```

3. **Start development server**
```bash
npm run dev
```

The frontend will:
- Start at `http://localhost:5173`
- Connect to backend at `http://localhost:8000`
- Hot-reload on file changes

## Usage

1. **Open the app**: Go to `http://localhost:5173`
2. **Create a new chat**: Click "New Chat" button in sidebar
3. **Choose input method**:
   - **Paste Text**: Select document type (Auto/Email/Transcript/Plain) and paste content
   - **Upload PDF**: Select a PDF file to extract and clean
4. **Click "Clean Text" or "Clean PDF"**
5. **View results**: Cleaned text appears in chat history
6. **Switch sessions**: Click any session in sidebar to view history

## File Structure

```
product-backlog/
├── backend/
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py              # FastAPI application
│   │   ├── db.py                # Database session management
│   │   ├── models.py            # SQLAlchemy ORM models
│   │   ├── schemas.py           # Pydantic request/response schemas
│   │   ├── cleaners.py          # Cleaning logic (detection, normalization, Ollama calls)
│   │   └── ollama_client.py     # Ollama API client
│   ├── data/
│   │   ├── chat.db              # SQLite database (auto-created)
│   │   └── uploads/             # PDF uploads (auto-created)
│   └── requirements.txt          # Python dependencies
│
├── frontend/
│   ├── src/
│   │   ├── main.jsx             # React entry point
│   │   ├── App.jsx              # Main React component
│   │   ├── api.js               # API client utilities
│   │   └── styles.css           # Styling
│   ├── index.html               # HTML entry point
│   ├── vite.config.js           # Vite configuration
│   ├── package.json             # npm dependencies
│   └── dist/                    # Build output (npm run build)
│
├── ingest-email.py              # Original email cleaner (reference)
├── ingest-transcript.py         # Original transcript cleaner (reference)
├── ingest-pdf.py                # Original PDF cleaner (reference)
├── main.py                      # Original CLI menu
├── output/                      # Output folder (from original scripts)
└── README.md                    # This file
```

## API Endpoints

### Sessions
- `POST /sessions` - Create new session
- `GET /sessions` - List all sessions (newest first)
- `GET /sessions/{id}/messages` - Get messages for a session

### Cleaning
- `POST /clean/text` - Clean pasted text (email/transcript/plain)
- `POST /clean/file` - Clean uploaded PDF

### Health
- `GET /health` - Health check

## Database Schema

### sessions table
```sql
CREATE TABLE sessions (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  created_at TEXT NOT NULL  -- ISO format timestamp
)
```

### messages table
```sql
CREATE TABLE messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER NOT NULL FOREIGN KEY,
  role TEXT NOT NULL,        -- "user" or "assistant"
  content TEXT NOT NULL,
  created_at TEXT NOT NULL,  -- ISO format timestamp
  source_type TEXT,          -- "email", "transcript", "pdf", "plain"
  origin TEXT                -- "INLINE_TEXT" or filename
)
```

## Cleaning Prompts

The app uses the same cleaning prompts as the original scripts:

### Email Cleaning
Removes headers, greetings, quoted history, disclaimers, signatures. Keeps requirements, scope, NFRs, constraints, out-of-scope.

### Transcript Cleaning
Removes greetings, small talk, logistics, fillers. Keeps requirements, decisions, actions, constraints, open questions, scope.

### PDF Cleaning
Removes headers/footers, TOC, legal boilerplate, OCR noise. Keeps requirements, scope, NFRs, constraints, risks, open questions.

### Plain Text Cleaning
Extracts only actionable requirements and decisions. Removes small talk, fillers, unrelated content.

## Troubleshooting

### Backend won't start
- **Error**: `Connection refused` on port 8000
  - Another process is using port 8000
  - Run `lsof -i :8000` (Mac/Linux) or `netstat -ano | findstr :8000` (Windows) to find and kill it

### Ollama connection fails
- **Error**: `Connection refused` to `http://localhost:11434`
  - Ollama is not running: `ollama serve` in a separate terminal
  - Model not pulled: `ollama pull gemma3:1b`

### Database locked
- **Error**: `database is locked`
  - Close other connections to the database
  - Delete `backend/data/chat.db` and restart if needed (will lose data)

### CORS errors
- **Error**: `Access to XMLHttpRequest blocked by CORS`
  - Backend CORS config includes `http://localhost:5173`
  - Make sure backend is running on port 8000 and frontend on 5173

### PDF extraction fails
- **Error**: `No text extracted from PDF (OCR not enabled yet)`
  - The PDF contains scanned images only, not text
  - OCR support (PaddleOCR) is available in the original `ingest-pdf.py` but not implemented yet in the web app

## Building for Production

### Frontend build
```bash
cd frontend
npm run build
# Output in frontend/dist/
```

### Backend deployment
- Use production ASGI server: `gunicorn` or `uvicorn` with `--workers`
- Set environment variables for production
- Use proper database path (S3, persistent volume, etc.)
- Configure CORS for production domain
- Use HTTPS in production

## Notes

- All text cleaning happens on the **local Ollama instance** at `http://localhost:11434`
- No data is sent to external services
- Database is stored locally at `backend/data/chat.db`
- PDFs are temporarily stored in `backend/data/uploads/`
- Temperature is set to 0.0 for consistent, deterministic cleaning

## Future Enhancements

- [ ] OCR support for scanned PDFs (PaddleOCR)
- [ ] Export sessions to TXT/PDF
- [ ] Search across sessions
- [ ] Batch file processing
- [ ] Custom cleaning prompts
- [ ] User accounts/authentication
- [ ] Docker containerization
