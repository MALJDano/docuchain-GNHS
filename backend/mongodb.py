from pathlib import Path
from pymongo import MongoClient
import os

from config import _load_env_file, _BACKEND_DIR

_load_env_file(_BACKEND_DIR / ".env")
_load_env_file(_BACKEND_DIR / "env.txt")

MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/docuchain")

client = MongoClient(MONGO_URI)
db = client["docuchaindb-v2"]
