"""Check configured library paths and restoring a saved recommendation."""
import json
import os
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from folio import config, server


class Installation(unittest.TestCase):
    def test_user_paths_are_stable_and_environment_wins(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True):
            path = Path(tmp) / "config.json"
            with patch.object(config, "CONFIG", path):
                path.write_text(json.dumps({"courses": tmp, "references": "~/books"}))
                self.assertEqual(config.courses(), Path(tmp))
                self.assertEqual(config.references(), Path.home() / "books")
                os.environ["FOLIO_COURSES"] = str(Path(tmp)/"override")
                self.assertEqual(config.courses(), Path(tmp)/"override")
                path.write_text(json.dumps({"references": "relative"}))
                with self.assertRaisesRegex(ValueError, "absolute"):
                    config.references()

    def test_resume_never_starts_an_editorial_job(self):
        http = SimpleNamespace(server_port=1234, serve_forever=lambda: None)
        with patch.object(server, "HTTPServer", return_value=nullcontext(http)), \
                patch.object(server, "Session") as factory, patch("webbrowser.open") as browser, \
                patch("builtins.print"):
            session = factory.return_value
            session.memory.worker = session.editor.worker = None
            session.editor.messages = ["request", "recommendation"]
            for saved in (True, False):
                session.editor.offer = saved
                server.serve(None, open_browser=True, resume_review=True)
                self.assertEqual(browser.call_args.args[0].endswith("#book"), saved)
            session.editor.schedule.assert_not_called()
