"""Pytest configuration for DocuVault AI."""

import os
import sys
from pathlib import Path

# Force isolated offline test defaults regardless of local .env
os.environ["DEMO_MODE"] = "true"
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./test_docuvault.db"
os.environ["QDRANT_URL"] = ""
os.environ["QDRANT_LOCAL_PATH"] = ":memory:"

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
