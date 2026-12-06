"""The rule.md §6 error shape, checked the same way by every API test (later stories too)."""

import json
import re
from typing import Any

from django.http import HttpResponseBase

CODE = re.compile(r"[a-z]+(?:_[a-z]+)*")


def assert_error(response: HttpResponseBase, status: int, code: str) -> dict[str, Any]:
    """Assert `response` is `status` with `{"error": {"code", "message", "details"?}}`.

    Returns the `error` object so the caller can check `details`.
    """
    assert response.status_code == status, response.content
    assert response["Content-Type"] == "application/json"
    body = json.loads(response.content)
    assert set(body) == {"error"}
    error = body["error"]
    assert {"code", "message"} <= set(error) <= {"code", "message", "details"}
    assert CODE.fullmatch(error["code"]), error["code"]
    assert error["code"] == code
    assert isinstance(error["message"], str)
    assert error["message"].strip()
    if "details" in error:
        assert isinstance(error["details"], dict)
    return error
