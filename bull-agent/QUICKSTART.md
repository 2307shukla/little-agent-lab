# Bull Agent - Quick Start Guide

## Setup

### Backend

```bash
cd backend

# Create virtual environment
python -m venv venv

# Activate it
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install dependencies
pip install -r requirements.txt

# Run server
python -m uvicorn main:app --reload --port 8001
```

Server will be available at `http://localhost:8001`

API docs: `http://localhost:8001/docs`

### Frontend

```bash
cd frontend

# Install dependencies
npm install

# Start development server
npm run dev
```

Frontend will be available at `http://localhost:3001`

## API Usage

### Health Check
```bash
curl http://localhost:8001/health
```

### Get Status
```bash
curl http://localhost:8001/status
```

### Process Command
```bash
curl -X POST http://localhost:8001/command \
  -H "Content-Type: application/json" \
  -d '{"command": "Show pending"}'
```

### Create Task
```bash
curl -X POST http://localhost:8001/task \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Buy groceries",
    "priority": "normal",
    "due_date": "2026-11-20"
  }'
```

### List Tasks
```bash
curl http://localhost:8001/tasks
```

### Complete Task
```bash
curl -X PUT http://localhost:8001/task/{task_id} \
  -H "Content-Type: application/json" \
  -d '{"completed": true}'
```

### Create Reminder
```bash
curl -X POST http://localhost:8001/reminder \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Team meeting",
    "scheduled_time": "14:30",
    "reminder_type": "one_time"
  }'
```

### Save Note
```bash
curl -X POST http://localhost:8001/note \
  -H "Content-Type: application/json" \
  -d '{
    "title": "Project ideas",
    "content": "1. Build a mobile app\n2. Learn Go",
    "tags": ["ideas", "projects"]
  }'
```

### Log Finance Entry
```bash
curl -X POST http://localhost:8001/finance \
  -H "Content-Type: application/json" \
  -d '{
    "type": "expense",
    "amount": 500,
    "category": "food",
    "description": "Lunch"
  }'
```

### Get Finance Summary
```bash
curl http://localhost:8001/finances
```

## Commands

Try these commands in the UI or via the `/command` API:

- "Show pending" - List pending tasks
- "Add task: [name]" - Create new task
- "List reminders" - View reminders
- "Remind me to [task]" - Set reminder
- "Note: [content]" - Save note
- "Show notes" - List notes
- "Log expense ₹500 for [category]" - Log expense
- "Show spending" - Finance summary
- "Good morning" - Daily briefing

## Development

The project is structured as:

```
bull-agent/
├── backend/
│   ├── main.py           # FastAPI application
│   └── requirements.txt   # Python dependencies
├── frontend/
│   ├── package.json      # Node dependencies
│   └── app/              # Next.js app directory
├── docs/                 # Documentation
├── README.md             # Main documentation
└── QUICKSTART.md         # This file
```

## Deployment

Bull will be deployed to Oracle Cloud Free VM:

```bash
# Build frontend
cd frontend && npm run build

# Run with production settings
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8080
```

## Next Steps

- [ ] Implement database persistence (PostgreSQL)
- [ ] Add email integration
- [ ] Add calendar integration
- [ ] Add WhatsApp/SMS integration
- [ ] Mobile authentication
- [ ] Deploy to Oracle Cloud Free VM
- [ ] Add data export (JSON, CSV)
- [ ] Mobile app (React Native or PWA)

---

**Owner:** Abhi  
**Version:** 1.0.0  
**Last Updated:** 2026-11-19
