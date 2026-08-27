import re

from fastapi import FastAPI
from pydantic import BaseModel

from daemon.model import query_needle, load_model
from dispatcher.dispatcher import dispatch

app = FastAPI()


class QueryRequest(BaseModel):
    text: str


@app.on_event("startup")
def startup():
    # warm load at boot, not on first request
    load_model()

_SEC_PATTERN = re.compile(r"\b(\d+)\s*(?:sec|secs|second|seconds)\b", re.IGNORECASE)
_HOUR_PATTERN = re.compile(r"\b(\d+)\s*(?:hr|hrs|hour|hours)\b", re.IGNORECASE)


def _normalize_time_units(text: str) -> str:
    """
    Model's set_reminder schema only has integer minutes - no hours/seconds
    field. Without this it silently grabs the raw number and drops the unit
    (e.g. "30 sec" -> minutes=30, a 60x error; "2 hours" -> minutes=2, a 60x
    error the other direction). Convert both to minutes before the model
    ever sees them.

    Seconds round up to a 1-minute floor - inherent limit of an
    integer-minutes-only schema, exact sub-minute scheduling isn't possible
    without a schema change (avoided - model is fragile to schema edits).
    Hours convert exactly, no precision loss (multiples of 60).
    """

    def _convert_seconds(match: re.Match) -> str:
        seconds = int(match.group(1))
        minutes = max(1, -(-seconds // 60))  # ceil division
        return f"{minutes} minute" + ("s" if minutes != 1 else "")

    def _convert_hours(match: re.Match) -> str:
        hours = int(match.group(1))
        minutes = hours * 60
        return f"{minutes} minute" + ("s" if minutes != 1 else "")

    text = _HOUR_PATTERN.sub(_convert_hours, text)
    text = _SEC_PATTERN.sub(_convert_seconds, text)
    return text


@app.post("/query")
def handle_query(req: QueryRequest):
    normalized_text = _normalize_time_units(req.text)
    tool_calls = query_needle(normalized_text)
    if not tool_calls:
        return {"summary": "Didn't understand that", "detail": ""}

    result = dispatch(tool_calls[0])
    return result
