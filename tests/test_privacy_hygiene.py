"""Privacy and repository hygiene tests."""

from pathlib import Path
import re
import unittest

REPO_ROOT = Path(__file__).resolve().parent.parent

SKIP_DIRS = {
    ".git",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "build",
}

SKIP_FILES = {
    Path(__file__).resolve(),
}

FORBIDDEN_PATTERNS = [
    ("macOS user path", re.compile(r"/Users/[A-Za-z0-9._-]+")),
    ("Linux home path", re.compile(r"/home/[A-Za-z0-9._-]+")),
    (
        "Personal email address",
        re.compile(
            r"[A-Za-z0-9._%+-]+@(?:gmail|yahoo|hotmail|outlook|icloud|protonmail|proton)\.(?:com|me)\b",
            re.IGNORECASE,
        ),
    ),
    ("JWT token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b")),
    ("TMDB 32-hex API key", re.compile(r"TMDB_API_KEY\s*=\s*[0-9a-fA-F]{32}\b")),
    ("GitHub PAT", re.compile(r"\b(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b")),
    ("OpenAI API key", re.compile(r"\bsk-proj-[A-Za-z0-9_-]{10,}\b")),
]


def _iter_repo_files():
    """Yield all non-skipped files in the repository."""
    for path in REPO_ROOT.rglob("*"):
        if any(
            part in SKIP_DIRS or part.endswith(".egg-info")
            for part in path.relative_to(REPO_ROOT).parts
        ):
            continue
        if path.is_file():
            yield path


class TestPrivacyHygiene(unittest.TestCase):
    """Verify no secrets, PII, or local artifacts are present in the repo."""

    def test_no_forbidden_files(self):
        forbidden = []
        for path in _iter_repo_files():
            name = path.name
            if name == ".env" or name.endswith(".db") or ".sqlite" in name:
                forbidden.append(str(path.relative_to(REPO_ROOT)))
        self.assertEqual(forbidden, [], f"Forbidden artifact files found: {forbidden}")

    def test_no_forbidden_content(self):
        violations = []
        for path in _iter_repo_files():
            if path.resolve() in SKIP_FILES:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            rel = path.relative_to(REPO_ROOT)
            for label, pattern in FORBIDDEN_PATTERNS:
                if pattern.search(text):
                    violations.append(f"{rel}: matched {label}")
        self.assertEqual(violations, [], f"Privacy hygiene violations: {violations}")


if __name__ == "__main__":
    unittest.main()
