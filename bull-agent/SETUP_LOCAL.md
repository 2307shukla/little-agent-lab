# Bull Agent - Local Setup (No Docker)

## Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- **PostgreSQL 13+** (or alternative DB)
- **Git**

---

## 🔧 Backend Setup

### 1. Create Virtual Environment

```bash
cd bull-agent/backend

# Create venv
python -m venv venv

# Activate venv
# On Linux/Mac:
source venv/bin/activate
# On Windows:
venv\Scripts\activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

### 3. Create `.env` File

```bash
cp .env.example .env
```

Edit `.env` with your settings:
```
DATABASE_URL=postgresql://user:password@localhost:5432/bull_agent
CLAUDE_API_KEY=sk-ant-...
NEXT_PUBLIC_API_BASE_URL=http://localhost:8001
```

### 4. Initialize Database

**Option A: PostgreSQL**
```bash
# Create database
psql -U postgres -c "CREATE DATABASE bull_agent;"
psql -U postgres -c "CREATE USER bull WITH PASSWORD 'bull_password';"
psql -U postgres -c "ALTER ROLE bull CREATEDB;"

# Load schema
psql -U bull -d bull_agent -f backend/database.sql
```

**Option B: MySQL**
```bash
mysql -u root -p
> CREATE DATABASE bull_agent;
> CREATE USER 'bull'@'localhost' IDENTIFIED BY 'bull_password';
> GRANT ALL PRIVILEGES ON bull_agent.* TO 'bull'@'localhost';
```

**Option C: SQLite (simplest)**
```bash
# Just set in .env:
DATABASE_URL=sqlite:///bull_agent.db
# SQLAlchemy creates it automatically
```

### 5. Run Backend

```bash
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

Backend running at: **http://localhost:8001**  
API docs at: **http://localhost:8001/docs**

---

## 📱 Frontend Setup

### 1. Install Dependencies

```bash
cd bull-agent/frontend
npm install
```

### 2. Create `.env.local`

```bash
NEXT_PUBLIC_API_BASE_URL=http://localhost:8001
```

### 3. Run Frontend

```bash
npm run dev
```

Frontend running at: **http://localhost:3001**

---

## 🗄️ Database Options

### PostgreSQL (Recommended)
```bash
# Install
# macOS: brew install postgresql
# Linux: sudo apt-get install postgresql
# Windows: Download from postgresql.org

# Start service
# macOS: brew services start postgresql
# Linux: sudo systemctl start postgresql
# Windows: Use PostgreSQL installer

# Create database
psql -U postgres
> CREATE DATABASE bull_agent;
```

### MySQL
```bash
# Install
# macOS: brew install mysql
# Linux: sudo apt-get install mysql-server
# Windows: Download from mysql.com

# Start service
# macOS: brew services start mysql
# Linux: sudo systemctl start mysql
# Windows: Use MySQL installer

# Create database
mysql -u root -p
> CREATE DATABASE bull_agent;
```

### SQLite (Easiest - Local File)
```bash
# No installation needed!
# SQLAlchemy creates automatically
# Data stored in bull_agent.db file
```

---

## 🚀 Production Setup

### Option 1: Systemd (Linux)

**Create `/etc/systemd/system/bull-agent.service`:**
```ini
[Unit]
Description=Bull Agent Backend
After=network.target

[Service]
Type=notify
User=www-data
WorkingDirectory=/opt/bull-agent/backend
Environment="PATH=/opt/bull-agent/backend/venv/bin"
Environment="DATABASE_URL=postgresql://bull:password@localhost/bull_agent"
ExecStart=/opt/bull-agent/backend/venv/bin/uvicorn main:app --host 0.0.0.0 --port 8001
Restart=always

[Install]
WantedBy=multi-user.target
```

**Enable and start:**
```bash
sudo systemctl daemon-reload
sudo systemctl enable bull-agent
sudo systemctl start bull-agent
sudo systemctl status bull-agent
```

### Option 2: PM2 (Node.js style)

```bash
# Install PM2
npm install -g pm2

# Create ecosystem.config.js
pm2 start ecosystem.config.js

# View logs
pm2 logs bull-agent
```

**ecosystem.config.js:**
```javascript
module.exports = {
  apps: [
    {
      name: "bull-backend",
      script: "uvicorn",
      args: "main:app --host 0.0.0.0 --port 8001",
      cwd: "bull-agent/backend",
      env: {
        DATABASE_URL: "postgresql://bull:password@localhost/bull_agent"
      }
    },
    {
      name: "bull-frontend",
      script: "npm",
      args: "run start",
      cwd: "bull-agent/frontend",
      env: {
        NEXT_PUBLIC_API_BASE_URL: "http://localhost:8001"
      }
    }
  ]
};
```

### Option 3: Nginx Reverse Proxy

**Create `/etc/nginx/sites-available/bull-agent`:**
```nginx
upstream backend {
    server localhost:8001;
}

upstream frontend {
    server localhost:3001;
}

server {
    listen 80;
    server_name yourdomain.com;

    location /api/ {
        proxy_pass http://backend/;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location / {
        proxy_pass http://frontend;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

**Enable:**
```bash
sudo ln -s /etc/nginx/sites-available/bull-agent /etc/nginx/sites-enabled/
sudo nginx -t
sudo systemctl restart nginx
```

---

## 📋 Checklist

- [ ] Python 3.11+ installed
- [ ] Node.js 18+ installed
- [ ] Database installed (PostgreSQL/MySQL/SQLite)
- [ ] Backend venv created
- [ ] Dependencies installed
- [ ] `.env` file created
- [ ] Database initialized
- [ ] Backend running on :8001
- [ ] Frontend running on :3001
- [ ] Can access http://localhost:3001

---

## 🔧 Troubleshooting

**Backend won't start:**
```bash
# Check if port 8001 is in use
lsof -i :8001
# Kill process
kill -9 <PID>
```

**Database connection error:**
```bash
# Check connection string
echo $DATABASE_URL

# Test connection
psql $DATABASE_URL -c "SELECT 1"
```

**Frontend won't load API:**
```bash
# Check NEXT_PUBLIC_API_BASE_URL
cat .env.local

# Check backend is running
curl http://localhost:8001/health
```

---

## 📚 Next Steps

1. Run both backend and frontend
2. Test features at http://localhost:3001
3. For production, use Systemd or PM2
4. Set up Nginx reverse proxy
5. Configure SSL/HTTPS (Let's Encrypt)

---

**Ready to run Bull Agent locally!** 🐂
