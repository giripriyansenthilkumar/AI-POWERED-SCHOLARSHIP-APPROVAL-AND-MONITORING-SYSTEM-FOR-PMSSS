#!/usr/bin/env bash
# ============================================================
# AI Approval Portal — Full Local Setup Script
# Sets up backend venv, installs deps, installs frontend deps
# ============================================================
set -euo pipefail

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
echo "📁 Project root: $PROJECT_ROOT"
echo ""

# ─── 1. System deps ─────────────────────────────────────────
echo "━━━ Step 1/5: System Dependencies ━━━"
if command -v brew &>/dev/null; then
    echo "Installing system libraries via Homebrew..."
    brew install --quiet poppler libmagic zbar cmake 2>/dev/null || true
    echo "✅ System deps ready"
else
    echo "⚠️  Homebrew not found. Install these manually:"
    echo "    poppler, libmagic, zbar, cmake"
fi
echo ""

# ─── 2. Python virtual environment ──────────────────────────
echo "━━━ Step 2/5: Python Virtual Environment ━━━"
cd "$PROJECT_ROOT/backend"
if [ ! -d "venv" ]; then
    echo "Creating virtual environment..."
    python3 -m venv venv
    echo "✅ Virtual environment created"
else
    echo "✅ Virtual environment already exists"
fi
echo ""

# ─── 3. Backend dependencies ────────────────────────────────
echo "━━━ Step 3/5: Backend Dependencies ━━━"
source venv/bin/activate
echo "Python: $(python --version)"
echo "Pip: $(pip --version)"
echo ""
echo "Installing base requirements first..."
pip install --upgrade pip setuptools wheel -q
pip install -r requirements/base.txt
echo "✅ Base requirements installed"
echo ""
echo "Installing ML requirements (this may take several minutes — torch is ~300MB)..."
pip install -r requirements/ml.txt 2>&1 | tail -20
echo "✅ ML requirements installed"
echo ""
echo "Installing dev requirements..."
pip install -r requirements/dev.txt
echo "✅ Dev requirements installed"
deactivate
echo ""

# ─── 4. Frontend dependencies ───────────────────────────────
echo "━━━ Step 4/5: Frontend Dependencies ━━━"
cd "$PROJECT_ROOT/frontend"
if [ ! -d "node_modules" ]; then
    echo "Installing npm packages..."
    npm install
    echo "✅ Frontend packages installed"
else
    echo "✅ node_modules already exists, running npm install to sync..."
    npm install
fi
echo ""

# ─── 5. Environment file ────────────────────────────────────
echo "━━━ Step 5/5: Environment Configuration ━━━"
cd "$PROJECT_ROOT"
if [ ! -f ".env" ]; then
    cp .env.example .env
    echo "✅ Created .env from .env.example"
    echo "   ⚠️  Review and update .env with your settings"
else
    echo "✅ .env already exists"
fi
echo ""

# ─── Summary ────────────────────────────────────────────────
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "🎉 Setup complete!"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""
echo "To start developing:"
echo ""
echo "  Backend (FastAPI):"
echo "    cd backend && source venv/bin/activate"
echo "    uvicorn app.main:app --reload --port 8000"
echo ""
echo "  Frontend (Vite):"
echo "    cd frontend && npm run dev"
echo ""
echo "  With Docker (full stack):"
echo "    docker-compose up --build"
echo ""
