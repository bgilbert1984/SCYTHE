import io
import logging
import pathlib
import threading
import unittest
import urllib.request

from flask import Flask
from werkzeug.serving import make_server

import log_redaction
from log_redaction import RedactingStream, redact

HERE = pathlib.Path(__file__).resolve().parent
CANARY = "canary-s3cret"


class RedactTests(unittest.TestCase):
    def test_secret_parameters_are_masked_and_the_rest_is_kept(self):
        for name in ("token", "bootstrap_token", "api_key", "admin_key", "key", "t%6Fken", "TOKEN"):
            with self.subTest(name=name):
                line = f'"GET /s?since=7&{name}={CANARY}&dsl=a HTTP/1.1" 200'
                self.assertEqual(redact(line), f'"GET /s?since=7&{name}=REDACTED&dsl=a HTTP/1.1" 200')

    def test_ordinary_parameters_are_untouched(self):
        line = "GET /api/x?since=7&mission=abc&code=12&monkey=1 HTTP/1.1"
        self.assertEqual(redact(line), line)

    def test_stream_used_by_eventlet(self):
        sink = io.StringIO()
        RedactingStream(sink).write(f'127.0.0.1 - - "GET /s?token={CANARY} HTTP/1.1" 200\n')
        self.assertNotIn(CANARY, sink.getvalue())
        self.assertIn("token=REDACTED", sink.getvalue())


class FilterTests(unittest.TestCase):
    def capture(self, name, message, *args):
        log_redaction.install()
        logger = logging.getLogger(name)
        with self.assertLogs(logger, "INFO") as seen:
            logger.info(message, *args)
        return seen.records[0]

    def test_uvicorn_access_record_keeps_its_arguments(self):
        record = self.capture("uvicorn.access", '%s - "%s %s HTTP/%s" %d', "127.0.0.1:1", "GET", f"/ws?token={CANARY}", "1.1", 200)
        self.assertEqual(len(record.args), 5)
        self.assertNotIn(CANARY, record.getMessage())

    def test_name_in_the_format_and_value_in_an_argument(self):
        record = self.capture("uvicorn.error", "opened /ws?token=%s", CANARY)
        self.assertEqual(record.getMessage(), "opened /ws?token=REDACTED")

    def test_a_real_werkzeug_request_line(self):
        log_redaction.install()
        app = Flask(__name__)
        app.add_url_rule("/s", "s", lambda: "ok")
        server = make_server("127.0.0.1", 0, app)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with self.assertLogs("werkzeug", "INFO") as seen:
                urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/s?token={CANARY}", timeout=10).read()
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=10)
        logged = "\n".join(seen.output)
        self.assertIn("token=REDACTED", logged)
        self.assertNotIn(CANARY, logged)


class EntryPointTests(unittest.TestCase):
    def test_every_server_installs_the_filter(self):
        for name in ("scythe_orchestrator.py", "rf_scythe_api_server.py", "mcp_server.py", "rf_voxel_processor.py"):
            with self.subTest(server=name):
                self.assertIn("log_redaction.install()", (HERE / name).read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
