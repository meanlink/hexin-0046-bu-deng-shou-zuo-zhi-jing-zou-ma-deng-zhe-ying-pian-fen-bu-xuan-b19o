import os
import sys
from pathlib import Path

os.environ.setdefault("DATABASE_URL", "postgresql://hexin@127.0.0.1:1/hexin")
os.environ.setdefault("REDIS_URL", "redis://127.0.0.1:1/0")
os.environ.setdefault("PROJECT_ID", "hexin-0046")
os.environ.setdefault("JWT_SECRET", "test-only-jwt-secret-with-32-plus-chars")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
