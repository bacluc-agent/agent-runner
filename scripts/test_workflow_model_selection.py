from pathlib import Path


def test_setup_opencode_does_not_abort_without_openai_auth():
    setup = (
        Path(__file__).parents[1] / ".github/actions/setup-opencode/action.yml"
    ).read_text(encoding="utf-8")
    materialize = setup[setup.index("- name: Materialize OpenCode auth") :]

    assert "continuing without it" in materialize
    assert "rm -f ~/.local/share/opencode/auth.json" in materialize
    assert "set +e" not in setup
    assert "jq -e '.access_token" not in setup
