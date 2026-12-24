"""The strict reader of a model's final JSON answer."""

import json

from adore.executor.answer import AnswerError, final_json_object
import pytest


def message(text, *, role="assistant", stop="stop", parts=None) -> dict:
    """One finished message of a Pi session."""
    return {"type": "message_end", "message": {
        "role": role, "stopReason": stop,
        "content": parts if parts is not None else [{"type": "text", "text": text}]}}


def output(*records) -> str:
    """A recorded session as Pi writes it."""
    return "".join(json.dumps(record) + "\n" for record in records)


def test_the_whole_final_message_is_the_answer():
    """Reasoning, split text parts and outer white space do not change the answer."""
    parts = [{"type": "thinking", "thinking": '{"a": 2}'},
             {"type": "text", "text": '\n {"a": '}, {"type": "text", "text": "1}\n"}]
    records = [message('{"a": 0}'), message("", parts=parts), {"type": "agent_end"},
               message('{"a": 3}', role="toolResult")]
    assert final_json_object(output(*records)) == {"a": 1}


@pytest.mark.parametrize("text", [
    'Here it is: {"a": 1}', '{"a": 1} I hope this helps.', '```json\n{"a": 1}\n```',
    '{"a": 1}{"a": 2}', '{"a": 1, "a": 2}', '{"a": 1', "[1]", "1", '"text"', "null",
    '{"a": NaN}', "", "   ", "The job ran out of time.",
])
def test_anything_but_one_json_object_is_refused(text):
    """No answer is read out of prose, a code fence, several values or broken JSON."""
    with pytest.raises(AnswerError):
        final_json_object(output(message(text)))


@pytest.mark.parametrize("records", [
    [], [{"type": "agent_end"}], [message('{"a": 1}', role="user")],
    [message('{"a": 1}', stop="length")], [message('{"a": 1}', stop="error")],
    [message('{"a": 1}'), message("", stop="toolUse", parts=[{"type": "toolCall"}])],
    [message('{"a": 1}'), {"type": "message_end", "adore_omitted_bytes": 9}],
    [message('{"a": 1}'), {"type": "adore_output_truncated"}],
    [{"type": "message_end", "message": None}],
    [message("", parts="text")], [message("", parts=[{"type": "text", "text": 5}])],
])
def test_a_missing_unfinished_or_omitted_final_message_is_refused(records):
    """An earlier message never stands in for a final one that is absent or cut."""
    with pytest.raises(AnswerError):
        final_json_object(output(*records))


def test_an_unreadable_line_can_hide_the_final_message():
    """Only lines before the final message may be unreadable; line separators stay text."""
    answer = message('{"a": "x\u2028y"}')
    line = json.dumps(answer, ensure_ascii=False) + "\n"
    assert final_json_object("not json\n[1]\n" + line + "\n") == {"a": "x\u2028y"}
    for later in ("{broken\n", "[1]\n", '{"type": "adore_malformed_record"}\n'):
        with pytest.raises(AnswerError):
            final_json_object(line + later)
