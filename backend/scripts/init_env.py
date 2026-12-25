"""Create backend/.env from .env.example with a fresh encryption key. Never touches an existing .env."""

from pathlib import Path

from cryptography.fernet import Fernet

root = Path(__file__).resolve().parents[1]
target = root / ".env"
if target.exists():
    print(".env already exists, keeping it.")
else:
    text = (root / ".env.example").read_text(encoding="utf-8")
    line = "QUERYCRAFT_ENCRYPTION_KEY="
    target.write_text(text.replace(line, line + Fernet.generate_key().decode(), 1), encoding="utf-8")
    print("Created .env with a new encryption key. Back this file up; stored credentials need it.")
