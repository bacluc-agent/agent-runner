import importlib.util
from pathlib import Path


spec = importlib.util.spec_from_file_location(
    "refresh_token", Path(__file__).with_name("refresh-token.py")
)
assert spec and spec.loader
refresh_token = importlib.util.module_from_spec(spec)
spec.loader.exec_module(refresh_token)


def test_refresh_failure_returns_nonzero_and_writes_no_json(monkeypatch, capsys):
    monkeypatch.setenv(
        "OPENCODE_AUTH_CONTENT",
        '{"openai":{"refresh":"stale-refresh"}}',
    )
    monkeypatch.setattr(
        refresh_token,
        "refresh_tokens",
        lambda value: (_ for _ in ()).throw(RuntimeError("refresh rejected")),
    )

    assert refresh_token.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Token refresh failed after retries" in captured.err


def test_missing_access_token_returns_nonzero_and_writes_no_json(monkeypatch, capsys):
    monkeypatch.setenv(
        "OPENCODE_AUTH_CONTENT",
        '{"openai":{"refresh":"stale-refresh"}}',
    )
    monkeypatch.setattr(refresh_token, "refresh_tokens", lambda value: {})

    assert refresh_token.main() == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no access token" in captured.err
