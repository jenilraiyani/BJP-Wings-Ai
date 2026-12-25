"""Turns raw model text into a structured answer."""

import json
import re
from dataclasses import dataclass


@dataclass
class ModelAnswer:
    status: str  # ok | clarification | unparsed
    understanding: str = ""
    sql: str = ""
    explanation: str = ""
    clarification: str = ""


_THINK = re.compile(r"<think>.*?</think>", re.S)
_SQL_BLOCK = re.compile(r"```(?:sql|tsql|mysql|postgresql|sqlite)?\s*\n?(.*?)```", re.S | re.I)
_SQL_START = re.compile(r"^\s*(?:SELECT|WITH)\b", re.I)


def _find_json(text: str) -> dict | None:
    decoder = json.JSONDecoder(strict=False)  # models often put raw newlines inside strings
    for match in re.finditer(r"\{", text):
        try:
            value, _ = decoder.raw_decode(text[match.start():])
        except ValueError:
            continue
        if isinstance(value, dict) and ({"sql", "clarification_question"} & value.keys()):
            return value
    return None


def parse_answer(raw: str) -> ModelAnswer:
    text = _THINK.sub("", raw).strip()
    data = _find_json(text)
    if data:
        def field(name):
            value = data.get(name)
            return value.strip() if isinstance(value, str) else ""

        sql = field("sql")
        block = _SQL_BLOCK.search(sql)
        sql = block.group(1).strip() if block else sql
        question = field("clarification_question")
        if question and (not sql or data.get("status") == "clarification"):
            return ModelAnswer("clarification", field("understanding"), clarification=question)
        if sql:
            return ModelAnswer("ok", field("understanding"), sql, field("explanation"))
    block = _SQL_BLOCK.search(text)
    if block and _SQL_START.match(block.group(1)):
        return ModelAnswer("ok", sql=block.group(1).strip(), explanation=text[block.end():].strip())
    if _SQL_START.match(text):
        return ModelAnswer("ok", sql=text)
    return ModelAnswer("unparsed")
