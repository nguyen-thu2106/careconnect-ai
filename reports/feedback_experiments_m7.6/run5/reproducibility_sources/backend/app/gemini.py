"""Small, explicit Gemini connectivity probe using the official REST API."""

import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.config import gemini_settings


class GeminiCheckError(Exception):
    def __init__(self, code: str, message: str, status_code: int = 502):
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def check_gemini_connection() -> dict[str, str]:
    key, model = gemini_settings()
    if not key:
        raise GeminiCheckError(
            "missing_api_key",
            "Paste your Gemini API key into GEMINI_API_KEY in the project root .env file.",
            503,
        )
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]*", model):
        raise GeminiCheckError("invalid_model", "GEMINI_MODEL must be a model ID without models/.", 503)

    payload = {
        "contents": [{"role": "user", "parts": [{"text": "Reply with exactly: CareConnect AI connected"}]}],
        "generationConfig": {"maxOutputTokens": 256},
    }
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urlopen(request, timeout=30) as response:
            data = json.load(response)
    except HTTPError as exc:
        # Never forward Google's raw error body, request headers or credentials.
        errors = {
            400: ("invalid_request", "Gemini rejected the request. Check API key and model configuration."),
            401: ("authentication_failed", "Gemini API key is invalid or expired."),
            403: ("permission_denied", "Gemini access denied. Check key restrictions, project permissions and region."),
            404: ("model_not_found", "Gemini model is unavailable. Update GEMINI_MODEL in .env."),
            429: ("quota_exceeded", "Gemini quota exceeded. Check project quota/billing or try again later."),
        }
        code, message = errors.get(exc.code, ("upstream_error", "Gemini service error. Try again later."))
        exc.close()
        raise GeminiCheckError(code, message) from None
    except (TimeoutError, URLError, OSError):
        raise GeminiCheckError("connection_failed", "Cannot reach Gemini within 30 seconds. Check network, proxy and DNS.", 504) from None
    except (ValueError, UnicodeError):
        raise GeminiCheckError("invalid_response", "Gemini returned an unreadable response.") from None

    try:
        parts = data["candidates"][0]["content"]["parts"]
        text = "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
        if not text:
            raise ValueError
    except (KeyError, IndexError, TypeError, AttributeError, ValueError):
        raise GeminiCheckError("empty_response", "Gemini returned no text. The check has not passed.") from None
    return {"status": "ok", "model": model, "response": text}
