"""The domain package stays pure: no Django, no HTTP, no wall clock (rule.md section 6)."""

import ast
from pathlib import Path

import pytest

import truckwx.domain

DOMAIN_DIR = Path(truckwx.domain.__file__).parent
FORBIDDEN_MODULES = {"django", "httpx", "requests"}
FORBIDDEN_CLOCK_CALLS = {"now", "utcnow", "today"}


def impurities(source: str) -> list[str]:
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            modules = [node.module or ""]
        else:
            modules = []
        found += [f"import {m}" for m in modules if m.split(".")[0] in FORBIDDEN_MODULES]
        if isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_CLOCK_CALLS:
            found.append(f".{node.attr}")
    return found


@pytest.mark.parametrize("path", sorted(DOMAIN_DIR.rglob("*.py")), ids=lambda p: p.name)
def test_domain_module_is_pure(path: Path) -> None:
    assert impurities(path.read_text(encoding="utf-8")) == []


def test_checker_catches_every_forbidden_pattern() -> None:
    source = (
        "import django.conf\n"
        "import httpx\n"
        "from requests import get\n"
        "from datetime import date, datetime\n"
        "datetime.now()\n"
        "date.today()\n"
    )
    assert impurities(source) == [
        "import django.conf",
        "import httpx",
        "import requests",
        ".now",
        ".today",
    ]
