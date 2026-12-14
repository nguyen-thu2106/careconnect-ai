import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from fastapi import HTTPException

from app.config import gemini_settings
from app.gemini import GeminiCheckError, check_gemini_connection
from app.main import check_gemini, health


class SettingsTests(unittest.TestCase):
    def test_env_file_and_process_override(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text('GEMINI_API_KEY="file-key"\nGEMINI_MODEL=file-model\n')
            with patch("app.config.ENV_FILE", env_file), patch.dict(os.environ, {}, clear=True):
                self.assertEqual(gemini_settings(), ("file-key", "file-model"))
                with patch.dict(os.environ, {"GEMINI_API_KEY": "process-key"}):
                    self.assertEqual(gemini_settings(), ("process-key", "file-model"))
                env_file.write_text("GEMINI_API_KEY=\nGEMINI_MODEL=\n")
                self.assertEqual(gemini_settings(), ("", "gemini-flash-lite-latest"))


class GeminiTests(unittest.TestCase):
    def setUp(self):
        self.settings = patch("app.gemini.gemini_settings", return_value=("secret-test-key", "gemini-flash-lite-latest"))
        self.settings.start()
        self.addCleanup(self.settings.stop)

    def test_missing_key_does_not_call_google(self):
        with patch("app.gemini.gemini_settings", return_value=("", "model")), patch("app.gemini.urlopen") as call:
            with self.assertRaises(GeminiCheckError) as result:
                check_gemini_connection()
            self.assertEqual(result.exception.code, "missing_api_key")
            call.assert_not_called()

    def test_invalid_model_does_not_call_google(self):
        with patch("app.gemini.gemini_settings", return_value=("key", "models/a?key=bad")), patch("app.gemini.urlopen") as call:
            with self.assertRaises(GeminiCheckError) as result:
                check_gemini_connection()
            self.assertEqual(result.exception.code, "invalid_model")
            call.assert_not_called()

    def test_success_and_request_credentials(self):
        body = {"candidates": [{"content": {"parts": [
            {"text": "private reasoning", "thought": True},
            {"text": "CareConnect AI connected"},
        ]}}]}
        with patch("app.gemini.urlopen", return_value=io.BytesIO(json.dumps(body).encode())) as call:
            result = check_gemini_connection()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["response"], "CareConnect AI connected")
        request = call.call_args.args[0]
        self.assertNotIn("secret-test-key", request.full_url)
        self.assertEqual(request.get_header("X-goog-api-key"), "secret-test-key")
        self.assertEqual(request.method, "POST")
        self.assertEqual(call.call_args.kwargs["timeout"], 30)

    def test_http_errors_are_sanitized(self):
        for status, code in [(400, "invalid_request"), (401, "authentication_failed"),
                             (403, "permission_denied"), (404, "model_not_found"),
                             (429, "quota_exceeded"), (500, "upstream_error")]:
            with self.subTest(status=status):
                error = HTTPError("https://example.com", status, "secret-test-key", {}, io.BytesIO(b"secret-test-key"))
                with patch("app.gemini.urlopen", side_effect=error), self.assertRaises(GeminiCheckError) as result:
                    check_gemini_connection()
                self.assertEqual(result.exception.code, code)
                self.assertNotIn("secret-test-key", str(result.exception))

    def test_network_errors(self):
        for error in [TimeoutError(), URLError("secret-test-key"), OSError("network")]:
            with self.subTest(error=type(error).__name__):
                with patch("app.gemini.urlopen", side_effect=error), self.assertRaises(GeminiCheckError) as result:
                    check_gemini_connection()
                self.assertEqual(result.exception.status_code, 504)

    def test_empty_blocked_and_malformed_responses_fail(self):
        for body in [b"bad-json", b"[]", b"{}", b'{"promptFeedback":{"blockReason":"SAFETY"}}',
                     b'{"candidates":[{"content":{"parts":[]}}]}']:
            with self.subTest(body=body):
                with patch("app.gemini.urlopen", return_value=io.BytesIO(body)), self.assertRaises(GeminiCheckError):
                    check_gemini_connection()

    def test_route_maps_errors_and_health_stays_independent(self):
        with patch("app.main.check_gemini_connection", side_effect=GeminiCheckError("missing_api_key", "Missing key", 503)):
            self.assertEqual(health(), {"status": "ok"})
            with self.assertRaises(HTTPException) as result:
                check_gemini()
            self.assertEqual(result.exception.status_code, 503)
            self.assertEqual(result.exception.detail["code"], "missing_api_key")


if __name__ == "__main__":
    unittest.main()
