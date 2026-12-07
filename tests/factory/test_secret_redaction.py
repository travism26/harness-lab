"""Shapes the run-record pattern catches must not survive a CI excerpt or a signal."""

from factory.ci_gate import redact
from factory.github import REDACTED
from factory.record import PUBLIC_TEXT_RE, TOKEN_RE
from factory.signals import clean_text

_RECORD_SHAPES = (
    "eyJ" + "a" * 12,
    "xoxb-" + "1" * 8,
    "sk-" + "abcdef",
    "sk-ant-" + "xy",
)
_ACCESS_TOKEN = "x-access-token:" + "a" * 8


def test_public_text_covers_the_run_record_pattern_and_access_tokens():
    assert TOKEN_RE.pattern in PUBLIC_TEXT_RE.pattern
    assert PUBLIC_TEXT_RE.search(_ACCESS_TOKEN)
    assert TOKEN_RE.search(_ACCESS_TOKEN) is None


def test_ci_excerpts_and_signals_redact_every_run_record_shape():
    for shape in _RECORD_SHAPES:
        assert TOKEN_RE.search(shape), shape
        excerpt = redact(f"before {shape} after", ())
        signal = clean_text(f"before {shape} after")
        assert shape not in excerpt
        assert shape not in signal
        assert REDACTED in excerpt
        assert REDACTED in signal


def test_ci_excerpts_and_signals_still_redact_an_x_access_token():
    excerpt = redact(f"before {_ACCESS_TOKEN} after", ())
    signal = clean_text(f"before {_ACCESS_TOKEN} after")
    assert _ACCESS_TOKEN not in excerpt
    assert _ACCESS_TOKEN not in signal
    assert REDACTED in excerpt
    assert REDACTED in signal
