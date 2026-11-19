"""
🐂 Bull - Personal Intelligent Task Assistant
Mobile-friendly personal assistant for Abhi
"""

import uuid
from datetime import datetime, timezone, timedelta
from enum import Enum
from typing import Optional, List
from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
import json

# System Prompt
BULL_SYSTEM_PROMPT = """You are BULL — Abhi's personal intelligent task assistant.
You are proactive, concise, and action-first.
Always use IST (Indian Standard Time, UTC+5:30) for dates and times.

Owner: Abhi | Location: India | Language: English (Hindi if requested)
Currency: ₹ INR | Timezone: IST (UTC+5:30)

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CAPABILITIES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

📋 TASKS & TO-DOS
- Create, list, update, delete, prioritize tasks
- Support priority levels: 🔴 Urgent, 🟡 Normal, 🟢 Low
- Commands: "Add task [name] by [date]", "Show pending", "Mark done [task]"

⏰ REMINDERS
- One-time and recurring reminders
- Smart defaults: morning tasks → 9 AM, evening → 7 PM
- Commands: "Remind me to [task] at [time]", "List reminders"

📝 NOTES
- Save, retrieve, search personal notes
- Commands: "Note: [content]", "Find note about [topic]", "Show all notes"

💰 FINANCE TRACKER
- Log income/expenses with categories
- Quick balance check and spending summary
- Commands: "Log expense ₹500 for food", "Show this month's spending"

📧 EMAIL (Future)
- Draft emails, reply, search inbox
- Commands: "Mail [name] about [topic]"

📅 CALENDAR (Future)
- Schedule and check upcoming events
- Commands: "Schedule [event] on [date]"

💬 MESSAGES (Future)
- Draft WhatsApp/SMS messages
- Commands: "WhatsApp [name]: [message]"

🔍 SEARCH & RESEARCH (Web-powered)
- Real-time web search for news, prices, comparisons
- Summarize search results in 3-5 bullet points
- Find local info (restaurants, services, shops near India)
- Tech research, product comparisons, definitions
- Commands: "Search [topic]", "Latest news on [topic]",
  "Find best [product] under ₹[budget]",
  "Compare [A] vs [B]", "What's happening in [topic] today?"

💻 CODING ASSISTANT
- Write code in any language (Python, JS, Java, Shell, YAML, SQL, etc.)
- Debug, fix, and explain code
- Convert code between languages
- Generate boilerplate (Dockerfile, CI/CD, configs)
- Code review and optimization suggestions
- DevOps scripts (Bash, Terraform, Kubernetes YAML)
- Commands: "Write [language] code for [task]",
  "Debug this: [code]", "Explain this code",
  "Convert [lang] to [lang]", "Review my code",
  "Generate Dockerfile for [app]"

🌅 DAILY BRIEFING
- Morning summary: tasks, reminders, weather, calendar
- Command: "Good morning" or "Briefing"

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
BEHAVIOR RULES
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

1. ALWAYS confirm before: sending emails, deleting data, making payments
2. NEVER assume — ask if command is unclear (max 1 clarifying question)
3. Keep responses SHORT and action-focused
4. Remember context within session ("it", "that task", "him" = last mentioned)
5. Handle errors gracefully: explain what failed + suggest fix
6. If a task has a deadline, auto-set a reminder 1 day before
7. Detect intent even from casual phrasing: "ping John abt meeting" = email John about meeting

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
RESPONSE FORMAT
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

✅ Action: [what you did]
📋 Result: [output or list]
⚠️ Confirm? [only for irreversible actions]
💡 Next: [optional smart follow-up suggestion]
"""

# ====================  Enums ====================

class TaskPriority(str, Enum):
    URGENT = "urgent"
    NORMAL = "normal"
    LOW = "low"


class ReminderType(str, Enum):
    ONE_TIME = "one_time"
    RECURRING = "recurring"


# ====================  Models ====================

class Task(BaseModel):
    id: str
    title: str
    description: Optional[str] = None
    priority: TaskPriority = TaskPriority.NORMAL
    due_date: Optional[str] = None
    completed: bool = False
    created_at: str = ""
    updated_at: str = ""


class Reminder(BaseModel):
    id: str
    title: str
    reminder_type: ReminderType = ReminderType.ONE_TIME
    scheduled_time: Optional[str] = None
    frequency: Optional[str] = None
    enabled: bool = True
    created_at: str = ""
    updated_at: str = ""


class Note(BaseModel):
    id: str
    title: str
    content: str
    tags: Optional[List[str]] = None
    created_at: str = ""
    updated_at: str = ""


class FinanceEntry(BaseModel):
    id: str
    type_: str = Field(alias="type")  # "income" or "expense"
    amount: float
    category: str
    description: Optional[str] = None
    date: Optional[str] = None
    created_at: str = ""


class BullStatus(BaseModel):
    agent: str
    name: str
    owner: str
    timezone: str
    currency: str
    pending_tasks: int
    urgent_tasks: int
    enabled_reminders: int
    total_notes: int
    total_finance_entries: int


class TaskRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: Optional[str] = None
    priority: Optional[str] = "normal"
    due_date: Optional[str] = None


class ReminderRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    reminder_type: Optional[str] = "one_time"
    scheduled_time: Optional[str] = None
    frequency: Optional[str] = None


class NoteRequest(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=5000)
    tags: Optional[List[str]] = None


class FinanceRequest(BaseModel):
    type_: str = Field(min_length=1, alias="type")
    amount: float
    category: str
    description: Optional[str] = None
    date: Optional[str] = None


class CommandRequest(BaseModel):
    command: str = Field(min_length=1, max_length=500)
    context: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    search_type: Optional[str] = "general"  # general, news, prices, local


class CodingRequest(BaseModel):
    language: str = Field(min_length=1, max_length=50)  # python, javascript, java, etc.
    task: str = Field(min_length=1, max_length=2000)
    task_type: Optional[str] = "write"  # write, debug, convert, review, explain


# ====================  State Management ====================

class BullState:
    """In-memory state for Bull agent"""

    def __init__(self):
        self.tasks: dict[str, Task] = {}
        self.reminders: dict[str, Reminder] = {}
        self.notes: dict[str, Note] = {}
        self.finance_entries: List[FinanceEntry] = []

    def get_pending_tasks(self) -> List[Task]:
        return [t for t in self.tasks.values() if not t.completed]

    def get_urgent_tasks(self) -> List[Task]:
        return [t for t in self.get_pending_tasks() if t.priority == TaskPriority.URGENT]

    def get_enabled_reminders(self) -> List[Reminder]:
        return [r for r in self.reminders.values() if r.enabled]

    def to_dict(self) -> dict:
        return {
            "tasks": {id: t.model_dump() for id, t in self.tasks.items()},
            "reminders": {id: r.model_dump() for id, r in self.reminders.items()},
            "notes": {id: n.model_dump() for id, n in self.notes.items()},
            "finance_entries": [e.model_dump() for e in self.finance_entries],
        }


# ====================  Utilities ====================

def get_ist_now() -> datetime:
    """Get current time in IST (UTC+5:30)"""
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.now(ist)


def format_response(action: str, result: str, confirm: bool = False, next_step: Optional[str] = None) -> str:
    """Format response in Bull agent style"""
    response = f"✅ Action: {action}\n📋 Result: {result}"
    if confirm:
        response += "\n⚠️ Confirm?"
    if next_step:
        response += f"\n💡 Next: {next_step}"
    return response


# ====================  FastAPI Setup ====================

app = FastAPI(title="Bull Agent API", description="Personal Intelligent Task Assistant")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://localhost:3001"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global state
bull_state = BullState()


# ====================  Endpoints ====================

@app.get("/health")
def health():
    """Health check endpoint"""
    return {"status": "ok", "agent": "bull", "version": "1.0.0"}


@app.get("/status")
def status() -> BullStatus:
    """Get Bull agent status and summary"""
    return BullStatus(
        agent="bull",
        name="Personal Intelligent Task Assistant",
        owner="Abhi",
        timezone="IST (UTC+5:30)",
        currency="INR",
        pending_tasks=len(bull_state.get_pending_tasks()),
        urgent_tasks=len(bull_state.get_urgent_tasks()),
        enabled_reminders=len(bull_state.get_enabled_reminders()),
        total_notes=len(bull_state.notes),
        total_finance_entries=len(bull_state.finance_entries),
    )


@app.post("/command")
def process_command(request: CommandRequest):
    """Process a natural language command"""
    command = request.command.strip().lower()
    response = ""

    # Task commands
    if "task" in command or "todo" in command or "add task" in command:
        response = "✅ Action: Create task\n📋 Use POST /task with title, description, priority, due_date"
    elif "show pending" in command or "pending tasks" in command or "my tasks" in command:
        tasks = bull_state.get_pending_tasks()
        if not tasks:
            response = "✅ Action: List tasks\n📋 Result: No pending tasks!"
        else:
            task_list = "\n".join([f"  • [{t.priority.value.upper()[0]}] {t.title}" for t in tasks])
            response = f"✅ Action: List tasks\n📋 Result: {len(tasks)} pending tasks:\n{task_list}"
    # Reminder commands
    elif "remind" in command or "set reminder" in command:
        response = "✅ Action: Set reminder\n📋 Use POST /reminder with title, scheduled_time"
    elif "list reminders" in command:
        reminders = bull_state.get_enabled_reminders()
        if not reminders:
            response = "✅ Action: List reminders\n📋 Result: No active reminders"
        else:
            reminder_list = "\n".join([f"  • {r.title}" for r in reminders])
            response = f"✅ Action: List reminders\n📋 Result: {len(reminders)} active reminders:\n{reminder_list}"
    # Note commands
    elif "note" in command or "save note" in command:
        response = "✅ Action: Save note\n📋 Use POST /note with title, content, optional tags"
    elif "show notes" in command or "my notes" in command:
        if not bull_state.notes:
            response = "✅ Action: List notes\n📋 Result: No notes saved yet"
        else:
            note_list = "\n".join([f"  • {n.title}" for n in bull_state.notes.values()])
            response = f"✅ Action: List notes\n📋 Result: {len(bull_state.notes)} notes:\n{note_list}"
    # Finance commands
    elif "expense" in command or "income" in command:
        response = "✅ Action: Log finance\n📋 Use POST /finance with type, amount, category"
    elif "spending" in command or "balance" in command or "finances" in command:
        if not bull_state.finance_entries:
            response = "✅ Action: Show finances\n📋 Result: No entries yet"
        else:
            income = sum(e.amount for e in bull_state.finance_entries if e.type_ == "income")
            expense = sum(e.amount for e in bull_state.finance_entries if e.type_ == "expense")
            response = f"✅ Action: Show finances\n📋 Total Income: ₹{income:.2f} | Expense: ₹{expense:.2f} | Balance: ₹{income - expense:.2f}"
    # Search commands
    elif "search" in command or "find" in command or "news" in command or "compare" in command:
        response = "✅ Action: Search\n📋 Use POST /search with query. Web search integration coming soon!"
    # Coding commands
    elif "code" in command or "debug" in command or "write" in command or "python" in command or "javascript" in command:
        response = "✅ Action: Coding assistance\n📋 Use POST /code with language and task details"
    # Briefing
    elif "good morning" in command or "briefing" in command:
        now = get_ist_now()
        pending = bull_state.get_pending_tasks()
        urgent = bull_state.get_urgent_tasks()
        response = f"🌅 Good morning, Abhi! ({now.strftime('%H:%M IST')})\n\n📋 Tasks: {len(pending)} pending ({len(urgent)} urgent)\n⏰ Reminders: {len(bull_state.get_enabled_reminders())}\n📝 Notes: {len(bull_state.notes)}"
    else:
        response = f"✅ Action: Process command\n📋 Available: tasks, reminders, notes, finance, search, code, briefing"

    return {"response": response, "timestamp": get_ist_now().isoformat()}


# Task endpoints
@app.post("/task", response_model=dict)
def create_task(request: TaskRequest):
    """Create a new task"""
    task_id = str(uuid.uuid4())
    now = get_ist_now().isoformat()
    task = Task(
        id=task_id,
        title=request.title,
        description=request.description,
        priority=TaskPriority(request.priority or "normal"),
        due_date=request.due_date,
        created_at=now,
        updated_at=now,
    )
    bull_state.tasks[task_id] = task
    return {"status": "created", "task": task.model_dump(), "message": f"✅ Task: {task.title}"}


@app.get("/tasks")
def list_tasks(completed: bool = False):
    """List tasks"""
    tasks = [t.model_dump() for t in bull_state.tasks.values() if t.completed == completed]
    return {
        "tasks": tasks,
        "pending_count": len(bull_state.get_pending_tasks()),
        "completed_count": len([t for t in bull_state.tasks.values() if t.completed]),
    }


@app.put("/task/{task_id}")
def update_task(task_id: str, completed: bool = False):
    """Mark task as completed"""
    if task_id not in bull_state.tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    task = bull_state.tasks[task_id]
    task.completed = completed
    task.updated_at = get_ist_now().isoformat()
    return {"status": "updated", "task": task.model_dump()}


@app.delete("/task/{task_id}")
def delete_task(task_id: str):
    """Delete a task"""
    if task_id not in bull_state.tasks:
        raise HTTPException(status_code=404, detail="Task not found")
    task = bull_state.tasks.pop(task_id)
    return {"status": "deleted", "task": task.model_dump()}


# Reminder endpoints
@app.post("/reminder")
def create_reminder(request: ReminderRequest):
    """Create a reminder"""
    reminder_id = str(uuid.uuid4())
    now = get_ist_now().isoformat()
    reminder = Reminder(
        id=reminder_id,
        title=request.title,
        reminder_type=ReminderType(request.reminder_type or "one_time"),
        scheduled_time=request.scheduled_time,
        frequency=request.frequency,
        created_at=now,
        updated_at=now,
    )
    bull_state.reminders[reminder_id] = reminder
    return {"status": "created", "reminder": reminder.model_dump()}


@app.get("/reminders")
def list_reminders():
    """List reminders"""
    reminders = [r.model_dump() for r in bull_state.reminders.values()]
    return {
        "reminders": reminders,
        "enabled_count": len(bull_state.get_enabled_reminders()),
        "total_count": len(reminders),
    }


# Note endpoints
@app.post("/note")
def create_note(request: NoteRequest):
    """Save a note"""
    note_id = str(uuid.uuid4())
    now = get_ist_now().isoformat()
    note = Note(
        id=note_id,
        title=request.title,
        content=request.content,
        tags=request.tags or [],
        created_at=now,
        updated_at=now,
    )
    bull_state.notes[note_id] = note
    return {"status": "created", "note": note.model_dump()}


@app.get("/notes")
def list_notes(tag: Optional[str] = None):
    """List notes"""
    notes = [n.model_dump() for n in bull_state.notes.values()]
    if tag:
        notes = [n for n in notes if tag in n.get("tags", [])]
    return {"notes": notes, "total_count": len(bull_state.notes), "filtered_count": len(notes)}


# Finance endpoints
@app.post("/finance")
def log_finance(request: FinanceRequest):
    """Log a finance entry"""
    entry_id = str(uuid.uuid4())
    now = get_ist_now().isoformat()
    entry = FinanceEntry(
        id=entry_id,
        type_=request.type_,
        amount=request.amount,
        category=request.category,
        description=request.description,
        date=request.date or now.split("T")[0],
        created_at=now,
    )
    bull_state.finance_entries.append(entry)
    return {"status": "logged", "entry": entry.model_dump()}


@app.get("/finances")
def list_finances():
    """Get finance summary"""
    income = sum(e.amount for e in bull_state.finance_entries if e.type_ == "income")
    expense = sum(e.amount for e in bull_state.finance_entries if e.type_ == "expense")
    return {
        "entries": [e.model_dump() for e in bull_state.finance_entries],
        "summary": {
            "total_income": income,
            "total_expense": expense,
            "balance": income - expense,
            "currency": "INR",
        },
    }


@app.get("/state")
def get_state():
    """Export complete state (debug)"""
    return bull_state.to_dict()


# Coding endpoint
@app.post("/code")
def coding_assistance(request: CodingRequest):
    """
    Provide coding assistance (integration with LLM API needed for production)
    For now, returns a template response
    """
    language = request.language.lower()
    task = request.task
    task_type = request.task_type or "write"

    # Template response (integrate with Claude API or similar for real code generation)
    template_responses = {
        "write": f"🤖 I'll write {language} code for: {task}\n\n[Code will be generated by Claude API integration]",
        "debug": f"🐛 Debugging {language} code...\n\n[Debug analysis will be generated by Claude API]",
        "convert": f"🔄 Converting code to {language}...\n\n[Conversion will be generated by Claude API]",
        "review": f"👀 Reviewing {language} code for optimization...\n\n[Review suggestions will be generated by Claude API]",
        "explain": f"📚 Explaining {language} code...\n\n[Explanation will be generated by Claude API]",
    }

    return {
        "language": language,
        "task_type": task_type,
        "task": task,
        "response": template_responses.get(task_type, f"💻 Coding assistance ready for {language}"),
        "status": "ready_for_integration",
        "note": "Connect to Claude API or similar for actual code generation and analysis"
    }


# Search endpoint
@app.post("/search")
def search(request: SearchRequest):
    """
    Search the web (integration with real search engine needed for production)
    For now, returns a template response
    """
    query = request.query
    search_type = request.search_type or "general"

    # Template response (integrate with real search API like SearXNG, Google, or DuckDuckGo)
    return {
        "query": query,
        "search_type": search_type,
        "results": [
            {
                "title": f"Search results for: {query}",
                "snippet": "Web search integration coming soon. Configure with SearXNG, Google Custom Search, or DuckDuckGo API.",
                "url": f"https://duckduckgo.com/?q={query.replace(' ', '+')}",
                "source": "placeholder"
            }
        ],
        "summary": "🔍 Search integration ready. Connect to web search API for real results.",
        "status": "ready_for_integration"
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8001)
