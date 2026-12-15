import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from moneylog import updater
from moneylog.updater import is_newer, parse_version, pick


class VersionTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(parse_version("V2.1"), (2, 1))
        self.assertEqual(parse_version("1.0"), (1, 0))
        self.assertEqual(parse_version("dev"), (0, 0))

    def test_is_newer(self):
        self.assertTrue(is_newer("V1.10", "V1.9"))
        self.assertTrue(is_newer("V2.0", "V1.9"))
        self.assertTrue(is_newer("V1.0", "dev"))
        self.assertFalse(is_newer("V2.0", "V2.0"))
        self.assertFalse(is_newer("V1.9", "V2.0"))


class PickTests(unittest.TestCase):
    def test_picks_exe_asset(self):
        release = {"tag_name": "V2.0", "html_url": "https://example/rel",
                   "assets": [{"name": "notes.txt", "browser_download_url": "https://example/n"},
                              {"name": "Money Log Importer.exe", "browser_download_url": "https://example/x.exe"}]}
        self.assertEqual(pick(release), ("V2.0", "https://example/x.exe", "https://example/rel"))

    def test_no_exe_asset(self):
        self.assertEqual(pick({"tag_name": "V1.0", "html_url": "h", "assets": []}), ("V1.0", None, "h"))


class InstallTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.exe = self.dir / "app.exe"
        self.exe.write_bytes(b"old")
        p = mock.patch.object(sys, "executable", str(self.exe))
        p.start()
        self.addCleanup(p.stop)

    def test_swaps_in_new_exe(self):
        seen = []
        with mock.patch.object(updater, "urlopen", return_value=_Resp(b"new")):
            updater.install("https://example/x.exe", lambda done, total: seen.append((done, total)))
        self.assertEqual(seen[-1], (3, 3))
        self.assertEqual(self.exe.read_bytes(), b"new")
        self.assertEqual((self.dir / "app.exe.old").read_bytes(), b"old")
        self.assertFalse((self.dir / "app.exe.new").exists())

    def test_failed_download_keeps_old_exe(self):
        with mock.patch.object(updater, "urlopen", side_effect=OSError("offline")), self.assertRaises(OSError):
            updater.install("https://example/x.exe")
        self.assertEqual(self.exe.read_bytes(), b"old")
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ["app.exe"])


class _Resp:
    def __init__(self, data):
        self.data = data
        self.headers = {"Content-Length": str(len(data))}

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def read(self, n=-1):
        n = len(self.data) if n < 0 else n
        data, self.data = self.data[:n], self.data[n:]
        return data


if __name__ == "__main__":
    unittest.main()
