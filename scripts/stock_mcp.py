"""Absolute-path stdio entrypoint for clients that cannot set cwd."""
import os
from pathlib import Path
import sys

PROJECT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_DIR))
os.chdir(PROJECT_DIR)

from app.mcp_server import main

if __name__ == "__main__":
    main()
