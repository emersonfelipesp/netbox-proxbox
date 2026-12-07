"""Contracts for pull requests that target the promotion branch."""

from __future__ import annotations
import subprocess
from pathlib import Path
import pytest
import yaml
from scripts import check_promotion_source as policy

MAIN = "1" * 40
DEVELOP = "2" * 40


@pytest.mark.parametrize(
    ("base", "head", "main_sha", "develop_sha", "allowed"),
    (
        ("main", "develop", MAIN, DEVELOP, True),
        ("main", "topic", MAIN, MAIN, True),
        ("main", "topic", MAIN, DEVELOP, False),
        ("main", "topic", MAIN, None, True),
        ("develop", "topic", None, None, True),
        ("main", "topic", "invalid", DEVELOP, False),
        ("main", "bad..name", MAIN, DEVELOP, False),
    ),
)
def test_evaluate_all_policy_branches(
    base: str, head: str, main_sha: str | None, develop_sha: str | None, allowed: bool
) -> None:
    decision = policy.evaluate(base, head, main_sha, develop_sha)
    assert decision.allowed is allowed
    if not allowed and head == "topic" and main_sha == MAIN:
        assert MAIN in decision.reason and DEVELOP in decision.reason


def test_cli_exit_codes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    monkeypatch.setenv("GITHUB_HEAD_REF", "topic")

    def different(
        command: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        sha = MAIN if command[-1].endswith("main") else DEVELOP
        return subprocess.CompletedProcess(command, 0, f"{sha}\t{command[-1]}\n", "")

    monkeypatch.setattr(policy.subprocess, "run", different)
    assert policy.main([]) == 1
    assert "develop -> main" in capsys.readouterr().err
    monkeypatch.setenv("GITHUB_HEAD_REF", "develop")
    assert policy.main([]) == 0


def test_cli_accepts_missing_develop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    monkeypatch.setenv("GITHUB_HEAD_REF", "topic")

    def remote(
        command: list[str], **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        output = f"{MAIN}\t{command[-1]}\n" if command[-1].endswith("main") else ""
        return subprocess.CompletedProcess(command, 0, output, "")

    monkeypatch.setattr(policy.subprocess, "run", remote)
    assert policy.main([]) == 0


def test_workflow_runs_policy_for_main_pull_requests() -> None:
    path = Path(__file__).resolve().parents[1] / ".gitea/workflows/ci.yml"
    job = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["promotion-source"]
    assert "pull_request" in job["if"]
    assert "github.base_ref == 'main'" in job["if"]
    assert any(
        step.get("run") == "python3 scripts/check_promotion_source.py"
        for step in job["steps"]
    )
