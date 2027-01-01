"""真实 SSH 入口的本机协议、串行、恢复和有界留存回归。"""
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import publish
from test_publish import A, B, C, bundle, packet


class Automatic(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.work, self.site = root / "work", root / "site"
        self.site.mkdir()
        self.work.mkdir()
        self.health = Mock()
        self.app = publish.Publisher(self.site, self.work, self.health)
        self.app.publish(packet(A))
        self.app.publish(packet(B))
        self.health.reset_mock()
        self.receipt = self.work / "studio-run"
        self.tree = publish.fingerprint(publish.read_release(self.app.current() / "dist"))
        self.active = f"100 apply {B} {A} {self.tree}"
        self.receipt.write_text(self.active)
        initial = patch.object(publish, "INITIAL_TREE", self.tree, create=True)
        initial.start()
        self.addCleanup(initial.stop)

    def send(self, rev=C, old=B, run=101, payload=None, mode="apply", parent=A):
        return self.app.automatic(f"studio-v1 music {mode} {run} {old} {parent} {rev}", packet(rev, payload))

    def snapshot(self):
        return sorted((str(p.relative_to(self.site)), os.readlink(p) if p.is_symlink() else
                       (p.read_bytes() if p.is_file() else None)) for p in self.site.rglob("*"))

    def test_legacy_closed(self):
        path = Path(__file__).with_name("publish.py")
        for cmd in ("publish", "", "studio-v1 flex status", "studio-v1 music status extra",
                    "studio-v1 music apply 0 " + B + " " + C, "studio-v1 music publish"):
            with self.subTest(cmd=cmd), subprocess.Popen(
                [sys.executable, "-IB", str(path), "publish"], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                env={"SSH_ORIGINAL_COMMAND": cmd}) as child:
                try:
                    self.assertEqual(child.wait(timeout=3), 1)
                except subprocess.TimeoutExpired:
                    child.kill()
                    self.fail("旧命令等待输入")
                self.assertEqual(child.communicate(), (b"", b"legacy publish frozen\n"))

    def test_probe_and_skip(self):
        before = self.snapshot()
        self.assertEqual(self.app.automatic("studio-v1 music status", io.BytesIO()), "CURRENT " + B)
        self.assertEqual(self.receipt.read_text(), self.active)
        self.assertEqual(self.send(payload=bundle(B)), "UNCHANGED " + B)
        self.assertEqual(self.receipt.read_text(), f"101 unchanged {C} {B} {self.tree}")
        with self.assertRaises(ValueError):
            self.send(payload=bundle(B))
        with self.assertRaises(ValueError):
            self.send("e" * 40, run=100, payload=bundle(B))
        self.assertEqual(self.receipt.read_text(), f"101 unchanged {C} {B} {self.tree}")
        self.assertEqual(self.snapshot(), before)

    def test_unchanged_requires_and_consumes_a_valid_receipt(self):
        self.receipt.unlink()
        with self.assertRaises(ValueError):
            self.send(payload=bundle(B))
        self.assertFalse(self.receipt.exists())
        self.receipt.write_text(self.active)
        self.assertEqual(self.send(payload=bundle(B)), "UNCHANGED " + B)
        self.assertEqual(self.send("e" * 40, run=102), "DEPLOYED " + "e" * 40)
        self.assertEqual(self.receipt.read_text().split()[:2], ["102", "apply"])

    def test_non_initial_refuses_missing_or_unrelated_receipt(self):
        before = self.snapshot()
        for record in (None, self.active.replace(B, A), self.active.replace(A, C), self.active.replace(self.tree, "0" * 64),
                       f"100 verify {C} {B} {self.tree}", f"100 failed {C} {A} {self.tree}",
                       f"100 unchanged {C} {A} {self.tree}", f"100 unchanged {B} {B} {self.tree}",
                       f"100 unchanged {A} {B} {self.tree}", f"100 failed {A} {B} {self.tree}"):
            self.receipt.unlink(missing_ok=True)
            if record:
                self.receipt.write_text(record)
            with self.assertRaises(ValueError):
                self.send()
            self.assertEqual(self.receipt.read_text() if self.receipt.exists() else None, record)
            self.assertEqual(before, self.snapshot())
        self.receipt.write_text(self.active)
        with self.assertRaises(ValueError):
            self.send(mode="verify", payload=bundle(B))
        self.assertEqual(self.receipt.read_text(), self.active)

    def test_rollback_stops_newer_requests_even_with_same_files(self):
        self.send()
        self.app.rollback(C)
        for same in (False, True):
            with self.assertRaises(ValueError):
                self.send("e"*40, run=102, payload=bundle(B) if same else None)
        self.assertEqual(self.app.current().name, B)

    @patch.object(publish, "INITIAL", B)
    def test_check_only(self):
        self.receipt.unlink()
        before = self.snapshot()
        self.assertEqual(self.send(payload=bundle(B), mode="verify"), "VERIFIED " + B)
        with self.assertRaises(ValueError):
            self.send(mode="verify")
        self.assertEqual(before, self.snapshot())

    @patch.object(publish, "INITIAL", B)
    def test_initial_rollback_blocks_verification(self):
        self.receipt.write_text(f"101 apply {A} {B} {self.tree}")
        with self.assertRaises(ValueError):
            self.send(run=102, mode="verify", payload=bundle(B))

    def test_stale_and_bad(self):
        before = self.snapshot()
        for old, rev in ((A, C), (B, A), (B, B)):
            with self.assertRaises(ValueError):
                self.send(old=old, rev=rev)
        with self.assertRaises(ValueError):
            self.app.automatic(f"studio-v1 music apply 103 {B} {A} {C}", packet(A))
        self.assertEqual(before, self.snapshot())

    def test_space(self):
        before = self.snapshot()
        for key in ("f_bavail","f_favail"):
            sample = Mock(f_bavail=100000, f_frsize=4096, f_favail=10000)
            setattr(sample, key, 0)
            with patch("publish.os.statvfs",return_value=sample), self.assertRaises(ValueError):
                self.send()
        self.assertEqual(before, self.snapshot())

    def test_foreign_dir(self):
        d = self.site / "releases" / ("d"*40)
        d.mkdir()
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(before, self.snapshot())

    def test_healthy_and_replay(self):
        self.assertEqual(self.send(), "DEPLOYED " + C)
        self.assertEqual({p.name for p in (self.site / "releases").iterdir()}, {B, C})
        self.app.rollback(C)
        self.assertEqual(self.app.current().name, B)
        with self.assertRaises(ValueError):
            self.send("e"*40)
        self.assertEqual(self.app.current().name, B)

    def test_fail_and_recover(self):
        before = self.snapshot()
        def reject(files):
            if b"/assets/main-cccccccc.js" in files["index.html"]:
                raise RuntimeError("unhealthy")
        self.health.side_effect = reject
        with self.assertRaises(RuntimeError):
            self.send()
        self.assertEqual(before, self.snapshot())
        self.assertIn(b"/assets/main-bbbbbbbb.js", self.health.call_args.args[0]["index.html"])
        with self.assertRaises(ValueError):
            self.send()

        self.assertEqual(self.receipt.read_text(), f"101 failed {C} {B} {self.tree}")
        self.health.side_effect = None
        self.assertEqual(self.send("e"*40, run=102), "DEPLOYED " + "e"*40)

    def test_failed_recovery_is_not_recorded_as_healthy(self):
        self.health.side_effect = [None, RuntimeError("new failed"), RuntimeError("base failed")]
        with self.assertRaises(RuntimeError):
            self.send()
        self.assertEqual(self.receipt.read_text().split()[:4], ["101", "apply", C, B])
        self.health.side_effect = None
        with self.assertRaises(ValueError):
            self.send("e"*40, run=102)
        self.assertEqual(self.app.current().name, B)

    def test_admin_failure_leaves_valid_pair(self):
        before = self.snapshot()
        self.health.side_effect = RuntimeError("fail")
        with self.assertRaises(RuntimeError):
            self.app.rollback(B)
        self.assertEqual(self.snapshot(), before)
        self.health.side_effect = None
        self.assertEqual(self.send(), "DEPLOYED " + C)

    def test_first_receipt(self):
        self.receipt.unlink()
        verified, target = "d"*40, "e"*40
        with patch.object(publish, "INITIAL", B), patch.object(publish, "verify_initial"):
            for mode in ("apply", "verify"):
                with self.assertRaises(ValueError):
                    self.send(target, mode=mode, parent=verified)
            self.assertFalse((self.work / "studio-run").exists())
            self.assertEqual(self.send(verified, mode="verify", payload=bundle(B)), "VERIFIED " + B)
            with self.assertRaises(ValueError):
                self.send(target, parent=verified, run=102, payload=bundle(B))
            with self.assertRaises(ValueError):
                self.send(target, parent=A, run=102)
            with self.assertRaises(ValueError):
                self.send(target, parent=verified, run=101)
            self.assertEqual(self.send(target, parent=verified, run=102), "DEPLOYED " + target)

    @patch.object(publish, "INITIAL", B)
    def test_initial_tree_must_match_even_without_record(self):
        self.receipt.unlink()
        with patch.object(publish, "INITIAL_TREE", "0"*64, create=True):
            with self.assertRaises(ValueError):
                self.send(mode="verify", payload=bundle(B))
        self.assertFalse(self.receipt.exists())

    def test_bounded(self):
        active = B
        for run in range(102, 114):
            rev = f"{run:08x}" + "f"*32
            self.assertEqual(self.send(rev, active, run), "DEPLOYED " + rev)
            self.assertEqual({p.name for p in (self.site / "releases").iterdir()}, {rev, active})
            self.assertEqual({p.name for p in self.work.iterdir()}, {"deploy.lock", "studio-run"})
            active = rev

    def test_first_release_marker_only(self):
        self.receipt.unlink()
        plain = {"index.html": b'<head>\n  <meta charset="utf-8">\n</head>', "style": b"asset"}
        good = {**plain, "index.html": plain["index.html"].replace(b"</head>", publish.MARKER + b"</head>")}
        publish.verify_initial(plain, good)
        for bad in (plain, {**good, "more": b"extra"}, {**good, "style": b"changed"},
                    {**good, "index.html": good["index.html"] + b" "}, {"index.html": good["index.html"]}):
            with self.assertRaises(ValueError):
                publish.verify_initial(plain, bad)
        with patch.object(publish, "INITIAL", B), self.assertRaises(ValueError):
            self.send()
        self.assertFalse((self.work / "studio-run").exists())

    def test_missing_lock(self):
        (self.work / "deploy.lock").unlink()
        with self.assertRaises((OSError, ValueError)):
            self.send()
        self.assertFalse((self.work / "deploy.lock").exists())

    def test_lock_link(self):
        original = self.work / "deploy.lock"
        original.unlink()
        original.symlink_to(self.site / "current" / "dist" / "index.html")
        with self.assertRaises((OSError, ValueError)):
            self.send()

    def test_rollback_not_healthy(self):
        before = self.snapshot()
        def unhealthy(files):
            if b"/assets/main-bbbbbbbb.js" in files["index.html"]:
                raise RuntimeError("base unhealthy")
        self.health.side_effect = unhealthy
        with self.assertRaises(RuntimeError):
            self.send()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.receipt.read_text(), self.active)

    def test_standby_link(self):
        (self.site / "releases" / A / "previous").symlink_to(f"../{B}/dist")
        before = self.snapshot()
        with self.assertRaises(ValueError):
            self.send()
        self.assertEqual(before, self.snapshot())

    def test_interrupted_or_malformed_record(self):
        for data in ("?", "01", "100000000000000000000", ""):
            (self.work / "studio-run").write_text(data)
            with self.assertRaises(ValueError):
                self.send()
            self.assertEqual(self.app.current().name, B)
        (self.work / "studio-run").unlink()
        (self.work / "pending").mkdir()
        with self.assertRaises(ValueError):
            self.send()


if __name__ == "__main__":
    unittest.main()
