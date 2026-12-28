"""Question to validated SQL. Nothing in this module executes SQL."""

import time

from app.ai.inference import parse_answer
from app.ai.model_registry import get_provider
from app.core.errors import AppError, ProviderError
from app.database.models import Connection, ModelConfig, QueryHistory
from app.services.prompt_service import build_messages
from app.services.schema_service import annotated_schema
from app.services.validation_service import validate_sql


def generate_sql(conn: Connection | None, model: ModelConfig, content: dict, question: str,
                 previous: QueryHistory | None = None, exclude_question: bool = False,
                 history: list[QueryHistory] | None = None, schema: dict | None = None) -> dict:
    schema = schema or annotated_schema(conn)
    if not any(t.get("selected", True) for t in schema["tables"]):
        raise AppError("Every table is excluded. Select at least one table in Schema Explorer.", 409)
    provider = get_provider(model)

    if provider.question_only:
        messages, context = [{"role": "user", "content": question}], {}
    else:
        turns = list(history) if history is not None else ([previous] if previous else [])
        prior = []
        for turn in turns:
            reply = turn.clarification or turn.sql
            if reply:
                prior.append({"role": "user", "content": turn.question})
                prior.append({"role": "assistant", "content": reply})
        messages, context = build_messages(conn, content, question, model.context_length,
                                           model.max_output_tokens, prior, exclude_question, schema=schema)

    result = {"status": "error", "understanding": "", "sql": "", "explanation": "", "clarification": "",
              "error": "", "validation": None, "attempts": 1, "context": context}
    started = time.perf_counter()
    try:
        for attempt in (1, 2):
            result["attempts"] = attempt
            raw = provider.generate(messages)
            answer = parse_answer(raw)
            if answer.status == "clarification":
                result.update(status="clarification", understanding=answer.understanding,
                              clarification=answer.clarification, sql="", validation=None, error="")
                break
            if answer.status == "unparsed":
                result["error"] = "The model did not return a usable SQL answer."
                feedback = "Your reply was not in the required JSON format. Answer the question again in that format."
            else:
                report = validate_sql(answer.sql, schema)
                result.update(status="valid" if report["valid"] else "invalid", error="",
                              understanding=answer.understanding, sql=answer.sql,
                              explanation=answer.explanation, validation=report)
                if report["valid"]:
                    break
                feedback = ("That SQL failed validation:\n- " + "\n- ".join(report["errors"])
                            + "\nFix it using only the schema above and reply in the same JSON format.")
            if provider.question_only:
                break
            messages = [*messages, {"role": "assistant", "content": raw}, {"role": "user", "content": feedback}]
    except ProviderError as exc:
        # A failed repair keeps the first answer; a failed first call is the result.
        if not result["sql"]:
            result["error"] = exc.message
    result["generation_ms"] = round((time.perf_counter() - started) * 1000)
    return result
