"""Offline regression tests for the repository or an exact-version installation."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import sys
import tempfile
import unittest
from unittest.mock import patch

SKILL = Path(os.getenv("MD_IMG_TEST_DIR", Path(__file__).resolve().parents[1] / "skills/content/md-img-r2"))
main = runpy.run_path(str(SKILL / "scripts/md_img_r2.py"))["main"]
UPLOAD = ("--apply", "--confirm-upload")
ORIGIN = "https://storage.example.com:9443"
PNG = b"\x89PNG\r\n\x1a\nfixture"


class UploadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "article"
        self.root.mkdir()
        self.md = self.root / "post.md"
        self.original = "![cover](cover.png)"
        self.md.write_text(self.original)
        self.image = self.root / "cover.png"
        self.image.write_bytes(PNG)
        self.backup = self.root / "post.md.bak"
        self.report = self.root / "post.md.image-publish-plan.json"
        env = patch.dict(os.environ, clear=True, R2_ACCOUNT_ID="a"*32, R2_BUCKET="fixture",
                         R2_ACCESS_KEY_ID="mock-id", R2_SECRET_ACCESS_KEY="mock-secret",
                         R2_PUBLIC_BASE_URL="https://cdn.example.com", OTHER="other-private")
        env.start()
        self.addCleanup(env.stop)
        network = patch("http.client.HTTPSConnection")
        self.connection = network.start()
        self.addCleanup(network.stop)
        self.client = self.connection.return_value
        self.client.getresponse.return_value.status = 200

    def invoke(self, *flags):
        output = io.StringIO()
        with patch.object(sys, "argv", ["run", str(self.md), *flags]), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            try:
                code = main()
            except SystemExit as exc:
                code = exc.code
        for value in ("mock-id", "mock-secret", "other-private"):
            self.assertNotIn(value, output.getvalue() + str(code))
            if self.report.is_file() and not self.report.is_symlink():
                self.assertNotIn(value, self.report.read_text())
        return code

    def blocked(self, *flags):
        self.assertNotEqual(self.invoke(*flags), 0)
        self.connection.assert_not_called()
        self.assertEqual(self.md.read_text(), self.original)
        self.assertFalse(self.backup.exists())

    def test_plan_and_confirmations(self):
        self.assertEqual(self.invoke(), 0)
        self.assertEqual(len(json.loads(self.report.read_text())["planned"]), 1)
        for flags in [("--apply",), ("--confirm-upload",), ("--apply", "--confirm-write"),
                      (*UPLOAD, "--confirm-write"), ("--apply", "--url-map", "map.json"),
                      ("--secret-access-key", "mock-secret"), ("--access-key-id", "mock-id")]:
            self.blocked(*flags)

    def test_origins(self):
        for url in ("http://example.com", "https://user@example.com", "https://127.0.0.1",
                    ORIGIN+"/path", ORIGIN+"?query", ORIGIN+"#fragment", "https://example.com:65536"):
            self.blocked(*UPLOAD, "--endpoint", url, "--confirm-endpoint", url)
        for url in (ORIGIN, "https://"+"a"*32+".r2.cloudflarestorage.com.example.com"):
            self.blocked(*UPLOAD, "--endpoint", url)
            self.blocked(*UPLOAD, "--endpoint", url, "--confirm-endpoint", "https://wrong.example.com")
        self.assertEqual(self.invoke(*UPLOAD, "--endpoint", ORIGIN, "--confirm-endpoint", ORIGIN), 0)
        self.assertEqual(self.connection.call_args[0], ("storage.example.com", 9443))

    def test_signed_upload(self):
        self.assertEqual(self.invoke(*UPLOAD), 0)
        self.assertEqual(self.connection.call_args[0][0], "a"*32+".r2.cloudflarestorage.com")
        self.client.request.assert_called_once()
        args, kwargs = self.client.request.call_args
        self.assertEqual(args[0], "PUT")
        self.assertEqual(kwargs["body"], PNG)
        self.assertIn("Credential=mock-id/", kwargs["headers"]["Authorization"])
        self.assertRegex(kwargs["headers"]["Authorization"], r"Signature=[a-f0-9]{64}$")
        for value in ("mock-secret", "other-private"):
            self.assertNotIn(value, repr((args, kwargs)))
        self.assertEqual(self.backup.read_text(), self.original)

    def test_redirect(self):
        self.client.getresponse.return_value.status = 307
        self.assertEqual(self.invoke(*UPLOAD), 2)
        self.client.request.assert_called_once()
        self.client.close.assert_called_once()
        self.assertEqual(self.md.read_text(), self.original)

    def test_file_boundaries(self):
        self.image.write_text("not an image")
        self.blocked(*UPLOAD)
        outside = self.root.parent / "private.png"
        outside.write_bytes(PNG)
        self.image.unlink()
        self.image.symlink_to(outside)
        self.blocked(*UPLOAD)
        self.report.unlink()
        self.report.symlink_to(outside)
        self.blocked()
        self.assertEqual(outside.read_bytes(), PNG)

    def test_offline_map(self):
        os.environ.clear()
        mapping = self.root / "urls.json"
        flags = ("--apply", "--confirm-write", "--url-map", str(mapping))
        for url in ["http://example.com/a", 'https://example.com/a" onclick="x']:
            mapping.write_text(json.dumps({"cover.png": url}))
            self.blocked(*flags)
        mapping.write_text(json.dumps({"cover.png": "https://cdn.example.com/cover.png"}))
        self.assertEqual(self.invoke(*flags), 0)
        self.assertEqual(self.backup.read_text(), self.original)
        self.assertEqual(self.md.read_text(), "![cover](https://cdn.example.com/cover.png)")
        self.connection.assert_not_called()

    def write_map(self, values):
        path = self.root / "map.json"
        path.write_text(json.dumps(values))
        return ("--url-map", str(path))

    def test_mixed_code_and_body_preserve_crlf(self):
        prefix = (
            "- ```md\r\n  ![demo](cover.png)\r\n  ```\r\n"
            "> ~~~\r\n> ![demo](missing.png)\r\n> ~~~\r\n"
            "<pre><img src='cover.png'></pre>\r\n"
            "``![demo](cover.png)`` and <code>![demo](cover.png)</code>\r\n"
        )
        body = '![a][id]\r\n![b][ID]\r\n[id]: cover.png "keep"\r\n'
        self.md.write_bytes((prefix + body).encode())
        url = "https://cdn.example.com/a.png"
        flags = self.write_map({"cover.png": url})
        self.assertEqual(self.invoke(*flags), 0)
        report = json.loads(self.report.read_text())
        self.assertEqual(report["planned"][0]["lines"], [9, 10])
        self.assertEqual(len(report["replacements"]), 1)
        self.assertEqual(self.invoke(*flags, "--apply", "--confirm-write"), 0)
        self.assertEqual(self.md.read_bytes(), (prefix + body.replace("cover.png", url)).encode())
        self.assertEqual(self.backup.read_bytes(), (prefix + body).encode())
        self.connection.assert_not_called()

    def test_aliases_in_map_and_duplicate_keys(self):
        url = "https://cdn.example.com/one.png"
        flags = self.write_map({"cover.png": url, "./cover.png": "https://cdn.example.com/two.png"})
        self.blocked(*flags, "--apply", "--confirm-write")
        Path(flags[1]).write_text('{"cover.png":"https://a.example/x","cover.png":"https://b.example/y"}')
        self.blocked(*flags, "--apply", "--confirm-write")
        flags = self.write_map({"./cover.png": url})
        self.assertEqual(self.invoke(*flags), 0)
        self.assertEqual(json.loads(self.report.read_text())["planned"][0]["planned_url"], url)
        self.assertFalse(self.backup.exists())

    def test_indented_duplicate_definition(self):
        self.original = '![a][id]\n[id]: cover.png\n  [ID]: cover.png\n'
        self.md.write_text(self.original)
        self.blocked(*UPLOAD)
        self.assertIn("duplicate", self.report.read_text())

    def test_html_paths_and_unrelated_attributes(self):
        original = '<img data-src="other.png" src="my cover.png" alt="example">'
        self.md.write_text(original)
        (self.root / "my cover.png").write_bytes(PNG)
        url = "https://cdn.example.com/a.png"
        flags = self.write_map({"my cover.png": url})
        self.assertEqual(self.invoke(*flags, "--apply", "--confirm-write"), 0)
        self.assertEqual(self.md.read_text(), original.replace("my cover.png", url))
        self.connection.assert_not_called()

    def test_invalid_public_base_cannot_leak(self):
        os.environ["R2_PUBLIC_BASE_URL"] = "https://mock-id:mock-secret@cdn.example.com"
        self.blocked(*UPLOAD)

    def test_backup_never_reuses_existing_paths(self):
        self.backup.write_text("first")
        occupied = self.root / "post.md.bak.1"
        occupied.symlink_to(self.image)
        flags = self.write_map({"cover.png": "https://cdn.example.com/a.png"})
        self.assertEqual(self.invoke(*flags, "--apply", "--confirm-write"), 0)
        self.assertEqual(self.image.read_bytes(), PNG)
        self.assertEqual(self.backup.read_text(), "first")
        self.assertEqual((self.root / "post.md.bak.2").read_text(), self.original)
        self.assertEqual(json.loads(self.report.read_text())["backup"], "post.md.bak.2")

    def test_changed_inputs_require_new_preview(self):
        flags = self.write_map({"cover.png": "https://cdn.example.com/a.png"})
        self.assertEqual(self.invoke(*flags), 0)
        self.write_map({"cover.png": "https://cdn.example.com/b.png"})
        self.blocked(*flags, "--apply", "--confirm-write")
        self.assertEqual(self.invoke(*flags), 0)
        self.original += "\nNew edit"
        self.md.write_text(self.original)
        self.blocked(*flags, "--apply", "--confirm-write")


if __name__ == "__main__":
    unittest.main()
