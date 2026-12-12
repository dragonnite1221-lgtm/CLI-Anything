"""The preview server permits its current bundle, not arbitrary outside links."""

import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

from cli_hub.preview import start_static_server


class PreviewHttpBoundaryTests(unittest.TestCase):
    def test_external_symlinks_are_denied_but_current_bundle_is_served(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            session = base / "session"
            bundle = base / "bundle"
            session.mkdir()
            bundle.mkdir()
            (session / "session.json").write_text("{}", encoding="utf-8")
            (bundle / "manifest.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            outside = base / "private.txt"
            outside.write_text("private marker", encoding="utf-8")
            try:
                (session / "current").symlink_to(bundle, target_is_directory=True)
                (session / "leak.txt").symlink_to(outside)
                (bundle / "leak.txt").symlink_to(outside)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            server, url = start_static_server(str(session))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"{url}/current/manifest.json") as response:
                    self.assertEqual(json.load(response), {"ok": True})
                for path in ("leak.txt", "current/leak.txt"):
                    with self.subTest(path=path):
                        with self.assertRaises(HTTPError) as error:
                            urlopen(f"{url}/{path}")
                        self.assertEqual(error.exception.code, 403)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_republished_current_bundle_is_served_and_old_bundle_is_denied(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            session = base / "session"
            first = base / "bundle-1"
            second = base / "bundle-2"
            for path in (session, first, second):
                path.mkdir()
            (session / "session.json").write_text("{}", encoding="utf-8")
            (first / "manifest.json").write_text(json.dumps({"n": 1}), encoding="utf-8")
            (second / "manifest.json").write_text(json.dumps({"n": 2}), encoding="utf-8")
            current = session / "current"
            try:
                current.symlink_to(first, target_is_directory=True)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            server, url = start_static_server(str(session))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                with urlopen(f"{url}/current/manifest.json") as response:
                    self.assertEqual(json.load(response), {"n": 1})
                current.unlink()
                current.symlink_to(second, target_is_directory=True)
                with urlopen(f"{url}/current/manifest.json") as response:
                    self.assertEqual(json.load(response), {"n": 2})
                (session / "stale").symlink_to(first, target_is_directory=True)
                with self.assertRaises(HTTPError) as error:
                    urlopen(f"{url}/stale/manifest.json")
                self.assertEqual(error.exception.code, 403)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)

    def test_directory_index_symlinks_outside_the_roots_are_denied(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            session = base / "session"
            bundle = base / "bundle"
            leaky = session / "leaky"
            for path in (session, bundle, leaky, bundle / "page", session / "plain"):
                path.mkdir()
            (session / "session.json").write_text("{}", encoding="utf-8")
            (bundle / "manifest.json").write_text("{}", encoding="utf-8")
            (bundle / "page" / "index.html").write_text("bundle page", encoding="utf-8")
            (session / "plain" / "index.htm").write_text("session page", encoding="utf-8")
            outside = base / "private.html"
            outside.write_text("private marker", encoding="utf-8")
            try:
                (session / "current").symlink_to(bundle, target_is_directory=True)
                (leaky / "index.html").symlink_to(outside)
                (bundle / "page" / "index.htm").symlink_to(outside)
                (bundle / "leaky").mkdir()
                (bundle / "leaky" / "index.htm").symlink_to(outside)
            except (OSError, NotImplementedError) as exc:
                self.skipTest(f"symlinks unavailable: {exc}")
            server, url = start_static_server(str(session))
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                for path in ("leaky/", "current/leaky/"):
                    with self.subTest(path=path):
                        with self.assertRaises(HTTPError) as error:
                            urlopen(f"{url}/{path}")
                        self.assertEqual(error.exception.code, 403)
                # The index the server actually picks is checked: index.html wins over the outside index.htm.
                for path, body in (("current/page/", "bundle page"), ("plain/", "session page")):
                    with self.subTest(path=path):
                        with urlopen(f"{url}/{path}") as response:
                            self.assertEqual(response.read().decode("utf-8"), body)
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
