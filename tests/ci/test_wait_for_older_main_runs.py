import json
import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

_SCRIPT = (
    Path(__file__).resolve().parents[2]
    / ".github"
    / "scripts"
    / "wait_for_older_main_runs.sh"
)
_OWN_RUN_ID = 500
_API_FAILURE = None

_STUB_GH = f"""#!{sys.executable}
import json, pathlib, sys
state_path = pathlib.Path(__file__).with_name("state.json")
state = json.loads(state_path.read_text())
responses = state["responses"]
response = responses[min(state["calls"], len(responses) - 1)]
state["calls"] += 1
state["args"].append(sys.argv[1:])
state_path.write_text(json.dumps(state))
if response is None:
    sys.exit(1)
sys.stdout.write(response)
"""


@dataclass
class ScriptRun:
    exit_code: int
    output: str
    gh_calls: list[list[str]]


def _runs(*runs: tuple[int, str]) -> str:
    return json.dumps(
        {"workflow_runs": [{"id": run_id, "status": status} for run_id, status in runs]}
    )


def _run_script(
    tmp_path: Path, responses: list[str | None], max_wait_seconds: int = 0
) -> ScriptRun:
    stub_dir = tmp_path / "bin"
    stub_dir.mkdir()
    stub = stub_dir / "gh"
    stub.write_text(_STUB_GH)
    stub.chmod(0o755)
    state_path = stub_dir / "state.json"
    state_path.write_text(json.dumps({"responses": responses, "calls": 0, "args": []}))
    env = {
        **os.environ,
        "PATH": f"{stub_dir}{os.pathsep}{os.environ['PATH']}",
        "GITHUB_REPOSITORY": "owner/repo",
        "GITHUB_RUN_ID": str(_OWN_RUN_ID),
        "WORKFLOW_FILE": "ci-arm64.yml",
        "POLL_SECONDS": "0",
        "MAX_WAIT_SECONDS": str(max_wait_seconds),
    }
    completed = subprocess.run(  # nosec B603 - fixed script path, test-controlled env
        ["bash", str(_SCRIPT)],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    return ScriptRun(
        exit_code=completed.returncode,
        output=completed.stdout + completed.stderr,
        gh_calls=json.loads(state_path.read_text())["args"],
    )


def test_clear_when_only_own_newer_and_completed_runs_are_listed(
    tmp_path: Path,
) -> None:
    run = _run_script(
        tmp_path,
        [
            _runs(
                (600, "in_progress"),
                (_OWN_RUN_ID, "in_progress"),
                (400, "completed"),
            )
        ],
    )

    assert run.exit_code == 0
    assert len(run.gh_calls) == 1


def test_lists_this_workflows_main_runs_without_filtering_by_event(
    tmp_path: Path,
) -> None:
    run = _run_script(tmp_path, [_runs()])

    assert run.gh_calls == [
        [
            "api",
            "repos/owner/repo/actions/workflows/ci-arm64.yml/runs?branch=main&per_page=100",
        ]
    ]


def test_waits_until_an_older_unfinished_run_completes(tmp_path: Path) -> None:
    run = _run_script(
        tmp_path,
        [
            _runs((400, "in_progress")),
            _runs((400, "queued")),
            _runs((400, "completed")),
        ],
        max_wait_seconds=10,
    )

    assert run.exit_code == 0
    assert len(run.gh_calls) == 3
    assert "400" in run.output


def test_fails_naming_older_runs_still_unfinished_at_the_limit(
    tmp_path: Path,
) -> None:
    run = _run_script(tmp_path, [_runs((400, "in_progress"), (300, "queued"))])

    assert run.exit_code == 1
    assert "::error::" in run.output
    assert "400 300" in run.output


def test_a_failed_api_call_is_retried_not_treated_as_clear(tmp_path: Path) -> None:
    run = _run_script(
        tmp_path, [_API_FAILURE, _runs((400, "completed"))], max_wait_seconds=10
    )

    assert run.exit_code == 0
    assert len(run.gh_calls) == 2


def test_fails_closed_when_the_api_keeps_failing(tmp_path: Path) -> None:
    run = _run_script(tmp_path, [_API_FAILURE])

    assert run.exit_code == 1
    assert "::error::" in run.output


def test_fails_closed_on_an_empty_answer(tmp_path: Path) -> None:
    run = _run_script(tmp_path, [""])

    assert run.exit_code == 1
    assert "::error::" in run.output


def test_fails_closed_on_an_answer_without_a_run_list(tmp_path: Path) -> None:
    run = _run_script(tmp_path, [json.dumps({"message": "Not Found"})])

    assert run.exit_code == 1
    assert "::error::" in run.output
