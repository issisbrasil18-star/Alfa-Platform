#!/usr/bin/env bash
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

echo "================================================================="
echo "  Alfa-Platform Local Quickstart (PAPER_ONLY / RESEARCH)"
echo "================================================================="

# 1. Create virtual environment if absent
if [ ! -d ".venv" ]; then
    echo "[1/4] Creating virtual environment (.venv)..."
    python3 -m venv .venv
else
    echo "[1/4] Virtual environment (.venv) already exists."
fi

# 2. Activate venv and install dependencies
echo "[2/4] Activating .venv and installing requirements..."
source .venv/bin/activate
pip install --quiet --upgrade pip
if [ -f "modules/qsx-aos/requirements.txt" ]; then
    pip install --quiet -r modules/qsx-aos/requirements.txt
fi
pip install --quiet flask requests

# 3. Run test suites for available modules
echo "[3/4] Running pytest suites..."
TEST_DIRS=()
if [ -d "modules/qsx-aos/tests" ]; then
    TEST_DIRS+=("modules/qsx-aos/tests")
fi
if [ -d "backend" ]; then
    TEST_DIRS+=("backend")
fi
if [ -d "frontend" ]; then
    TEST_DIRS+=("frontend")
fi

if [ ${#TEST_DIRS[@]} -gt 0 ]; then
    echo "Running tests in: ${TEST_DIRS[*]}"
    PYTHONPATH="modules/qsx-aos:." pytest "${TEST_DIRS[@]}"
else
    echo "No test directories found to execute."
fi

echo "================================================================="
echo "  Tests finished."
echo "================================================================="

# 4. Handle --serve flag or print instructions
if [ "$1" == "--serve" ]; then
    echo "[4/4] Starting backend API with uvicorn..."
    export ALFA_EVENT_STORE_PATH="${ALFA_EVENT_STORE_PATH:-./alfa_events.db}"
    export PYTHONPATH="modules/qsx-aos:."
    exec uvicorn backend.api.app:app --host 127.0.0.1 --port 8000
else
    echo "[4/4] Non-interactive setup complete."
    echo ""
    echo "To run the platform services manually in separate terminals:"
    echo ""
    echo "  Terminal 1 (Backend API - Port 8000):"
    echo "    source .venv/bin/activate"
    echo "    export PYTHONPATH=modules/qsx-aos:."
    echo "    export ALFA_EVENT_STORE_PATH=./alfa_events.db"
    echo "    uvicorn backend.api.app:app --host 127.0.0.1 --port 8000"
    echo ""
    echo "  Terminal 2 (Frontend Dashboard - Port 5000):"
    echo "    source .venv/bin/activate"
    echo "    export BACKEND_URL=http://127.0.0.1:8000"
    echo "    export FLASK_SECRET_KEY=\$(python3 -c 'import os; print(os.urandom(32).hex())')"
    echo "    python3 frontend/dashboard/app.py"
    echo ""
    echo "Or run './run-local.sh --serve' to launch the backend API directly."
fi
