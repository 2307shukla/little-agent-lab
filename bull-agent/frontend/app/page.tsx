'use client';

import { useEffect, useRef, useState } from 'react';
import './page.css';

type Tab = 'home' | 'tasks' | 'reminders' | 'notes' | 'finance' | 'search' | 'code' | 'command';

type Task = {
  id: string;
  title: string;
  priority: 'urgent' | 'normal' | 'low';
  due_date?: string;
  completed: boolean;
};

type Reminder = {
  id: string;
  title: string;
  scheduled_time?: string;
  enabled: boolean;
};

type Note = {
  id: string;
  title: string;
  content: string;
  tags?: string[];
};

type FinanceEntry = {
  id: string;
  type: 'income' | 'expense';
  amount: number;
  category: string;
};

const API = process.env.NEXT_PUBLIC_API_BASE_URL || 'http://localhost:8001';

export default function BullApp() {
  const [tab, setTab] = useState<Tab>('home');
  const [tasks, setTasks] = useState<Task[]>([]);
  const [reminders, setReminders] = useState<Reminder[]>([]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [finances, setFinances] = useState<{ summary: any }>({ summary: {} });
  const [status, setStatus] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [commandInput, setCommandInput] = useState('');
  const [commandResponse, setCommandResponse] = useState('');
  const [voiceActive, setVoiceActive] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  // Scroll to bottom
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [commandResponse]);

  // Load initial data
  useEffect(() => {
    loadStatus();
  }, []);

  // Auto-load data when tab changes
  useEffect(() => {
    if (tab === 'home') loadStatus();
    if (tab === 'tasks') loadTasks();
    if (tab === 'reminders') loadReminders();
    if (tab === 'notes') loadNotes();
    if (tab === 'finance') loadFinances();
  }, [tab]);

  async function loadStatus() {
    try {
      const res = await fetch(`${API}/status`);
      const data = await res.json();
      setStatus(data);
    } catch (err) {
      console.error('Failed to load status:', err);
    }
  }

  async function loadTasks() {
    try {
      const res = await fetch(`${API}/tasks`);
      const data = await res.json();
      setTasks(data.tasks);
    } catch (err) {
      console.error('Failed to load tasks:', err);
    }
  }

  async function loadReminders() {
    try {
      const res = await fetch(`${API}/reminders`);
      const data = await res.json();
      setReminders(data.reminders);
    } catch (err) {
      console.error('Failed to load reminders:', err);
    }
  }

  async function loadNotes() {
    try {
      const res = await fetch(`${API}/notes`);
      const data = await res.json();
      setNotes(data.notes);
    } catch (err) {
      console.error('Failed to load notes:', err);
    }
  }

  async function loadFinances() {
    try {
      const res = await fetch(`${API}/finances`);
      const data = await res.json();
      setFinances(data);
    } catch (err) {
      console.error('Failed to load finances:', err);
    }
  }

  async function completeTask(taskId: string) {
    try {
      await fetch(`${API}/task/${taskId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ completed: true }),
      });
      loadTasks();
      loadStatus();
    } catch (err) {
      console.error('Failed to complete task:', err);
    }
  }

  async function handleCommand(e: React.FormEvent) {
    e.preventDefault();
    if (!commandInput.trim()) return;

    setLoading(true);
    try {
      const res = await fetch(`${API}/command`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command: commandInput }),
      });
      const data = await res.json();
      setCommandResponse(data.response);
      setCommandInput('');
    } catch (err) {
      setCommandResponse(`❌ Error: ${err instanceof Error ? err.message : 'Unknown error'}`);
    } finally {
      setLoading(false);
    }
  }

  async function startVoiceCommand() {
    if (!('webkitSpeechRecognition' in window) && !('SpeechRecognition' in window)) {
      alert('Voice input not supported on this device');
      return;
    }

    setVoiceActive(true);
    const SpeechRecognition = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    const recognition = new SpeechRecognition();

    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.language = 'en-IN';

    recognition.onresult = (event: any) => {
      let transcript = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        transcript += event.results[i][0].transcript;
      }
      setCommandInput(transcript);
      setVoiceActive(false);
    };

    recognition.onerror = () => {
      setVoiceActive(false);
      alert('Voice input failed. Try typing instead.');
    };

    recognition.start();
  }

  const getPriorityEmoji = (priority: string) => {
    switch (priority) {
      case 'urgent':
        return '🔴';
      case 'low':
        return '🟢';
      default:
        return '🟡';
    }
  };

  return (
    <div className="bull-app">
      {/* Header */}
      <header className="bull-header">
        <div className="bull-header-content">
          <h1>🐂 Bull</h1>
          <p className="bull-subtitle">Personal Assistant</p>
        </div>
        {status && (
          <div className="bull-status-badge">
            <span className="bull-urgent-count">{status.urgent_tasks}</span>
            <span className="bull-status-label">Urgent</span>
          </div>
        )}
      </header>

      {/* Main Content */}
      <main className="bull-main">
        {/* Home Tab */}
        {tab === 'home' && status && (
          <div className="bull-home">
            <h2>Welcome, Abhi 🌅</h2>
            <div className="bull-stats">
              <div className="bull-stat-card urgent">
                <div className="bull-stat-value">{status.pending_tasks}</div>
                <div className="bull-stat-label">Tasks</div>
                {status.urgent_tasks > 0 && <div className="bull-urgent-badge">{status.urgent_tasks} urgent</div>}
              </div>
              <div className="bull-stat-card">
                <div className="bull-stat-value">{status.enabled_reminders}</div>
                <div className="bull-stat-label">Reminders</div>
              </div>
              <div className="bull-stat-card">
                <div className="bull-stat-value">{status.total_notes}</div>
                <div className="bull-stat-label">Notes</div>
              </div>
              <div className="bull-stat-card">
                <div className="bull-stat-value">₹{(finances.summary?.balance || 0).toFixed(0)}</div>
                <div className="bull-stat-label">Balance</div>
              </div>
            </div>

            <div className="bull-quick-actions">
              <button className="bull-action-btn" onClick={() => setTab('tasks')}>
                ✅ Tasks
              </button>
              <button className="bull-action-btn" onClick={() => setTab('reminders')}>
                ⏰ Reminders
              </button>
              <button className="bull-action-btn" onClick={() => setTab('notes')}>
                📝 Notes
              </button>
              <button className="bull-action-btn" onClick={() => setTab('finance')}>
                💰 Finance
              </button>
            </div>
          </div>
        )}

        {/* Tasks Tab */}
        {tab === 'tasks' && (
          <div className="bull-section">
            <h2>✅ Tasks</h2>
            {tasks.length === 0 ? (
              <p className="bull-empty">No tasks yet. Use command or add one.</p>
            ) : (
              <div className="bull-task-list">
                {tasks
                  .filter((t) => !t.completed)
                  .map((task) => (
                    <div key={task.id} className="bull-task-card">
                      <div className="bull-task-header">
                        <span className="bull-priority">{getPriorityEmoji(task.priority)}</span>
                        <span className="bull-task-title">{task.title}</span>
                      </div>
                      {task.due_date && <div className="bull-task-due">📅 {task.due_date}</div>}
                      <button className="bull-btn-complete" onClick={() => completeTask(task.id)}>
                        ✓ Done
                      </button>
                    </div>
                  ))}
              </div>
            )}
          </div>
        )}

        {/* Reminders Tab */}
        {tab === 'reminders' && (
          <div className="bull-section">
            <h2>⏰ Reminders</h2>
            {reminders.length === 0 ? (
              <p className="bull-empty">No reminders. Add one with a command.</p>
            ) : (
              <div className="bull-list">
                {reminders.map((r) => (
                  <div key={r.id} className="bull-item">
                    <h4>{r.title}</h4>
                    <p>{r.scheduled_time || 'No time set'}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Notes Tab */}
        {tab === 'notes' && (
          <div className="bull-section">
            <h2>📝 Notes</h2>
            {notes.length === 0 ? (
              <p className="bull-empty">No notes. Save one now.</p>
            ) : (
              <div className="bull-list">
                {notes.map((n) => (
                  <div key={n.id} className="bull-item">
                    <h4>{n.title}</h4>
                    <p>{n.content.substring(0, 80)}...</p>
                    {n.tags && n.tags.length > 0 && (
                      <div className="bull-tags">
                        {n.tags.map((tag) => (
                          <span key={tag} className="bull-tag">
                            #{tag}
                          </span>
                        ))}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Finance Tab */}
        {tab === 'finance' && (
          <div className="bull-section">
            <h2>💰 Finance</h2>
            {finances.summary && (
              <div className="bull-finance-summary">
                <div className="bull-finance-row">
                  <span>Income</span>
                  <span className="bull-income">₹{(finances.summary.total_income || 0).toFixed(2)}</span>
                </div>
                <div className="bull-finance-row">
                  <span>Expense</span>
                  <span className="bull-expense">₹{(finances.summary.total_expense || 0).toFixed(2)}</span>
                </div>
                <div className="bull-finance-row bull-balance">
                  <span>Balance</span>
                  <span>₹{(finances.summary.balance || 0).toFixed(2)}</span>
                </div>
              </div>
            )}
          </div>
        )}

        {/* Search Tab */}
        {tab === 'search' && (
          <div className="bull-section">
            <h2>🔍 Search</h2>
            <p className="bull-info">Web search integration ready. Try: "Search tech news" or "Find best laptop under ₹50000"</p>
            <form onSubmit={(e) => { e.preventDefault(); handleCommand(e); }} className="bull-search-form">
              <input
                type="text"
                value={commandInput}
                onChange={(e) => setCommandInput(e.target.value)}
                placeholder="Search anything..."
              />
              <button type="submit">🔍 Search</button>
            </form>
          </div>
        )}

        {/* Code Tab */}
        {tab === 'code' && (
          <div className="bull-section">
            <h2>💻 Code Assistant</h2>
            <p className="bull-info">Get code in any language. Try: "Write Python code for fibonacci" or "Debug this JavaScript"</p>
            <form onSubmit={handleCommand} className="bull-code-form">
              <input
                type="text"
                value={commandInput}
                onChange={(e) => setCommandInput(e.target.value)}
                placeholder="Ask for code..."
              />
              <button type="submit">Generate</button>
            </form>
            {commandResponse && (
              <div className="bull-response">
                <pre>{commandResponse}</pre>
              </div>
            )}
          </div>
        )}

        {/* Command Tab */}
        {tab === 'command' && (
          <div className="bull-section">
            <h2>💬 Command Center</h2>
            <div className="bull-command-interface">
              <form onSubmit={handleCommand} className="bull-command-form">
                <input
                  type="text"
                  value={commandInput}
                  onChange={(e) => setCommandInput(e.target.value)}
                  placeholder="Type a command..."
                  disabled={loading || voiceActive}
                />
                <button type="submit" disabled={loading}>
                  {loading ? '⏳' : '📤'}
                </button>
                <button
                  type="button"
                  className={`bull-voice-btn ${voiceActive ? 'active' : ''}`}
                  onClick={startVoiceCommand}
                  disabled={loading}
                >
                  {voiceActive ? '🎤' : '🎙️'}
                </button>
              </form>
              {commandResponse && (
                <div className="bull-response-box">
                  <div className="bull-response-text">{commandResponse}</div>
                </div>
              )}
              <div ref={messagesEndRef} />
            </div>
          </div>
        )}
      </main>

      {/* Bottom Navigation */}
      <nav className="bull-nav">
        <button
          className={`bull-nav-btn ${tab === 'home' ? 'active' : ''}`}
          onClick={() => setTab('home')}
        >
          🏠
        </button>
        <button
          className={`bull-nav-btn ${tab === 'tasks' ? 'active' : ''}`}
          onClick={() => setTab('tasks')}
        >
          ✅
        </button>
        <button
          className={`bull-nav-btn ${tab === 'reminders' ? 'active' : ''}`}
          onClick={() => setTab('reminders')}
        >
          ⏰
        </button>
        <button
          className={`bull-nav-btn ${tab === 'notes' ? 'active' : ''}`}
          onClick={() => setTab('notes')}
        >
          📝
        </button>
        <button
          className={`bull-nav-btn ${tab === 'finance' ? 'active' : ''}`}
          onClick={() => setTab('finance')}
        >
          💰
        </button>
        <button
          className={`bull-nav-btn ${tab === 'search' ? 'active' : ''}`}
          onClick={() => setTab('search')}
        >
          🔍
        </button>
        <button
          className={`bull-nav-btn ${tab === 'code' ? 'active' : ''}`}
          onClick={() => setTab('code')}
        >
          💻
        </button>
        <button
          className={`bull-nav-btn ${tab === 'command' ? 'active' : ''}`}
          onClick={() => setTab('command')}
        >
          💬
        </button>
      </nav>
    </div>
  );
}
