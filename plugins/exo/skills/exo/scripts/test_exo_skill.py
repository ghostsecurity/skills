#!/usr/bin/env python3
"""Unit tests for exo-skill.py security and binary-handling fixes."""
import argparse
import importlib.util
import json
import pathlib
import tempfile
import unittest
from unittest import mock

SCRIPT_PATH = pathlib.Path(__file__).with_name("exo-skill.py")
spec = importlib.util.spec_from_file_location("exo_skill", SCRIPT_PATH)
exo_skill = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exo_skill)


class TestExoSkillSecurity(unittest.TestCase):
    def test_safe_child_path_accepts_nested_relative(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            dest = exo_skill._safe_child_path(base, "references/guide.md")
            self.assertEqual(dest, (base / "references" / "guide.md").resolve())

    def test_safe_child_path_rejects_traversal_and_absolute(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = pathlib.Path(td)
            for bad in ("../evil.txt", "../../.bashrc", "/etc/passwd", "C:\\Windows\\win.ini", "a/../../b", ""):
                with self.assertRaises(SystemExit):
                    exo_skill._safe_child_path(base, bad)

    def test_load_profile_rejects_traversal(self) -> None:
        for bad in ("../secret", "sub/profile", "..\\secret"):
            with self.assertRaises(SystemExit):
                exo_skill.load_profile(bad)

    def test_load_profile_reads_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = pathlib.Path(td)
            (cfg_dir / "dev.env").write_text("EXO_API_URL=https://example.test\nEXO_API_KEY=k_123\n", encoding="utf-8")
            with mock.patch.object(exo_skill, "CONFIG_DIR", cfg_dir), mock.patch.dict(exo_skill._profile, {}, clear=True):
                exo_skill.load_profile("dev")
                self.assertEqual(exo_skill._profile["EXO_API_URL"], "https://example.test")

    def test_cmd_download_blocks_path_traversal_before_write(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_dir = pathlib.Path(td) / "out"
            fake_skill = {"id": "s1", "name": "demo", "active_version_id": "v1"}
            fake_version = {"files": [{"path": "../../escape.txt", "previewable_as_text": True}]}
            args = argparse.Namespace(skill="s1", version=None, out=str(out_dir))
            with (
                mock.patch.object(exo_skill, "resolve_skill", return_value=fake_skill),
                mock.patch.object(exo_skill, "get_version", return_value=fake_version),
                mock.patch.object(exo_skill, "request") as req_mock,
            ):
                with self.assertRaises(SystemExit):
                    exo_skill.cmd_download(args)
                req_mock.assert_not_called()
            self.assertFalse((pathlib.Path(td).parent / "escape.txt").exists())

    def test_cmd_upload_skips_known_binaries_when_base_version_set(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            folder = pathlib.Path(td)
            (folder / "SKILL.md").write_text("# Demo\n", encoding="utf-8")
            (folder / "assets").mkdir()
            (folder / "assets" / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\xff\xfe")
            (folder / exo_skill.META_FILE).write_text(
                json.dumps({"skill_id": "s1", "version_id": "v1", "binary_files": ["assets/logo.png"]}),
                encoding="utf-8",
            )
            args = argparse.Namespace(skill="s1", folder=str(folder), activate=False, no_base=False)
            captured: dict = {}

            def fake_request(method: str, path: str, body=None):
                if method == "POST":
                    captured["body"] = body
                    return {"new_version_id": "v2"}
                return {"versions": []}

            with (
                mock.patch.object(exo_skill, "resolve_skill", return_value={"id": "s1", "name": "demo"}),
                mock.patch.object(exo_skill, "request", side_effect=fake_request),
            ):
                exo_skill.cmd_upload(args)

            self.assertEqual(captured["body"]["base_version_id"], "v1")
            self.assertEqual([f["path"] for f in captured["body"]["files"]], ["SKILL.md"])

    def test_escape_header_param(self) -> None:
        self.assertEqual(exo_skill._escape_header_param('a"b\r\nc\\d'), 'a\\"bc\\\\d')


if __name__ == "__main__":
    unittest.main()
