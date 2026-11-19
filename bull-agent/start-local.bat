@echo off
REM Bull Agent - Local Testing Setup (Windows)

echo.
echo 🐂 Bull Agent - Local Testing Setup
echo ===================================

REM Check Python
python --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Python not found. Install from python.org
    exit /b 1
)
echo ✓ Python found

REM Check Node.js
node --version >nul 2>&1
if errorlevel 1 (
    echo ❌ Node.js not found. Install from nodejs.org
    exit /b 1
)
echo ✓ Node.js found

REM Backend Setup
echo.
echo Setting up Backend...
cd backend

if not exist "venv" (
    echo Creating virtual environment...
    python -m venv venv
)

echo Activating venv...
call venv\Scripts\activate.bat

echo Installing dependencies...
pip install -q -r requirements.txt

if not exist ".env" (
    echo Creating .env file...
    (
        echo DATABASE_URL=sqlite:///bull_agent.db
        echo NEXT_PUBLIC_API_BASE_URL=http://localhost:8001
        echo ENVIRONMENT=development
    ) > .env
)

echo ✓ Backend ready
cd ..

REM Frontend Setup
echo.
echo Setting up Frontend...
cd frontend

if not exist "node_modules" (
    echo Installing npm dependencies...
    call npm install -q
)

if not exist ".env.local" (
    echo Creating .env.local...
    echo NEXT_PUBLIC_API_BASE_URL=http://localhost:8001 > .env.local
)

echo ✓ Frontend ready
cd ..

REM Summary
echo.
echo ✅ Setup Complete!
echo.
echo 🚀 To run Bull Agent locally:
echo.
echo Terminal 1 - Backend:
echo   cd bull-agent\backend
echo   venv\Scripts\activate.bat
echo   python -m uvicorn main:app --reload --port 8001
echo.
echo Terminal 2 - Frontend:
echo   cd bull-agent\frontend
echo   npm run dev
echo.
echo Then open: http://localhost:3001
echo.
echo API Docs: http://localhost:8001/docs
echo.
echo 🐂 Bull Agent is ready for testing!
echo.
pause
