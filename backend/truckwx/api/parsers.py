"""JSON request bodies with a size cap (ARCHITECTURE §3.3).

DRF reads the body stream itself, so Django's `DATA_UPLOAD_MAX_MEMORY_SIZE` never applies to
JSON; this parser enforces the cap before anything is read. The largest legitimate body, a
route set of 3 x 10,000 vertices sent back to `/assessments` or `/heatmap`, is about 1.2 MB.
"""

from collections.abc import Mapping
from typing import Any, Final

from rest_framework import exceptions, status
from rest_framework.parsers import JSONParser

MAX_BODY_BYTES: Final = 2 * 1024 * 1024


class BodyTooLarge(exceptions.APIException):
    status_code = status.HTTP_413_REQUEST_ENTITY_TOO_LARGE
    default_code = "body_too_large"
    default_detail = "The request body is larger than 2 MB."


class LimitedJSONParser(JSONParser):
    def parse(
        self,
        stream: Any,  # noqa: ANN401 - DRF's untyped stream
        media_type: str | None = None,
        parser_context: Mapping[str, Any] | None = None,
    ) -> Any:  # noqa: ANN401 - parsed JSON
        meta = parser_context["request"].META if parser_context else {}
        try:
            length = int(meta.get("CONTENT_LENGTH") or 0)
        except ValueError:
            length = 0  # Django then reads no body at all
        if length > MAX_BODY_BYTES:
            raise BodyTooLarge
        return super().parse(stream, media_type, parser_context)
