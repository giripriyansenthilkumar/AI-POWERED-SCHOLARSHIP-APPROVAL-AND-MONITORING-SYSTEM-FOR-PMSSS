#!/usr/bin/env bash
# ============================================================
# AI Approval Portal — System Dependencies Setup (macOS)
# Run this BEFORE pip install
# ============================================================
set -euo pipefail

echo "🔧 Installing system dependencies via Homebrew..."

# Required by pdf2image
brew install --quiet poppler

# Required by python-magic
brew install --quiet libmagic

# Required by pyzbar (QR/barcode decoding)
brew install --quiet zbar

# Required by OpenCV
brew install --quiet cmake

# Required by PostgreSQL client (asyncpg)
brew install --quiet postgresql@16 || true

# Optional: Redis & PostgreSQL for local dev (skip if using Docker)
# brew install redis postgresql@16

echo ""
echo "✅ System dependencies installed."
echo ""
echo "Next steps:"
echo "  cd backend"
echo "  conda activate env"
echo "  pip install -r requirements.txt"
