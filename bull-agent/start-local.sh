#!/bin/bash

# Bull Agent - Local Testing Setup (One Command)
# Run this once to set everything up

set -e

echo "🐂 Bull Agent - Local Testing Setup"
echo "=================================="

# Colors
GREEN='\033[0;32m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# Check prerequisites
echo -e "${BLUE}✓ Checking prerequisites...${NC}"
command -v python3 >/dev/null || { echo "❌ Python 3 not found"; exit 1; }
command -v npm >/dev/null || { echo "❌ Node.js/npm not found"; exit 1; }
echo -e "${GREEN}✓ Python and Node.js found${NC}"

# Backend Setup
echo -e "\n${BLUE}Setting up Backend...${NC}"
cd backend

if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
fi

echo "Activating venv..."
source venv/bin/activate 2>/dev/null || . venv/Scripts/activate 2>/dev/null

echo "Installing dependencies..."
pip install -q -r requirements.txt

echo -e "${GREEN}✓ Backend ready${NC}"

# Create .env if not exists
if [ ! -f ".env" ]; then
    echo "Creating .env file..."
    cp ../.env.example .env 2>/dev/null || cat > .env << 'EOF'
DATABASE_URL=sqlite:///bull_agent.db
NEXT_PUBLIC_API_BASE_URL=http://localhost:8001
ENVIRONMENT=development
EOF
fi

cd ..

# Frontend Setup
echo -e "\n${BLUE}Setting up Frontend...${NC}"
cd frontend

if [ ! -d "node_modules" ]; then
    echo "Installing npm dependencies..."
    npm install -q
fi

echo -e "${GREEN}✓ Frontend ready${NC}"

# Create .env.local if not exists
if [ ! -f ".env.local" ]; then
    echo "Creating .env.local..."
    echo "NEXT_PUBLIC_API_BASE_URL=http://localhost:8001" > .env.local
fi

cd ..

# Summary
echo -e "\n${GREEN}✅ Setup Complete!${NC}\n"

echo "🚀 To run Bull Agent locally:"
echo ""
echo "Terminal 1 - Backend:"
echo "  cd bull-agent/backend"
echo "  source venv/bin/activate  # or venv\\Scripts\\activate on Windows"
echo "  python -m uvicorn main:app --reload --port 8001"
echo ""
echo "Terminal 2 - Frontend:"
echo "  cd bull-agent/frontend"
echo "  npm run dev"
echo ""
echo "Then open: http://localhost:3001"
echo ""
echo "API Docs: http://localhost:8001/docs"
echo ""
echo "🐂 Bull Agent is ready for testing!"
