"""The tracked commit-msg hook (rule.md sections 1 and 2)."""

import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]


def run_hook(message: str, tmp_path: Path) -> subprocess.CompletedProcess[str]:
    msg_file = tmp_path / "COMMIT_EDITMSG"
    msg_file.write_text(message, encoding="utf-8")
    # `git hook run` runs the hook with git's own shell, on every platform.
    return subprocess.run(
        ["git", "-c", "core.hooksPath=.githooks", "hook", "run", "commit-msg", "--", msg_file],
        cwd=REPO,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "header",
    [
        # The first and last scopes of rule.md's list, which spans several lines.
        "feat(backend): add the health endpoint",
        "docs(stories): add story 05",
        "fix(recommend)!: rank no-forecast routes last",
        "style: format the domain package",
    ],
)
def test_accepts_listed_scopes_and_no_scope(header: str, tmp_path: Path) -> None:
    result = run_hook(f"{header}\n\nWhy.\n\nRefs: STORY-05\n", tmp_path)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize(
    ("header", "scope"), [("docs(readme): x y", "readme"), ("test(explain): x y", "explain")]
)
def test_rejects_a_scope_rule_md_does_not_list(header: str, scope: str, tmp_path: Path) -> None:
    result = run_hook(f"{header}\n\nRefs: STORY-05\n", tmp_path)
    assert result.returncode == 1
    assert f"scope '{scope}' is not in rule.md section 1" in result.stderr


def test_still_rejects_ai_attribution(tmp_path: Path) -> None:
    result = run_hook(
        "docs(docs): add it\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n", tmp_path
    )
    assert result.returncode == 1


def test_rejects_a_body_line_over_72_characters(tmp_path: Path) -> None:
    result = run_hook(f"docs(docs): add it\n\nWhy {'x' * 69}\n\nRefs: STORY-08\n", tmp_path)
    assert result.returncode == 1
    assert "body line is 73 chars; max 72" in result.stderr


def test_accepts_a_72_character_body_line_counting_characters_not_bytes(
    tmp_path: Path,
) -> None:
    # 72 characters, 84 bytes in UTF-8: "→" and "é" are multi-byte.
    line = "→ é " * 4 + "x" * 56
    assert len(line) == 72
    result = run_hook(f"docs(docs): add it\n\n{line}\n\nRefs: STORY-08\n", tmp_path)
    assert result.returncode == 0, result.stderr
