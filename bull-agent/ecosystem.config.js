module.exports = {
  apps: [
    {
      name: 'bull-backend',
      script: './backend/venv/bin/uvicorn',
      args: 'main:app --host 0.0.0.0 --port 8001 --workers 4',
      cwd: __dirname,
      env: {
        NODE_ENV: 'production',
        PYTHONUNBUFFERED: 1,
        DATABASE_URL: 'postgresql://bull:password@localhost:5432/bull_agent',
        ENVIRONMENT: 'production',
      },
      instances: 1,
      exec_mode: 'cluster',
      max_memory_restart: '500M',
      merge_logs: true,
      autorestart: true,
      watch: false,
      max_restarts: 10,
      min_uptime: '10s',
    },
    {
      name: 'bull-frontend',
      script: 'npm',
      args: 'run start',
      cwd: __dirname + '/frontend',
      env: {
        NODE_ENV: 'production',
        NEXT_PUBLIC_API_BASE_URL: 'http://localhost:8001',
        PORT: 3001,
      },
      instances: 1,
      exec_mode: 'fork',
      max_memory_restart: '300M',
      merge_logs: true,
      autorestart: true,
      watch: false,
      max_restarts: 10,
      min_uptime: '10s',
    },
  ],

  deploy: {
    production: {
      user: 'deploy',
      host: 'your-server.com',
      ref: 'origin/main',
      repo: 'git@github.com:yourusername/bull-agent.git',
      path: '/var/www/bull-agent',
      'post-deploy': 'npm install && npm run build && pm2 start ecosystem.config.js --env production',
    },
  },
};
