import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).parents[1]
WORKFLOW = ROOT / ".github/workflows/opencode.yml"


def _run(fragment, environment, marker=None):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        output = root / "github-output"
        bin_dir = root / "bin"
        bin_dir.mkdir()
        (bin_dir / "timeout").write_text(
            "#!/usr/bin/env bash\nprintf '%s\\n' \"${FAKE_COMMAND_OUTPUT:-}\"\nexit \"$FAKE_COMMAND_STATUS\"\n"
        )
        (bin_dir / "tee").write_text(
            "#!/usr/bin/env bash\ncat > \"${!#}\"\nexit \"$FAKE_TEE_STATUS\"\n"
        )
        (bin_dir / "timeout").chmod(0o755)
        (bin_dir / "tee").chmod(0o755)
        if marker is not None:
            (root / "opencode-fatal.json").write_text(json.dumps(marker))
        result = subprocess.run(
            ["bash", "-Eeuo", "pipefail", "-c", fragment],
            cwd=ROOT,
            env={**os.environ, **environment, "PATH": f"{bin_dir}:{os.environ['PATH']}", "RUNNER_TEMP": str(root), "GITHUB_OUTPUT": str(output)},
            capture_output=True,
            text=True,
        )
        return result, output.read_text() if output.exists() else ""


def _fragment(start, end):
    content = WORKFLOW.read_text()
    start_index = content.index(start)
    return content[start_index : content.index(end, start_index)]


def test_fatal_guard_maps_zero_progress_to_timeout():
    result, outputs = _run(
        _fragment('          if [[ -f "$RUNNER_TEMP/opencode-fatal.json" ]]; then', "\n\n      - name: Update cache on coordinator failure"),
        {},
        {
            "reason": "zero_progress",
            "model": "openrouter/some-model",
            "provider": "unknown",
            "message": "no opencode event",
        },
    )
    assert result.returncode == 0, result.stderr
    assert "failure_mode=timeout" in outputs.splitlines()
    assert "fatal-provider=openrouter" in outputs.splitlines()
    assert "::error::coordinator zero-progress from model openrouter/some-model: no opencode event" in result.stdout


def test_fatal_guard_preserves_other_errors():
    result, outputs = _run(
        _fragment('          if [[ -f "$RUNNER_TEMP/opencode-fatal.json" ]]; then', "\n\n      - name: Update cache on coordinator failure"),
        {},
        {"reason": "auth", "model": "openrouter/some-model", "provider": "realprovider", "message": "401 unauthorized"},
    )
    assert result.returncode == 0, result.stderr
    assert "failure_mode=error" in outputs.splitlines()
    assert "fatal-provider=realprovider" in outputs.splitlines()
    assert "::error::fatal provider error (auth) from model openrouter/some-model: 401 unauthorized" in result.stdout


def test_coordinator_status_is_preserved_and_timeout_is_mapped():
    fragment = _fragment("          set +e\n          timeout", "\n\n      - name: Fatal guard")
    for command_status, tee_status, expected in [(0, 0, 0), (124, 0, 124), (7, 0, 7), (0, 9, 0)]:
        result, outputs = _run(
            "COORDINATOR_TIMEOUT=10\nstop_token=stop\ncoordinator_session_title=coordinator\nAGENT=coordinator\nMODEL=model\nPROMPT=prompt\n"
            + fragment,
            {
                "PATH": os.environ["PATH"],
                "FAKE_COMMAND_STATUS": str(command_status),
                "FAKE_TEE_STATUS": str(tee_status),
            },
        )
        assert result.returncode == expected, result.stderr
        assert f"coordinator_status={command_status}" in outputs.splitlines()
        assert f"coordinator_tee_status={tee_status}" in outputs.splitlines()
        assert ("failure_mode=timeout" in outputs.splitlines()) == (command_status == 124)


def test_run_result_status_maps_zero_progress_and_exit_codes():
    fragment = _fragment("          # Determine status", "\n\n          # Check for existing PRs")
    cases = [("0", "0", "", "✅ completed"), ("0", "9", "", "✅ completed (tee log capture failed: exit 9)"), ("124", "0", "", "⏱️ coordinator timed out (exit 124)"), ("1", "0", "zero_progress", "⏱️ coordinator stalled (zero progress)"), ("7", "0", "auth", "❌ fatal error: auth")]
    for status, tee_status, reason, expected in cases:
        result, _ = _run(
            fragment + '\nprintf "%s\\n" "$STATUS"\n',
            {"COORDINATOR_STATUS": status, "COORDINATOR_TEE_STATUS": tee_status, "FATAL_REASON": reason},
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == expected


def test_run_result_uses_coordinator_step_outputs():
    content = WORKFLOW.read_text()
    block = content[content.index("- name: Post run-result comment") :]
    assert "COORDINATOR_STATUS: ${{ steps.coordinator.outputs.coordinator_status }}" in block
    assert "COORDINATOR_TEE_STATUS: ${{ steps.coordinator.outputs.coordinator_tee_status }}" in block
