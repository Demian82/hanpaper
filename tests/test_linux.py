"""Unit tests for Linux compatibility helpers (dark mode, reveal, CLI PATH, Tectonic arch, LibreOffice fontconfig).
Run: python -m unittest discover -s tests"""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hanpaper"))
import app  # noqa: E402
import docxsrc  # noqa: E402
import llm  # noqa: E402
import paths  # noqa: E402
import texsrc  # noqa: E402


class LinuxCompatTest(unittest.TestCase):
    def test_linux_dark_portal_prefer_dark_and_light(self):
        dark_res = subprocess.CompletedProcess([], 0, stdout="(<<uint32 1>>,)\n", stderr="")
        light_res = subprocess.CompletedProcess([], 0, stdout="(<<uint32 2>>,)\n", stderr="")
        with mock.patch("app.subprocess.run", return_value=dark_res):
            self.assertTrue(app._linux_dark())
        with mock.patch("app.subprocess.run", return_value=light_res):
            self.assertFalse(app._linux_dark())

    def test_linux_dark_gsettings_and_env_fallback(self):
        fail = subprocess.CompletedProcess([], 1, stdout="", stderr="err")
        gset_dark = subprocess.CompletedProcess([], 0, stdout="'prefer-dark'\n", stderr="")
        with mock.patch("app.subprocess.run", side_effect=[fail, gset_dark]):
            self.assertTrue(app._linux_dark())
        with mock.patch("app.subprocess.run", side_effect=OSError("no gdbus")), \
             mock.patch.dict(os.environ, {"GTK_THEME": "Adwaita:dark"}, clear=False):
            self.assertTrue(app._linux_dark())
        with mock.patch("app.subprocess.run", side_effect=OSError("no gdbus")), \
             mock.patch.dict(os.environ, {"GTK_THEME": "Adwaita"}, clear=False):
            self.assertFalse(app._linux_dark())

    def test_reveal_linux_dbus_then_xdg_open_fallback(self):
        with mock.patch.object(paths, "WIN", False), mock.patch.object(paths, "MAC", False):
            ok = subprocess.CompletedProcess([], 0, stdout=b"", stderr=b"")
            with mock.patch("app.subprocess.run", return_value=ok) as m_run, \
                 mock.patch("app.subprocess.Popen") as m_popen:
                app.reveal("/tmp/a'b c.pdf")
                m_run.assert_called_once()
                self.assertIn("file:///tmp/a%27b%20c.pdf", m_run.call_args[0][0][-2])
                m_popen.assert_not_called()

            fail = subprocess.CompletedProcess([], 1, stdout=b"", stderr=b"")
            with mock.patch("app.subprocess.run", return_value=fail), \
                 mock.patch("app.subprocess.Popen") as m_popen:
                app.reveal("/tmp/nonexistent.pdf")
                m_popen.assert_called_once_with(["xdg-open", "/tmp"])
            with mock.patch("app.subprocess.run", return_value=fail), \
                 mock.patch("app.subprocess.Popen") as m_popen:
                app.reveal("/tmp")
                m_popen.assert_called_once_with(["xdg-open", "/tmp"])

    def test_llm_env_adds_existing_cli_dirs_on_unix(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(paths, "WIN", False), \
                 mock.patch.object(paths, "cli_dirs", return_value=[td]), \
                 mock.patch.dict(os.environ, {"PATH": "/usr/bin", "CLAUDECODE": "1"}, clear=True):
                env = llm._env()
                self.assertNotIn("CLAUDECODE", env)
                self.assertEqual(env["PATH"].split(os.pathsep), ["/usr/bin", td])

    def test_soffice_env_writes_fontconfig_on_linux(self):
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(paths, "LINUX", True):
                env = docxsrc._soffice_env(td)
                fc = env.get("FONTCONFIG_FILE")
                self.assertTrue(fc and os.path.isfile(fc))
                with open(fc, encoding="utf-8") as f:
                    body = f.read()
                self.assertIn("NanumGothic", body)
                self.assertIn("NanumMyeongjo", body)
                self.assertIn(os.path.join(paths.STATIC, "fonts"), body)

    def test_tectonic_asset_selection_linux_architectures(self):
        captured = []

        def fake_urlopen(req, timeout=120):
            captured.append(req.full_url)
            raise OSError("stop before download")

        for machine, want in (("x86_64", "x86_64-unknown-linux-musl"), ("aarch64", "aarch64-unknown-linux-musl")):
            captured.clear()
            with mock.patch.object(texsrc, "tectonic_exe", return_value=None), \
                 mock.patch.object(texsrc.sys, "platform", "linux"), \
                 mock.patch.object(texsrc.platform, "machine", return_value=machine), \
                 mock.patch("texsrc.urllib.request.urlopen", side_effect=fake_urlopen):
                with self.assertRaises(RuntimeError):
                    texsrc.ensure_tectonic()
                self.assertEqual(len(captured), 1)
                self.assertIn(want, captured[0])


if __name__ == "__main__":
    unittest.main()
