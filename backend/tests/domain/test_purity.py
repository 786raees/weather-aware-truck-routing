"""The domain package stays pure: no Django, no I/O, no wall clock (rule.md section 6)."""

import ast
from pathlib import Path

import pytest

import truckwx.domain

DOMAIN_DIR = Path(truckwx.domain.__file__).parent
FORBIDDEN_MODULES = {
    # Frameworks and network access.
    "django",
    "httpx",
    "requests",
    "urllib",
    "http",
    "socket",
    # Files, processes and the operating system.
    "os",
    "io",
    "pathlib",
    "shutil",
    "subprocess",
    "sys",
    # Wall clock and dynamic imports.
    "time",
    "importlib",
}
FORBIDDEN_BUILTIN_CALLS = {"open", "input", "__import__", "exec", "eval", "compile"}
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
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in FORBIDDEN_BUILTIN_CALLS
        ):
            found.append(f"{node.func.id}()")
    return found


@pytest.mark.parametrize("path", sorted(DOMAIN_DIR.rglob("*.py")), ids=lambda p: p.name)
def test_domain_module_is_pure(path: Path) -> None:
    assert impurities(path.read_text(encoding="utf-8")) == []


def test_checker_catches_every_forbidden_pattern() -> None:
    source = (
        "import django.conf\n"
        "import httpx\n"
        "from requests import get\n"
        "from urllib.request import urlopen\n"
        "import socket, time, importlib\n"
        "from datetime import date, datetime\n"
        "datetime.now()\n"
        "date.today()\n"
        "open('checkpoints.json')\n"
        "__import__('os')\n"
        "import sys\n"
        "exec('x = 1')\n"
        "eval('1')\n"
        "compile('1', '<string>', 'eval')\n"
    )
    # ast.walk is breadth-first, so compare as sets rather than in source order.
    assert sorted(impurities(source)) == sorted(
        [
            "import django.conf",
            "import httpx",
            "import requests",
            "import urllib.request",
            "import socket",
            "import time",
            "import importlib",
            ".now",
            ".today",
            "open()",
            "__import__()",
            "import sys",
            "exec()",
            "eval()",
            "compile()",
        ]
    )
