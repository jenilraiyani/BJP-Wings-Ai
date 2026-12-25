import json
import os
import sqlite3
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from cryptography.fernet import Fernet

# Must be set before the app is imported so tests never touch real data.
_tmp = tempfile.mkdtemp(prefix="querycraft-test-")
os.environ["QUERYCRAFT_DATA_DIR"] = _tmp
os.environ["QUERYCRAFT_DATABASE_URL"] = ""
os.environ["QUERYCRAFT_ENCRYPTION_KEY"] = Fernet.generate_key().decode()
os.environ["QUERYCRAFT_ALLOWED_HOSTS"] = "testserver"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def voter_db(tmp_path) -> Path:
    path = tmp_path / "voters.db"
    db = sqlite3.connect(path)
    db.executescript("""
        CREATE TABLE booths (booth_id INTEGER PRIMARY KEY, booth_name TEXT);
        CREATE TABLE voters (voter_id INTEGER PRIMARY KEY, name TEXT, father_name TEXT, surname TEXT, age INTEGER,
            phone TEXT, booth_id INTEGER REFERENCES booths(booth_id));
        CREATE VIEW adults AS SELECT voter_id, name FROM voters WHERE age >= 18;
        INSERT INTO booths VALUES (1, 'North'), (2, 'South');
        INSERT INTO voters VALUES (1,'Asha','Ram','Patel',30,'111',1), (2,'Kiran','Ram','Shah',45,'222',1),
            (3,'Hetal','Mohan','Patel',22,'333',2);
    """)
    db.close()
    return path


@pytest.fixture
def project(client, request):
    row = client.post("/api/projects", json={"name": request.node.name[:110]}).json()
    yield f"/api/projects/{row['id']}"
    client.delete(f"/api/projects/{row['id']}")


@pytest.fixture
def connection(client, project, voter_db):
    row = client.post(f"{project}/connections",
                      json={"name": "Voters", "db_type": "sqlite", "database": str(voter_db)}).json()
    assert client.post(f"{project}/connections/{row['id']}/schema/refresh").status_code == 200
    return row["id"]


@pytest.fixture
def llm():
    """Test double for an OpenAI-compatible server. Replies come from the `replies` list."""
    state = type("State", (), {"replies": [], "requests": [], "status": 200})()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state.requests.append({"body": body, "auth": self.headers.get("Authorization")})
            if state.status != 200:
                payload = {"error": {"message": f"bad key {self.headers.get('Authorization')}"}}
            else:
                reply = state.replies.pop(0)
                text = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
                payload = {"choices": [{"message": {"content": text}}]}
            data = json.dumps(payload).encode()
            self.send_response(state.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state.url = f"http://127.0.0.1:{server.server_port}/v1"
    yield state
    server.shutdown()


@pytest.fixture
def model(client, project, llm):
    row = client.post(f"{project}/models", json={"name": "Stub", "provider": "openai", "model_name": "stub",
                                                 "endpoint": llm.url, "api_key": "sk-secret-123"}).json()
    client.post(f"{project}/models/{row['id']}/activate")
    return row["id"]
