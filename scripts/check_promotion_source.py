"""Refuse pull requests into main and verify fast-forward promotions."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from typing import Sequence

BRANCH_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._/-]{0,253}[A-Za-z0-9])?")
SHA_PATTERN = re.compile(r"[0-9a-f]{40}")
MAIN_REFUSAL = (
    "Land the change on develop with a squash pull request, then promote by a "
    "fast-forward push of the exact develop commit to main; pull requests into "
    "main are not accepted."
)


@dataclass(frozen=True)
class PromotionDecision:
    """The result of applying the pull request promotion policy."""

    allowed: bool
    reason: str


def _valid_branch(value: str) -> bool:
    """Return whether an event branch name is safe and structurally valid."""
    return bool(BRANCH_PATTERN.fullmatch(value)) and ".." not in value


def _valid_sha(value: str) -> bool:
    """Return whether a value is a full lowercase commit id."""
    return SHA_PATTERN.fullmatch(value) is not None


def evaluate(base_ref: str, head_ref: str) -> PromotionDecision:
    """Evaluate whether a pull request targets an accepted branch."""
    if not all(_valid_branch(ref) for ref in (base_ref, head_ref)):
        return PromotionDecision(False, "Invalid pull request branch name.")
    if base_ref == "main":
        return PromotionDecision(False, MAIN_REFUSAL)
    return PromotionDecision(True, "The pull request does not target main.")


def _commit_exists(commit_id: str) -> bool:
    """Return whether a commit exists in the local repository."""
    result = subprocess.run(
        ["git", "cat-file", "-e", f"{commit_id}^{{commit}}"],
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode == 0


def verify_fast_forward(main_sha: str, develop_sha: str) -> PromotionDecision:
    """Verify that main can move to the exact develop commit by fast-forward."""
    if not _valid_sha(main_sha) or not _valid_sha(develop_sha):
        return PromotionDecision(
            False, "Both commit ids must be full lowercase SHA-1 values."
        )
    if not _commit_exists(main_sha):
        return PromotionDecision(
            False, f"The main commit does not exist locally: {main_sha}"
        )
    if not _commit_exists(develop_sha):
        return PromotionDecision(
            False, f"The develop commit does not exist locally: {develop_sha}"
        )
    result = subprocess.run(
        ["git", "merge-base", "--is-ancestor", main_sha, develop_sha],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return PromotionDecision(
            True,
            f"Fast-forward verified: main {main_sha} may move to develop {develop_sha}.",
        )
    if result.returncode == 1:
        return PromotionDecision(
            False,
            f"Fast-forward refused: main {main_sha} is not an ancestor of develop {develop_sha}.",
        )
    detail = result.stderr.strip() or "git merge-base failed"
    return PromotionDecision(
        False, f"Unable to verify the commit relationship: {detail}"
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the pull request refusal or fast-forward verification mode."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args:
        if len(args) != 3 or args[0] != "verify-fast-forward":
            print(
                "Usage: check_promotion_source.py [verify-fast-forward <main-sha> <develop-sha>]",
                file=sys.stderr,
            )
            return 2
        decision = verify_fast_forward(args[1], args[2])
    else:
        decision = evaluate(
            os.environ.get("GITHUB_BASE_REF", ""),
            os.environ.get("GITHUB_HEAD_REF", ""),
        )
    print(decision.reason, file=sys.stdout if decision.allowed else sys.stderr)
    return 0 if decision.allowed else 1


if __name__ == "__main__":
    raise SystemExit(main())
