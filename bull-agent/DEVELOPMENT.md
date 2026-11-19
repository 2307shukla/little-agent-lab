# Bull Agent - Development Guide

## Completed ✅

### Backend (FastAPI)
- Core API with 15+ endpoints
- System prompt with 9 capabilities
- Task, reminder, note, finance management
- Web search endpoint (ready for API integration)
- Coding assistant endpoint (ready for Claude API)
- Command processing with intent recognition
- In-memory state management
- CORS configured

### Frontend (React/Next.js)
- Mobile-first responsive design
- 8 main feature tabs
- Bottom navigation bar
- Real-time API integration
- Voice input support (Web Speech API)
- PWA manifest for installable app
- Dark mode support
- Animations & transitions
- Touch-optimized UI

### Database (PostgreSQL)
- 11 core tables with relationships
- Dashboard & finance summary views
- Audit logging
- Session management
- Settings & preferences
- 20+ optimized indexes
- Automatic timestamp triggers
- Cascading deletes

### Configuration
- Docker Compose setup
- Environment variables (.env.example)
- Next.js PWA config
- TypeScript strict mode
- Safe area insets for mobile
- Mobile viewport optimization

---

## To-Do - Next Phase 🚀

### 1. ORM Layer & Database Integration
```
- Create SQLAlchemy models (models.py)
- Map tables to Python classes
- Implement database connection pooling
- Create migration scripts (Alembic)
- Update backend endpoints to use database
- Add authentication middleware
```

### 2. API Integrations
```
Claude API (Coding Assistant):
- Integrate Claude API for code generation
- Implement code execution sandboxing
- Add error handling & streaming

Web Search:
- Integrate SearXNG or Google Custom Search
- Implement result caching
- Add search result formatting

Notifications (Optional):
- Firebase Cloud Messaging (FCM)
- Push notification service
```

### 3. Mobile Features
```
Offline Support:
- Service Worker implementation
- Local IndexedDB for data sync
- Sync queue for offline actions

Notifications:
- Browser push notifications
- In-app toast notifications
- Background sync for reminders

Gestures:
- Swipe to delete tasks
- Swipe to complete
- Pinch to zoom

Voice Input:
- Real-time transcription
- Voice command processing
- Audio response (text-to-speech)
```

### 4. Authentication & Security
```
- User registration endpoint
- Login with password hashing
- JWT token generation
- Session management
- Rate limiting
- CORS security
- Input validation
```

### 5. Advanced Features
```
- Real-time sync across devices
- Data export (JSON, CSV)
- Backup & restore
- Multi-device support
- Shared tasks/reminders (future)
- Analytics dashboard
- Performance monitoring
```

### 6. Testing
```
- Unit tests (FastAPI endpoints)
- Integration tests (API + DB)
- Frontend component tests
- E2E tests (mobile scenarios)
- Load testing
```

### 7. Performance Optimization
```
- Database query optimization
- API response caching
- Frontend bundle optimization
- Image compression
- CDN setup (for static assets)
- Database connection pooling
```

### 8. Deployment
```
Note: Deployment to Oracle Free VM deferred
When ready:
- Docker image build
- Database initialization
- SSL certificate setup
- Reverse proxy (Nginx)
- Monitoring & logging
- Backup automation
```

---

## Development Workflow

### Local Setup
```bash
# Install dependencies
cd bull-agent/backend && pip install -r requirements.txt
cd bull-agent/frontend && npm install

# Start database
docker-compose up postgres

# Run migrations
psql -U bull -d bull_agent -f backend/database.sql

# Start backend
python -m uvicorn backend.main:app --reload --port 8001

# Start frontend
npm run dev --port 3001
```

### Testing API
```bash
# Check health
curl http://localhost:8001/health

# View API docs
http://localhost:8001/docs

# Test a command
curl -X POST http://localhost:8001/command \
  -H "Content-Type: application/json" \
  -d '{"command": "Show pending"}'
```

### File Structure
```
bull-agent/
├── backend/
│   ├── main.py                 # FastAPI app + endpoints
│   ├── requirements.txt         # Python dependencies
│   ├── database.sql            # PostgreSQL schema
│   ├── models.py               # SQLAlchemy models (TODO)
│   ├── auth.py                 # Authentication (TODO)
│   └── integrations/           # API integrations (TODO)
│       ├── claude_api.py       # Claude API client
│       └── search_api.py       # Search integration
├── frontend/
│   ├── app/
│   │   ├── page.tsx            # Main app component
│   │   ├── page.css            # Styles
│   │   ├── globals.css         # Global styles
│   │   └── layout.tsx          # Layout wrapper
│   ├── public/
│   │   ├── manifest.json       # PWA manifest
│   │   └── icons/              # App icons
│   ├── package.json            # Dependencies
│   ├── next.config.js          # Next.js config
│   └── tsconfig.json           # TypeScript config
├── docker-compose.yml          # Docker setup
├── .env.example                # Environment template
├── README.md                   # Main documentation
├── QUICKSTART.md              # Quick start guide
└── DEVELOPMENT.md             # This file
```

---

## Key Technologies

**Backend:**
- FastAPI 0.104+
- Python 3.11+
- PostgreSQL 13+
- SQLAlchemy ORM (TODO)
- Pydantic validation
- Uvicorn ASGI server

**Frontend:**
- Next.js 15.5
- React 19
- TypeScript 5.8
- CSS3 (no framework, mobile-first)
- Web APIs (Speech Recognition, IndexedDB)
- PWA (next-pwa)

**Database:**
- PostgreSQL 13+
- UUID primary keys
- JSONB fields
- Views & triggers
- Full-text search ready

---

## Performance Targets

- **API Response:** <200ms (p95)
- **UI Interaction:** 60fps (60ms frame budget)
- **Frontend Bundle:** <100KB gzipped
- **Database Query:** <100ms (p95)
- **Voice Input:** 2-3s transcription + response

---

## Security Checklist

- [ ] Authentication middleware
- [ ] Password hashing (bcrypt/argon2)
- [ ] JWT token expiration
- [ ] Rate limiting
- [ ] SQL injection prevention (SQLAlchemy)
- [ ] XSS protection
- [ ] CSRF tokens
- [ ] CORS configuration
- [ ] Environment variable management
- [ ] Audit logging
- [ ] Data encryption at rest (future)
- [ ] HTTPS/TLS (production)

---

## Monitoring & Logging

**Recommended Tools:**
- Sentry for error tracking
- Prometheus for metrics
- ELK Stack for logging (future)
- Grafana for dashboards (future)

---

## Contributing

When adding new features:
1. Create feature branch: `git checkout -b feature/name`
2. Make changes in backend AND frontend together
3. Add tests for new endpoints
4. Update documentation
5. Create pull request with:
   - Description of changes
   - Testing notes
   - Screenshots (for UI changes)

---

## Useful Commands

```bash
# Format code
black backend/
prettier --write frontend/

# Run linter
flake8 backend/
eslint frontend/

# Type checking
mypy backend/
tsc frontend/ --noEmit

# Database backup
pg_dump bull_agent > backup.sql

# Database restore
psql bull_agent < backup.sql
```

---

**Last Updated:** 2026-11-19  
**Version:** 1.0.0  
**Status:** Beta (Ready for local testing)
