"""Read a model's final answer from a recorded Pi session, without guessing."""

from collections.abc import Iterator

from adore.util import strict_json_loads

#: A record that stands where the final message could have been.
_UNREADABLE = {"type": "adore_malformed_record"}


class AnswerError(ValueError):
    """The session has no finished final message that is exactly one JSON object."""


def session_records(output: str) -> Iterator[dict]:
    """
    Yield the records of a session in order.
    output: JSON lines of a Pi session, as `PiRpcResult.output` or a recording holds them.
    Returns: Each record; a line that is not a JSON object gives a malformed-record mark.
    """
    # Not splitlines(): Pi writes U+2028 and similar characters raw inside JSON text.
    for line in output.split("\n"):
        if not line.strip():
            continue
        try:
            record = strict_json_loads(line)
        except ValueError:
            record = None
        yield record if isinstance(record, dict) else _UNREADABLE


def message_text(message: dict) -> str:
    """
    The visible text of one message, without its reasoning.
    message: `message` value of a `message_end` record.
    Returns: Its text parts joined; empty when it has none or an unknown shape.
    """
    content = message.get("content")
    if isinstance(content, str):
        return content
    return "".join(part["text"] for part in content if isinstance(part, dict)
                   and part.get("type") == "text" and isinstance(part.get("text"), str)
                   ) if isinstance(content, list) else ""


def final_json_object(output: str) -> dict:
    """
    Return the JSON object that is the whole final assistant message.
    Prose, code fences, several values, repeated keys and unfinished
                messages are refused; an earlier message is never used instead.
    output: JSON lines of a finished Pi session.
    Returns: The decoded object; the caller checks its fields.
    Raises AnswerError: For any other final message, or none.
    """
    final = None
    for record in session_records(output):
        kind = record.get("type")
        message = record.get("message")
        if kind in ("adore_malformed_record", "adore_output_truncated") or (
                kind == "message_end" and not isinstance(message, dict)):
            final = None  # The final message may be the one that is missing here.
        elif kind == "message_end" and message.get("role") == "assistant":
            final = message
    if final is None or final.get("stopReason") != "stop":
        raise AnswerError("the model did not finish an answer")
    try:
        answer = strict_json_loads(message_text(final))
    except ValueError as exc:
        raise AnswerError("the answer is not exactly one JSON object") from exc
    if not isinstance(answer, dict):
        raise AnswerError("the answer is not exactly one JSON object")
    return answer
