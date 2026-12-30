import time

import pytest

from app.ai.inference import parse_answer
from app.database.models import Connection, ModelConfig
from app.database.session import SessionLocal

GOOD = {"status": "ok", "understanding": "All names", "sql": "SELECT name FROM voters", "explanation": "Reads names"}


def generate(client, project, connection, question="Show all names", **extra):
    return client.post(f"{project}/query/generate", json={"connection_id": connection, "question": question, **extra})


# --- connections and secrets ---

def test_failed_connection_is_reported_honestly(client, project, tmp_path):
    missing = {"name": "x", "db_type": "sqlite", "database": str(tmp_path / "missing.db")}
    assert client.post(f"{project}/connections/test", json=missing).json()["ok"] is False
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"this is not a database file at all" * 50)
    result = client.post(f"{project}/connections/test", json={**missing, "database": str(junk)}).json()
    assert result["ok"] is False


def test_passwords_and_keys_are_encrypted_and_never_returned(client, project, model):
    body = {"name": "pg", "db_type": "postgresql", "host": "127.0.0.1", "port": 1, "database": "d",
            "username": "u", "password": "hunter2-secret"}
    created = client.post(f"{project}/connections", json=body)
    assert created.json()["has_password"] is True
    tested = client.post(f"{project}/connections/{created.json()['id']}/test")
    assert tested.json()["ok"] is False
    listing = client.get(f"{project}/connections").text + client.get(f"{project}/models").text
    assert "hunter2" not in created.text + tested.text + listing and "sk-secret" not in listing
    with SessionLocal() as db:
        assert "hunter2" not in db.get(Connection, created.json()["id"]).password_enc
        assert "sk-secret" not in db.get(ModelConfig, model).api_key_enc
    invalid = client.post(f"{project}/connections", json={**body, "port": 99999999})
    assert invalid.status_code == 422 and "hunter2" not in invalid.text


def test_stored_secret_is_dropped_when_the_target_changes(client, project, model, llm):
    pg = {"name": "pg", "db_type": "postgresql", "host": "a", "database": "d", "username": "u"}
    row = client.post(f"{project}/connections", json={**pg, "password": "p"}).json()
    url = f"{project}/connections/{row['id']}"
    assert client.put(url, json={**pg, "name": "renamed"}).json()["has_password"] is True
    assert client.put(url, json={**pg, "host": "evil"}).json()["has_password"] is False
    changed = client.put(f"{project}/models/{model}", json={
        "name": "m", "provider": "openai", "model_name": "m", "endpoint": "http://evil.example/v1"}).json()
    assert changed["has_api_key"] is False


def test_provider_errors_do_not_leak_the_key(client, project, connection, model, llm):
    llm.status = 401
    result = generate(client, project, connection)
    assert result.json()["status"] == "error" and "sk-secret" not in result.text


# --- schema ---

def test_schema_import_and_annotations_survive_refresh(client, project, connection):
    url = f"{project}/connections/{connection}/schema"
    tables = {t["name"]: t for t in client.get(url).json()["tables"]}
    assert tables["adults"]["kind"] == "view"
    assert tables["voters"]["foreign_keys"][0]["ref_table"] == "booths"
    assert tables["voters"]["primary_key"] == ["voter_id"]
    assert "Asha" not in client.get(url).text
    client.patch(f"{url}/annotations", json={"changes": [
        {"table": "voters", "description": "People"}, {"table": "voters", "column": "phone", "selected": False}]})
    voters = next(t for t in client.post(f"{url}/refresh").json()["tables"] if t["name"] == "voters")
    assert voters["description"] == "People"
    assert next(c for c in voters["columns"] if c["name"] == "phone")["selected"] is False
    exported = client.get(f"{url}/export").json()
    assert client.post(f"{url}/import", json=exported).json()["tables"] == exported["tables"]
    assert client.post(f"{url}/import", json={"db_type": "sqlite", "tables": [{}]}).status_code == 422


# --- prompts ---

def test_prompt_versions_are_kept_and_restorable(client, project, connection):
    row = client.post(f"{project}/prompts", json={"connection_id": connection, "name": "P",
                                                  "content": {"system_prompt": "first"}}).json()
    url = f"{project}/prompts/{row['id']}"
    assert row["is_active"] is True
    client.put(url, json={"name": "P", "content": {"system_prompt": "second"}})
    restored = client.post(f"{url}/versions/1/restore").json()
    assert restored["content"]["system_prompt"] == "first" and restored["current_version"] == 3
    assert [v["version"] for v in client.get(f"{url}/versions").json()] == [3, 2, 1]
    imported = client.post(f"{project}/prompts/import?connection_id={connection}",
                           json=client.get(f"{url}/export").json()).json()
    assert imported["id"] != row["id"] and imported["is_active"] is False


def test_prompt_preview_contains_configuration(client, project, connection):
    content = {"system_prompt": "SYS", "business_rules": "RULE-1",
               "table_descriptions": {"voters": "Registered people"},
               "examples": [{"question": "count voters", "sql": "SELECT COUNT(*) FROM voters"}]}
    text = client.post(f"{project}/prompts/test", json={
        "connection_id": connection, "content": content, "question": "મતદારો બતાવો", "preview_only": True}).text
    for part in ("SYS", "RULE-1", "Registered people", "count voters", "REFERENCES booths"):
        assert part in text


# --- generation ---

def test_generate_stores_history_and_does_not_execute(client, project, connection, model, llm):
    llm.replies = [GOOD]
    row = generate(client, project, connection, "બધા નામ બતાવો").json()
    assert row["status"] == "valid" and row["execution"] is None
    assert row["validation"]["columns"] == ["voters.name"]
    assert llm.requests[0]["auth"] == "Bearer sk-secret-123"
    assert "TABLE voters" in llm.requests[0]["body"]["messages"][0]["content"]
    assert client.get(f"{project}/history", params={"search": "નામ"}).json()["total"] == 1
    assert client.get(f"{project}/dashboard").json()["totals"]["success_rate"] == 1


def test_invalid_sql_gets_one_repair_attempt(client, project, connection, model, llm):
    llm.replies = [{**GOOD, "sql": "SELECT email FROM voters"}, GOOD]
    row = generate(client, project, connection).json()
    assert row["status"] == "valid" and row["attempts"] == 2
    assert "email" in llm.requests[1]["body"]["messages"][-1]["content"]
    llm.replies = [{**GOOD, "sql": "DROP TABLE voters"}] * 2
    assert generate(client, project, connection).json()["status"] == "invalid"


def test_clarification_and_follow_up(client, project, connection, model, llm):
    llm.replies = [{"status": "clarification", "understanding": "x", "clarification_question": "Which booth?"}, GOOD]
    first = generate(client, project, connection, "Show booth voters").json()
    assert first["status"] == "clarification" and first["clarification"] == "Which booth?"
    generate(client, project, connection, "North", previous_id=first["id"])
    assert "Which booth?" in str(llm.requests[1]["body"]["messages"])


def test_multi_turn_history_cap_and_token_budget(client, project, connection, model, llm):
    from app.services.prompt_service import trim_prior

    ids = []
    llm.replies = [{**GOOD, "sql": f"SELECT name FROM voters WHERE age > {20 + i}"} for i in range(6)] + [GOOD]
    for i in range(6):
        row = generate(client, project, connection, f"Turn {i + 1}", history_ids=ids).json()
        ids.append(row["id"])
    # Send all 6 IDs; only the most recent 5 complete turns should be forwarded before the current question.
    generate(client, project, connection, "Follow up question", history_ids=ids)
    sent = llm.requests[-1]["body"]["messages"]
    assert sent[0]["role"] == "system" and sent[-1] == {"role": "user", "content": "Follow up question"}
    history_msgs = sent[1:-1]
    assert len(history_msgs) == 10  # 5 user/assistant pairs
    assert [m["content"] for m in history_msgs if m["role"] == "user"] == [f"Turn {i}" for i in range(2, 7)]

    # Verify oldest turns are dropped first when the token budget is tight.
    sample_prior = [
        {"role": "user", "content": "old question " * 10},
        {"role": "assistant", "content": "SELECT name FROM voters"},
        {"role": "user", "content": "newer question"},
        {"role": "assistant", "content": "SELECT age FROM voters"},
    ]
    trimmed = trim_prior(sample_prior, 60)
    assert trimmed == sample_prior[2:]
    assert trim_prior(sample_prior, 10) == []


def test_no_model_and_no_schema_are_clear_errors(client, project, connection, voter_db):
    assert generate(client, project, connection).json()["error"]["code"] == "no_model"
    other = client.post(f"{project}/connections", json={"name": "b", "db_type": "sqlite", "database": str(voter_db)}).json()
    assert client.post(f"{project}/query/validate", json={"connection_id": other["id"], "sql": "SELECT 1"}).json()[
        "error"]["code"] == "schema_missing"


@pytest.mark.parametrize("raw,sql", [
    ('```json\n{"status":"ok","sql":"SELECT 1"}\n```', "SELECT 1"),
    ('<think>{"sql": "no"}</think>{"sql": "SELECT\n2"}', "SELECT\n2"),
    ("Here:\n```sql\nSELECT 3\n```\nDone", "SELECT 3"),
    ("WITH a AS (SELECT 1) SELECT * FROM a", "WITH a AS (SELECT 1) SELECT * FROM a"),
    ("I cannot help", ""),
])
def test_parse_answer(raw, sql):
    assert parse_answer(raw).sql == sql


# --- execution ---

def test_execution_needs_confirmation_and_is_read_only(client, project, connection):
    url, body = f"{project}/query/execute", {"connection_id": connection, "sql": "SELECT name FROM voters ORDER BY name"}
    assert client.post(url, json=body).status_code == 428
    result = client.post(url, json={**body, "confirm": True, "max_rows": 2}).json()
    assert result["rows"] == [["Asha"], ["Hetal"]] and result["truncated"] is True
    like = client.post(url, json={**body, "sql": "SELECT name FROM voters WHERE surname LIKE '%ate%'", "confirm": True})
    assert like.json()["row_count"] == 2
    assert client.post(url, json={**body, "sql": "DELETE FROM voters", "confirm": True}).status_code == 422


def test_database_session_itself_refuses_writes(client, project, connection):
    from app.core.errors import AppError
    from app.services.database_service import execute_read_only

    with SessionLocal() as db, pytest.raises(AppError, match="readonly|read-only|not authorized"):
        execute_read_only(db.get(Connection, connection), "DELETE FROM voters")


def test_runaway_query_times_out(client, project, connection, monkeypatch):
    from app.core.config import get_settings
    from app.core.errors import AppError
    from app.services.database_service import execute_read_only

    monkeypatch.setattr(get_settings(), "query_timeout_seconds", 1)
    endless = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT COUNT(*) FROM n"
    with SessionLocal() as db, pytest.raises(AppError, match="interrupted"):
        execute_read_only(db.get(Connection, connection), endless)


# --- isolation ---

def test_projects_cannot_reach_each_other(client, project, connection, model):
    other = client.post("/api/projects", json={"name": "Other project"}).json()["id"]
    base = f"/api/projects/{other}"
    try:
        assert client.get(f"{base}/connections/{connection}/schema").status_code == 404
        assert client.post(f"{base}/models/{model}/activate").status_code == 404
        assert generate(client, base, connection).status_code == 404
        assert client.get(f"{base}/connections").json() == []
    finally:
        assert client.delete(base).status_code == 204


# --- datasets, training, evaluation ---

def upload(client, project, pairs, db_type="sqlite"):
    row = client.post(f"{project}/datasets", json={"name": "D", "db_type": db_type}).json()
    url = f"{project}/datasets/{row['id']}"
    lines = "question,sql\n" + "\n".join(f'"{q}","{s}"' for q, s in pairs)
    return url, client.post(f"{url}/upload", files={"file": ("d.csv", lines.encode("utf-8-sig"))}).json()


def wait(client, url, key=None):
    for _ in range(300):
        data = client.get(url).json()
        row = next(r for r in data if r["id"] == key) if key else data
        if row["status"] not in ("queued", "running"):
            return row
        time.sleep(0.2)
    raise AssertionError("timed out")


def test_dataset_validation_duplicates_and_split(client, project, connection):
    pairs = [(f"question {i}", f"SELECT name FROM voters WHERE age > {i}") for i in range(20)]
    url, data = upload(client, project, [*pairs, ("Question 1?", "SELECT 1"), ("bad", "DROP TABLE voters")])
    assert data["stats"]["duplicates"] == 1 and data["stats"]["issues"] == 2
    assert client.post(f"{url}/deduplicate").json()["removed"] == 1
    splits = client.post(f"{url}/split", json={"train": 80, "validation": 10}).json()["stats"]["splits"]
    assert splits == {"train": 16, "validation": 2, "test": 2, "unassigned": 1}
    client.post(f"{url}/examples", json={"question": "wrong table", "sql": "SELECT x FROM nowhere"})
    checked = client.post(f"{url}/validate?connection_id={connection}").json()
    assert checked["stats"]["issues"] == 2


def test_training_is_refused_without_enough_data(client, project):
    url, data = upload(client, project, [("a question", "SELECT 1")])
    result = client.post(f"{project}/training", json={"name": "t", "dataset_id": data["id"], "architecture": "gru_attention"})
    assert result.status_code == 409 and client.get(f"{project}/training").json() == []


def test_real_training_then_inference_then_evaluation(client, project, connection):
    pytest.importorskip("torch")
    names = ["Patel", "Shah", "Desai", "Joshi", "Mehta", "Rathod", "Parmar", "Solanki", "Trivedi", "Dave"]
    pairs = []
    for n in names:
        sql = f"SELECT name FROM voters WHERE surname = '{n}'"
        pairs += [(f"show {n}", sql), (f"list {n} voters", sql), (f"{n} અટકવાળા મતદારો", sql), (f"find {n} people", sql)]
    url, data = upload(client, project, pairs)
    client.post(f"{url}/split", json={"train": 80, "validation": 10, "seed": 3})
    run = client.post(f"{project}/training", json={
        "name": "tiny", "dataset_id": data["id"], "architecture": "gru_attention",
        "params": {"epochs": 40, "batch_size": 8, "learning_rate": 0.005, "embedding_size": 48, "hidden_size": 64}}).json()
    done = wait(client, f"{project}/training", run["id"])
    assert done["status"] == "completed", done["error"]
    assert len(done["epochs"]) == 40 and done["epochs"][-1]["train_loss"] < done["epochs"][0]["train_loss"] / 5
    model = client.post(f"{project}/training/{run['id']}/register").json()
    assert client.post(f"{project}/models/{model['id']}/test").json()["ok"] is True
    answer = generate(client, project, connection, "show Patel", model_id=model["id"]).json()
    assert answer["status"] == "valid", answer
    evaluation = client.post(f"{project}/evaluations", json={
        "name": "e", "connection_id": connection, "dataset_id": data["id"], "model_ids": [model["id"]],
        "split": "train", "limit": 5, "with_execution": True}).json()
    report = wait(client, f"{project}/evaluations/{evaluation['id']}")
    assert report["status"] == "completed", report["error"]
    assert report["summary"][0]["examples"] == 5 and report["summary"][0]["execution_accuracy"] is not None


def test_model_presets_endpoint(client, project):
    presets = client.get(f"{project}/models/presets").json()
    ids = [p["id"] for p in presets]
    assert ids == ["qwen2.5-coder-0.5b", "qwen2.5-coder-1.5b", "qwen2.5-coder-3b"]
    assert all(p["installed"] is False and p["downloaded"] is False for p in presets)
    assert client.post(f"{project}/models/presets/does-not-exist/download").status_code == 404


def test_voter_ai_static_schema_without_connection(client, model, llm):
    llm.replies = [{"status": "ok", "sql": "SELECT id, eng_f_name, eng_surname FROM dbo.tbl_voting_record WHERE app_id = 1"}]
    resp = client.post("/api/voter_ai", json={"text": "give all voter name"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["valid"] is True and data["status"] == "valid"
    assert data["translated_text"] == ""  # English skips translation
    assert len(llm.requests) == 1
    assert "dbo.tbl_voting_record" in data["sql"]
    sent_system = llm.requests[-1]["body"]["messages"][0]["content"]
    assert "TABLE dbo.tbl_voting_record" in sent_system
    assert "tbl_booths" not in sent_system
    assert "tbl_voter_survey" not in sent_system
    assert "app_id = 1" in sent_system and "part_no" in sent_system

    # Gujlish triggers active-model translation before SQL generation.
    llm.requests.clear()
    llm.replies = [
        "List the most frequently repeated mobile numbers with repeat count",
        {"status": "ok", "sql": "SELECT contact_no, COUNT(*) AS repeat_count FROM dbo.tbl_voting_record WHERE app_id = 1 GROUP BY contact_no"},
    ]
    tr = client.post("/api/voter_ai", json={"text": "sauthi vadhare je mobile no repeat hoi e list apo"}).json()
    assert tr["valid"] is True and tr["translated_text"].startswith("List the most frequently")
    assert len(llm.requests) == 2
    assert llm.requests[1]["body"]["messages"][-1]["content"] == tr["translated_text"]

    # Rejects SQL referencing tbl_voter_survey since only tbl_voting_record is configured.
    bad_sql = "SELECT * FROM dbo.tbl_voter_survey"
    llm.replies = [{"status": "ok", "sql": bad_sql}, {"status": "ok", "sql": bad_sql}]
    bad = client.post("/api/voter_ai", json={"text": "latest survey"}).json()
    assert bad["valid"] is False and bad["status"] == "invalid"


def test_tokenizer_round_trip():
    pytest.importorskip("torch")
    from app.ai.seq2seq import sql_tokens

    sql = "SELECT v.name, COUNT(*) FROM t v WHERE a <> '' AND b >= 1.5 AND c LIKE N'%પટેલ ભાઈ%'"
    assert "".join(sql_tokens(sql)) == sql
