"""Prompt configuration storage (immutable versions) and prompt assembly."""

import re

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import NotFound
from app.database.models import Connection, PromptConfig, PromptVersion
from app.services.schema_service import annotated_schema

DIALECT_NAMES = {"mssql": "Microsoft SQL Server (T-SQL)", "mysql": "MySQL",
                 "postgresql": "PostgreSQL", "sqlite": "SQLite"}

STARTER_CONTENT = {
    "system_prompt": (
        "You are an expert SQL developer. Convert the user's question into one accurate, readable, "
        "read-only SQL query for the database described below."),
    "database_instructions": "",
    "sql_rules": (
        "- Use only tables and columns listed in the schema.\n"
        "- List the needed columns instead of SELECT * unless the user asks for all details.\n"
        "- Trim text and exclude NULL or empty values when comparing names.\n"
        "- Qualify columns with table aliases when more than one table is used."),
    "table_descriptions": {},
    "column_descriptions": {},
    "relationship_instructions": "",
    "business_rules": "",
    "language_instructions": (
        "Questions may be in English or Gujarati. Return only the SQL query with no explanation. "
        "Keep SQL identifiers exactly as they appear in the schema."),
    "examples": [],
}

OUTPUT_CONTRACT = """## Response format
Reply with exactly one compact JSON object and nothing else. Do NOT write any explanation, understanding, markdown, or extra text.
If the question can be answered from the schema:
{"status": "ok", "sql": "<one SELECT statement>"}
If the question is ambiguous or needs data that is not in the schema:
{"status": "clarification", "clarification_question": "<one specific question>"}
Never invent tables, columns or relationships. Never write statements that modify data."""


def tokens(text: str) -> set[str]:
    # Indic vowel signs are not \w, so that block is included explicitly.
    return {t for t in re.findall(r"(?:[^\W_]|[\u0900-\u0DFF])+", text.lower()) if len(t) > 1}


def get_version(session: Session, prompt: PromptConfig, version: int | None = None) -> PromptVersion:
    row = session.scalar(select(PromptVersion).where(
        PromptVersion.prompt_id == prompt.id, PromptVersion.version == (version or prompt.current_version)))
    if row is None:
        raise NotFound("Prompt version")
    return row


def create_prompt(session: Session, conn: Connection, name: str, content: dict, note: str) -> PromptConfig:
    is_first = not session.scalar(select(func.count()).where(PromptConfig.connection_id == conn.id))
    prompt = PromptConfig(project_id=conn.project_id, connection_id=conn.id, name=name, is_active=is_first)
    session.add(prompt)
    session.flush()
    session.add(PromptVersion(prompt_id=prompt.id, version=1, content=content, note=note or "Created"))
    session.commit()
    return prompt


def save_version(session: Session, prompt: PromptConfig, content: dict, note: str) -> PromptVersion:
    """Always appends; earlier versions are never changed."""
    latest = session.scalar(select(func.max(PromptVersion.version)).where(PromptVersion.prompt_id == prompt.id)) or 0
    row = PromptVersion(prompt_id=prompt.id, version=latest + 1, content=content, note=note)
    session.add(row)
    prompt.current_version = row.version
    session.commit()
    return row


def activate(session: Session, prompt: PromptConfig) -> None:
    session.execute(update(PromptConfig).where(PromptConfig.connection_id == prompt.connection_id)
                    .values(is_active=False))
    prompt.is_active = True
    session.commit()


def render_table(table: dict, content: dict) -> str:
    key = table["key"]
    description = content.get("table_descriptions", {}).get(key) or table["description"]
    lines = [f"{table['kind'].upper()} {key}" + (f" -- {description}" if description else "")]
    visible = {c["name"] for c in table["columns"] if c["selected"]}
    for column in table["columns"]:
        if not column["selected"]:
            continue
        note = content.get("column_descriptions", {}).get(f"{key}.{column['name']}") or column["description"]
        lines.append(f"  {column['name']} {column['type']}" + (" PRIMARY KEY" if column["primary_key"] else "")
                     + (f" -- {note}" if note else ""))
    for fk in table["foreign_keys"]:
        if set(fk["columns"]) <= visible:
            target = ".".join(p for p in (fk["ref_schema"], fk["ref_table"]) if p)
            lines.append(f"  FOREIGN KEY ({', '.join(fk['columns'])}) REFERENCES {target}({', '.join(fk['ref_columns'])})")
    return "\n".join(lines)


def pick_tables(tables: list[dict], content: dict, question: str, budget_chars: int) -> tuple[list[str], int]:
    """Render every table if it fits, otherwise the most relevant ones plus their FK neighbours."""
    rendered = {t["key"]: render_table(t, content) for t in tables}
    if sum(map(len, rendered.values())) <= budget_chars:
        return list(rendered.values()), 0
    words = tokens(question)
    scores = {}
    for t in tables:
        name_words = tokens(t["name"])
        scores[t["key"]] = 3 * len(words & name_words) + len(words & tokens(rendered[t["key"]]))
    by_name = {(t.get("schema"), t["name"]): t["key"] for t in tables}
    for t in sorted(tables, key=lambda t: -scores[t["key"]])[:5]:
        for fk in t["foreign_keys"]:
            neighbour = by_name.get((fk["ref_schema"], fk["ref_table"]))
            if neighbour and scores[t["key"]]:
                scores[neighbour] += 1
    chosen, used = [], 0
    for key in sorted(rendered, key=lambda k: -scores[k]):
        if chosen and used + len(rendered[key]) > budget_chars:
            continue
        chosen.append(rendered[key])
        used += len(rendered[key])
    return chosen, len(rendered) - len(chosen)


def pick_examples(examples: list[dict], question: str, limit: int = 5) -> list[dict]:
    if len(examples) <= limit:
        return examples  # keeps the prompt prefix stable for KV caching without dropping examples
    words = tokens(question)
    ranked = sorted(examples, key=lambda e: -len(words & tokens(e["question"])))
    return ranked[:limit]


def trim_prior(prior: list[dict], budget_chars: int) -> list[dict]:
    """Keep the newest complete user/assistant turn pairs that fit within budget_chars."""
    pairs = [(prior[i], prior[i + 1]) for i in range(0, len(prior) - 1, 2)]
    kept: list[tuple[dict, dict]] = []
    used = 0
    for user_msg, assistant_msg in reversed(pairs):
        size = len(user_msg["content"]) + len(assistant_msg["content"])
        if used + size > budget_chars:
            break
        kept.append((user_msg, assistant_msg))
        used += size
    return [msg for pair in reversed(kept) for msg in pair]


def build_messages(conn: Connection | None, content: dict, question: str, context_length: int, max_output: int,
                   prior: list[dict] | None = None, exclude_question: bool = False,
                   schema: dict | None = None) -> tuple[list[dict], dict]:
    """Return chat messages plus facts about what was included."""
    schema = schema or annotated_schema(conn)
    db_type = schema["db_type"]
    tables = [t for t in schema["tables"] if t.get("selected", True)]
    examples = content.get("examples", [])
    if exclude_question:  # keeps evaluation honest when a test question is also a few-shot example
        examples = [e for e in examples if e["question"].strip().lower() != question.strip().lower()]
    examples = pick_examples(examples, question)

    sections = [content.get("system_prompt", "").strip(),
                f"## Database\nDialect: {DIALECT_NAMES[db_type]}. Write SQL only in this dialect."]
    for title, field in (("Database instructions", "database_instructions"), ("SQL rules", "sql_rules"),
                         ("Relationships", "relationship_instructions"), ("Business rules", "business_rules"),
                         ("Language", "language_instructions")):
        if content.get(field, "").strip():
            sections.append(f"## {title}\n{content[field].strip()}")
    example_text = "\n\n".join(f"Question: {e['question']}\nSQL: {e['sql']}" for e in examples)
    if example_text:
        sections.append(f"## Examples\n{example_text}")

    # About three characters per token is conservative for English and SQL.
    total_budget = (context_length - max_output) * 3
    fixed = sum(map(len, sections)) + len(OUTPUT_CONTRACT) + len(question)
    budget = max(1500, total_budget - fixed)
    chosen, omitted = pick_tables(tables, content, question, budget)
    schema_text = "## Schema\n" + "\n\n".join(chosen)
    if omitted:
        schema_text += f"\n\n({omitted} less relevant tables are not shown. Ask for clarification if one is needed.)"
    sections.insert(2, schema_text)
    sections.append(OUTPUT_CONTRACT)

    system_text = "\n\n".join(s for s in sections if s)
    raw_prior = prior or []
    # Reserve schema and rules first; cap chat history to at most 1/3 of available context.
    history_budget = min(max(0, total_budget - len(system_text) - len(question)), max(0, total_budget // 3))
    trimmed_prior = trim_prior(raw_prior, history_budget)

    messages = [{"role": "system", "content": system_text}, *trimmed_prior, {"role": "user", "content": question}]
    total_turns = len(raw_prior) // 2
    used_turns = len(trimmed_prior) // 2
    return messages, {"tables_included": len(chosen), "tables_omitted": omitted, "examples_used": len(examples),
                      "history_turns_used": used_turns, "history_turns_dropped": total_turns - used_turns,
                      "estimated_tokens": sum(len(m["content"]) for m in messages) // 3}
