"""Run from backend: python -m app.check_gemini."""

import json
import sys

from app.gemini import GeminiCheckError, check_gemini_connection


def main() -> int:
    try:
        result = check_gemini_connection()
    except GeminiCheckError as exc:
        print(json.dumps({"status": "error", "code": exc.code, "message": str(exc)}))
        return 1
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
