# 🐂 Bull - Personal Intelligent Task Assistant  

A mobile-friendly personal AI assistant for managing daily tasks, reminders, notes, and finances. Built for Abhi.

## Overview

Bull is a standalone mobile agent that helps you stay organized with simple commands. It combines:

- **📋 Task Management** - Create, track, and prioritize tasks  
- **⏰ Smart Reminders** - One-time and recurring reminders with IST time zone support  
- **📝 Personal Notes** - Save and organize notes with tags  
- **💰 Finance Tracking** - Log income and expenses, track spending  
- **📧 Email Drafting** - Compose emails (future: send integration)  
- **📅 Calendar** - Schedule and check events (future integration)  
- **💬 Messages** - Draft WhatsApp/SMS messages (future integration)  
- **🔍 Search** - Quick lookups and research (future integration)  
- **🌅 Daily Briefing** - Morning summary of tasks, reminders, and calendar  

## Commands

### Tasks
- `Add task: [name] by [date]` - Create a new task  
- `Show pending` - List all pending tasks  
- `Mark done [task]` - Complete a task  

### Reminders
- `Remind me to [task] at [time]` - Set a one-time reminder  
- `List reminders` - View all active reminders  

### Notes
- `Note: [content]` - Save a quick note  
- `Show notes` - List all saved notes  
- `Find note about [topic]` - Search notes  

### Finance
- `Log expense ₹500 for [category]` - Record an expense  
- `Log income ₹1000 from [source]` - Record income  
- `Show spending` - View finance summary  

### Daily
- `Good morning` or `Briefing` - Get morning summary  

## Features

✅ **Proactive** - Suggests next steps and reminders  
✅ **Concise** - Short, action-focused responses  
✅ **Contextual** - Remembers last mentioned items ("it", "that task")  
✅ **IST Timezone** - All times in Indian Standard Time (UTC+5:30)  
✅ **INR Currency** - Finance tracking in Indian Rupees (₹)  
✅ **Mobile-First** - Responsive design for phones  
✅ **Bilingual Ready** - English with Hindi support  

## Architecture

```
pit-agent/
├── backend/          # FastAPI + Python backend
│   ├── main.py      # API server
│   ├── models.py    # Data models
│   └── agents/      # Agent logic
├── frontend/        # React/Next.js mobile UI
│   ├── app/
│   ├── components/
│   └── styles/
└── docs/           # Documentation & system prompts
```

## Deployment

Bull will be deployed on **Oracle Cloud Free VM** with the following stack:
- Backend: FastAPI + PostgreSQL  
- Frontend: Next.js (responsive mobile)  
- Database: PostgreSQL for persistent storage  
- Authentication: Optional (personal use)  

## Status

**Current Version:** 1.0.0 (In Development)

- [x] System prompt & capabilities defined  
- [x] Backend API structure created  
- [x] Frontend UI scaffolding  
- [ ] Database schema & persistence  
- [ ] Email integration  
- [ ] Calendar integration  
- [ ] WhatsApp/SMS integration  
- [ ] Deployment to Oracle Free VM  

## Usage

### Local Development

1. Start backend:
```bash
cd backend
python -m venv venv
source venv/bin/activate  # or `venv\Scripts\activate` on Windows
pip install -r requirements.txt
uvicorn main:app --reload
```

2. Start frontend:
```bash
cd frontend
npm install
npm run dev
```

3. Open http://localhost:3000

## Owner

**Abhi** (abhijeet2807@gmail.com)

---

*A personal project by Abhijeet Shukla. All rights reserved.*
