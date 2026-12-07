"""Contracts for pull request refusal and fast-forward promotion checks."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from scripts import check_promotion_source as policy


@pytest.mark.parametrize(
    ("base", "head", "allowed", "reason"),
    (
        ("main", "develop", False, "pull requests into main are not accepted"),
        ("main", "topic", False, "fast-forward push"),
        ("develop", "topic", True, "does not target main"),
        ("release", "develop", True, "does not target main"),
        ("bad..name", "topic", False, "Invalid pull request branch name"),
        ("develop", "bad..name", False, "Invalid pull request branch name"),
        ("", "topic", False, "Invalid pull request branch name"),
    ),
)
def test_evaluate_all_policy_branches(
    base: str, head: str, allowed: bool, reason: str
) -> None:
    decision = policy.evaluate(base, head)
    assert decision.allowed is allowed
    assert reason in decision.reason


def _git(repository: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repository, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()


@pytest.fixture
def commit_graph(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[str, str, str]:
    _git(tmp_path, "init")
    _git(tmp_path, "config", "user.name", "Policy Test")
    _git(tmp_path, "config", "user.email", "policy@example.invalid")
    (tmp_path / "content").write_text("main\n", encoding="utf-8")
    _git(tmp_path, "add", "content")
    _git(tmp_path, "commit", "-m", "main")
    main_sha = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "branch", "diverged")
    (tmp_path / "content").write_text("develop\n", encoding="utf-8")
    _git(tmp_path, "commit", "-am", "develop")
    develop_sha = _git(tmp_path, "rev-parse", "HEAD")
    _git(tmp_path, "checkout", "diverged")
    (tmp_path / "other").write_text("other\n", encoding="utf-8")
    _git(tmp_path, "add", "other")
    _git(tmp_path, "commit", "-m", "diverged")
    diverged_sha = _git(tmp_path, "rev-parse", "HEAD")
    monkeypatch.chdir(tmp_path)
    return main_sha, develop_sha, diverged_sha


def test_verify_fast_forward_accepts_ancestor_and_equal(
    commit_graph: tuple[str, str, str],
) -> None:
    main_sha, develop_sha, _ = commit_graph
    assert policy.verify_fast_forward(main_sha, develop_sha).allowed
    assert policy.verify_fast_forward(develop_sha, develop_sha).allowed
    assert policy.main(["verify-fast-forward", main_sha, develop_sha]) == 0


def test_verify_fast_forward_rejects_non_ancestor(
    commit_graph: tuple[str, str, str],
) -> None:
    _, develop_sha, diverged_sha = commit_graph
    decision = policy.verify_fast_forward(diverged_sha, develop_sha)
    assert not decision.allowed
    assert "not an ancestor" in decision.reason


@pytest.mark.parametrize("missing_index", (0, 1))
def test_verify_fast_forward_rejects_missing_commits(
    commit_graph: tuple[str, str, str], missing_index: int
) -> None:
    main_sha, develop_sha, _ = commit_graph
    commits = [main_sha, develop_sha]
    commits[missing_index] = "f" * 40
    decision = policy.verify_fast_forward(*commits)
    assert not decision.allowed
    assert "does not exist locally" in decision.reason


@pytest.mark.parametrize("invalid", ("short", "A" * 40, "g" * 40))
def test_verify_fast_forward_rejects_invalid_commit_ids(invalid: str) -> None:
    decision = policy.verify_fast_forward(invalid, "1" * 40)
    assert not decision.allowed
    assert "full lowercase SHA-1" in decision.reason


def test_cli_pull_request_exit_codes(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    monkeypatch.setenv("GITHUB_HEAD_REF", "develop")
    assert policy.main([]) == 1
    assert "pull requests into main are not accepted" in capsys.readouterr().err
    monkeypatch.setenv("GITHUB_BASE_REF", "develop")
    assert policy.main([]) == 0


def test_cli_rejects_invalid_arguments() -> None:
    assert policy.main(["verify-fast-forward", "only-one-sha"]) == 2
    assert policy.main(["unknown"]) == 2


def test_workflow_refuses_main_pull_requests() -> None:
    path = Path(__file__).resolve().parents[1] / ".gitea/workflows/ci.yml"
    job = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["promotion-source"]
    assert job["name"] == "Refuse pull requests into main"
    assert "pull_request" in job["if"]
    assert "github.base_ref == 'main'" in job["if"]
    assert job["env"] == {
        "GITHUB_BASE_REF": "${{ github.base_ref }}",
        "GITHUB_HEAD_REF": "${{ github.head_ref }}",
    }
    assert any(
        step.get("run") == "python3 scripts/check_promotion_source.py"
        for step in job["steps"]
    )
