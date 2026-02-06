# Quick Start Guide

## 1. Prerequisites Check
Make sure you have:
- Python 3.10+ installed
- Node.js 16+ installed
- Ollama running: `ollama pull gemma3:1b && ollama serve` (in a separate terminal)

## 2. Backend (Terminal 1)

```bash
# Navigate to backend
cd backend

# Create & activate virtual environment (optional)
# Windows:
python -m venv venv
venv\Scripts\activate

# Mac/Linux:
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Start server
uvicorn app.main:app --reload --port 8000
```

✅ Backend ready at: http://localhost:8000  
📚 API Docs at: http://localhost:8000/docs

## 3. Frontend (Terminal 2)

```bash
# Navigate to frontend
cd frontend

# Install dependencies
npm install

# Start dev server
npm run dev
```

✅ Frontend ready at: http://localhost:5173

## 4. Open in Browser

Go to: **http://localhost:5173**

## 5. Test the App

1. Click **"+ New Chat"** in sidebar
2. Choose "Paste Text" mode
3. Select document type: "Auto" or specific type
4. Paste sample email/transcript/text
5. Click "Clean Text"
6. See results in chat history!

## Sample Test Data

### Sample Email
```
From: john@company.com
To: team@company.com
CC: manager@company.com
Date: Monday, February 6, 2026 2:00 PM
Subject: New Feature Requirements

Hi Team,

Just wanted to touch base on the upcoming feature. We need to build a user dashboard with the following:

Requirements:
- Login functionality with email/password
- Display user profile information
- Show activity log with timestamps
- Export data as CSV

Non-functional:
- Page load time < 2 seconds
- Support 10,000+ concurrent users
- GDPR compliant

Out of scope:
- Mobile app (Phase 2)
- Integration with third-party APIs (Phase 2)

Please share your questions.

Thanks,
John
Operations Manager
Phone: (555) 123-4567
```

### Sample Transcript
```
[10:00 AM] Alice: Hey everyone, thanks for joining. Let's start the sprint planning.

[10:02 AM] Bob: Thanks for organizing this. I can hear you clearly.

[10:05 AM] Alice: Great! So the main requirements for this sprint are:
- Fix login timeout issue (users report session expires after 5 mins)
- Add export feature for reports
- Improve search performance

[10:08 AM] Charlie: For the search performance, do we know the current baseline?

[10:10 AM] Alice: Current search takes about 8 seconds. We want to get it under 2 seconds.

[10:12 AM] Bob: That's a significant improvement. We'll need database indexing for sure.

[10:15 AM] Alice: Exactly. Also, we need to consider security constraints - don't expose user data in search results.

[10:20 AM] Charlie: Got it. When is this due?

[10:22 AM] Alice: End of sprint, which is February 14th.

[10:25 AM] Bob: Thanks everyone, I'll start working on the search optimization.

[10:26 AM] Alice: Great! Let's sync up Wednesday to check progress.
```

## Troubleshooting

### Port 8000 already in use
```bash
# Windows
netstat -ano | findstr :8000
taskkill /PID <pid> /F

# Mac/Linux
lsof -i :8000
kill -9 <pid>
```

### Ollama connection error
```bash
# Make sure Ollama is running
ollama serve

# Check if model exists
ollama list
```

### npm dependencies error
```bash
# Clear node_modules and reinstall
rm -rf node_modules package-lock.json
npm install
```

## Next Steps

- Read full [README.md](./README.md) for complete documentation
- Check API docs at http://localhost:8000/docs
- Explore database at `backend/data/chat.db` (use SQLite viewer)
- Customize cleaning prompts in `backend/app/cleaners.py`
- Add more features in `frontend/src/App.jsx`

Enjoy! 🚀
