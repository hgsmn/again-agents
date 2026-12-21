"""Memory write guards (SPEC §10.5)."""

from __future__ import annotations

import pytest

from app.memory.guards import (
    MemoryGuardError,
    check_entry,
    check_no_secret,
    check_rate,
    find_secret,
)

# Values built from pieces: the repository never holds a credential-shaped string.
PEM = "-----BEGIN " + "RSA PRIVATE KEY-----\nMIIEow...\n-----END RSA PRIVATE KEY-----"
OPENSSH = "-----BEGIN " + "OPENSSH PRIVATE KEY-----"
JWT = (
    "eyJ"
    + "hbGciOiJIUzI1NiJ9"
    + "."
    + "eyJ"
    + "zdWIiOiIxMjM0NTY3ODkwIn0"
    + "."
    + "abcdefghijklmnop"
)


@pytest.mark.parametrize(
    ("text", "name"),
    [
        (PEM, "private_key"),
        (OPENSSH, "private_key"),
        ("use " + "ghp_" + "A" * 36 + " for CI", "github_token"),
        ("gho_" + "b1" * 18, "github_token"),
        ("ghs_" + "Z9" * 18, "github_token"),
        ("github_pat_" + "11ABCDE" * 5, "github_pat"),
        ("OPENAI=" + "sk-" + "a1B2" * 6, "sk_key"),
        ("sk-proj-" + "x" * 30, "sk_key"),
        ("aws " + "AKIA" + "ABCDEFGHIJKLMNOP", "aws_access_key"),
        ("Authorization: Bearer " + JWT, "jwt"),
        ("api_key=" + "0123456789abcdef" * 3, "keyword_value"),
        ('token: "' + "QUJ1" * 11 + '"', "keyword_value"),
        ("SECRET " + "a1" * 21, "keyword_value"),
        ("export GITHUB_TOKEN=" + "Ab3" * 14, "keyword_value"),
        ("password=" + "Zm9vYmFy" * 6 + "==", "keyword_value"),
    ],
)
def test_each_secret_pattern_is_refused(text: str, name: str) -> None:
    assert find_secret(text) == name
    with pytest.raises(MemoryGuardError) as exc:
        check_no_secret("title", text)
    assert exc.value.code == "secret_detected"
    assert text not in str(exc.value)


@pytest.mark.parametrize(
    "text",
    [
        "Les tests d'intégration se lancent avec make it ; le token est fourni par OpenShell.",
        "See https://github.com/InseeFrLab/vite-insee-starter/blob/main/src/routes/index.tsx#L42",
        "Clone https://gitlab.example.org/group/subgroup/project-with-a-very-long-name-for-testing.git",
        "The commit 3f2a9c8e1b7d4a6f0e5c2b9a8d7f6e5c4b3a2918 fixed the flaky test",  # no keyword
        "Set the secret name to proj-demo-memory in the provider list",
        "sk-learn is the scikit-learn package name",
        "Use the `password` field of the form, never log it.",
        "Token budget: 100 USD per project; key alias proj-1234",
        "Run `uv run pytest -k test_secret_patterns` before pushing.",
        "https://example.com/api/token/refresh-access-credentials-for-service-accounts",
        "src/auth/token_refresh/handlers/github_app_installation.py",
        "api_key_rotation_schedule_for_production_cluster",
        "monkey-patching-the-http-client-in-integration-tests-only",
        "The token: see docs/operations/runbooks/rotating-project-credentials.md",
        "password " + "a" * 60,  # no digit: not a generated secret
    ],
)
def test_normal_text_is_accepted(text: str) -> None:
    assert find_secret(text) is None


def test_sizes_and_tags() -> None:
    assert check_entry("t", "c", ["a", "b-2", "a"]) == ["a", "b-2"]
    for title, content, tags in [
        ("", "c", []),
        ("   ", "c", []),
        ("x" * 201, "c", []),
        ("t", "x" * 8001, []),
        ("t", "c", [f"t{i}" for i in range(11)]),
        ("t", "c", ["Upper"]),
        ("t", "c", ["x" * 31]),
        ("t", "c", ["with space"]),
    ]:
        with pytest.raises(MemoryGuardError) as exc:
            check_entry(title, content, tags)
        assert exc.value.code == "validation_error"
    check_entry("x" * 200, "x" * 8000, [f"t{i}" for i in range(10)])


def test_secret_in_title_or_tags_is_refused() -> None:
    with pytest.raises(MemoryGuardError):
        check_entry("ghp_" + "A" * 36, "content", [])


def test_guards_run_in_linear_time() -> None:
    import time

    started = time.perf_counter()
    for text in ["key" + " " * 7997, "key:" * 2000, "token " * 1300, "a" * 8000, "=" * 8000]:
        find_secret(text)
    assert time.perf_counter() - started < 0.5


def test_title_is_stripped_before_length_check() -> None:
    check_entry("  " + "x" * 200 + "  ", "c", [])


def test_rate_limit() -> None:
    check_rate(19, 20)
    with pytest.raises(MemoryGuardError) as exc:
        check_rate(20, 20)
    assert exc.value.code == "rate_limited"
    with pytest.raises(MemoryGuardError):
        check_rate(0, 0)


@pytest.mark.parametrize(("title", "content"), [("a\x00b", "c"), ("a", "b\x00c")])
def test_nul_character_is_refused(title: str, content: str) -> None:
    """PostgreSQL cannot store it: a clear refusal instead of a database error."""
    with pytest.raises(MemoryGuardError) as caught:
        check_entry(title, content, [])
    assert caught.value.code == "validation_error"
