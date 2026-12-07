"""Refuse pull requests that would make promotion require a forced update."""

from __future__ import annotations
import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Sequence

BRANCH_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._/-]{0,253}[A-Za-z0-9])?")
SHA_PATTERN = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class PromotionDecision:
    """The result of applying the pull request promotion policy."""

    allowed: bool
    reason: str


def _valid_branch(value: str) -> bool:
    """Return whether an event branch name is safe and structurally valid."""
    return bool(BRANCH_PATTERN.fullmatch(value)) and ".." not in value


def _valid_sha(value: str | None) -> bool:
    """Return whether a value is a full lowercase commit id."""
    return value is not None and SHA_PATTERN.fullmatch(value) is not None


def evaluate(
    base_ref: str, head_ref: str, main_sha: str | None, develop_sha: str | None
) -> PromotionDecision:
    """Evaluate whether a pull request preserves fast-forward promotion."""
    if not all(_valid_branch(ref) for ref in (base_ref, head_ref)):
        return PromotionDecision(False, "Invalid pull request branch name.")
    if base_ref != "main":
        return PromotionDecision(True, "The pull request does not target main.")
    if not _valid_sha(main_sha):
        return PromotionDecision(False, "The main commit id is missing or invalid.")
    if develop_sha is not None and not _valid_sha(develop_sha):
        return PromotionDecision(False, "The develop commit id is invalid.")
    if head_ref == "develop":
        return PromotionDecision(True, "The pull request promotes develop to main.")
    if develop_sha is None:
        return PromotionDecision(True, "The develop branch does not exist.")
    if develop_sha == main_sha:
        return PromotionDecision(True, "The develop and main branches are aligned.")
    return PromotionDecision(
        False,
        "The change must land on develop first and be promoted with a develop -> main pull request. "
        f"main={main_sha} develop={develop_sha}",
    )


def _remote_sha(branch: str, *, required: bool) -> str | None:
    """Resolve one branch from origin without invoking a shell."""
    result = subprocess.run(
        ["git", "ls-remote", "--heads", "origin", f"refs/heads/{branch}"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"git ls-remote failed for {branch}: {result.stderr.strip()}"
        )
    if not result.stdout.strip():
        if required:
            raise RuntimeError(f"origin/{branch} does not exist")
        return None
    fields = result.stdout.split()
    if len(fields) != 2 or SHA_PATTERN.fullmatch(fields[0]) is None:
        raise RuntimeError(f"origin/{branch} returned an invalid commit id")
    return fields[0]


def main(argv: Sequence[str] | None = None) -> int:
    """Run the promotion-source check from an Actions pull request event."""
    args = sys.argv[1:] if argv is None else argv
    if args:
        print("This command accepts no arguments.", file=sys.stderr)
        return 2
    base_ref = os.environ.get("GITHUB_BASE_REF", "")
    head_ref = os.environ.get("GITHUB_HEAD_REF", "")
    if not _valid_branch(base_ref) or not _valid_branch(head_ref):
        print("Invalid pull request branch name.", file=sys.stderr)
        return 2
    repository = os.environ.get("GITHUB_REPOSITORY", "")
    head_repository = os.environ.get("GITHUB_HEAD_REPOSITORY", repository)
    if head_ref == "develop" and head_repository != repository:
        print(
            "The develop promotion must come from the same repository.", file=sys.stderr
        )
        return 1
    try:
        main_sha = _remote_sha("main", required=True)
        develop_sha = _remote_sha("develop", required=False)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 2
    decision = evaluate(base_ref, head_ref, main_sha, develop_sha)
    print(decision.reason, file=sys.stderr if not decision.allowed else sys.stdout)
    return 0 if decision.allowed else 1


if __name__ == "__main__":
    raise SystemExit(main())
