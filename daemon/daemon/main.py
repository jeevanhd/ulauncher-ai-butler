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


def _extract_exact_seconds(text: str) -> int | None:
    """
    Capture exact seconds from the raw query before any normalization.
    Used to bypass the model's minutes-only granularity for precise
    sub-minute reminders. None if no seconds phrase present, or if
    multiple seconds phrases present (ambiguous, don't guess).
    """
    matches = _SEC_PATTERN.findall(text)
    if len(matches) != 1:
        return None
    return int(matches[0])


def _normalize_time_units(text: str) -> str:
    """
    Model's set_reminder schema only has integer minutes - no hours/seconds
    field. Without this it silently grabs the raw number and drops the unit
    (e.g. "30 sec" -> minutes=30, a 60x error; "2 hours" -> minutes=2, a 60x
    error the other direction). Convert both to minutes before the model
    ever sees them, purely for correct tool/arg selection - exact seconds
    values are recovered separately via _extract_exact_seconds and
    override the model's floored minutes at dispatch time.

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
    exact_seconds = _extract_exact_seconds(req.text)
    normalized_text = _normalize_time_units(req.text)

    tool_calls = query_needle(normalized_text)
    if not tool_calls:
        return {"summary": "Didn't understand that", "detail": ""}

    tool_call = tool_calls[0]
    if exact_seconds is not None and tool_call.get("name") == "set_reminder":
        tool_call.setdefault("arguments", {})["seconds"] = exact_seconds

    result = dispatch(tool_call)
    return result
