import fcntl
import json
import os
import pty
import subprocess
import sys
import tempfile
import termios
import unittest
from pathlib import Path


CLI = Path(__file__).resolve().parents[1] / "codex-account"


class ProfileCLI(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="profile test ")
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.root = self.base / ".codex-accounts"
        self.bin = self.base / "bin"
        self.bin.mkdir()
        (self.bin / "python3").symlink_to(sys.executable)
        self.real = self.bin / "codex"
        self.real.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
assert args[:4] == ['-c', 'cli_auth_credentials_store="file"', '-c', 'forced_login_method="chatgpt"']
args = args[4:]
profile = Path(os.environ["CODEX_HOME"])
if args == ["login", "status"]:
    if profile.name == "broken":
        print("private diagnostic")
        sys.exit(9)
    if profile.name != "work":
        print("Not logged in", file=sys.stderr)
        sys.exit(1)
elif args == ["hold"]:
    print("ready", flush=True)
    sys.stdin.readline()
else:
    print(json.dumps([str(profile), args, sys.stdin.read()]))
    sys.exit(int(os.getenv("TEST_EXIT", "0")))
""")
        self.real.chmod(0o755)
        self.shim = self.base / ".local/share/codex-account/shims/codex"
        self.env = {"HOME": str(self.base), "PATH": os.pathsep.join(map(str, (self.shim.parent, self.bin)))}

    def call(self, *args, code=0, cli=CLI, **kwargs):
        kwargs.setdefault("input", "")
        proc = subprocess.run([cli, *args], env=self.env, capture_output=True,
                              text=True, timeout=5, **kwargs)
        self.assertEqual(proc.returncode, code, proc.stderr)
        return proc

    def test_selection_and_one_off_launch(self):
        self.assertEqual(self.call().stdout, self.call("ls").stdout)
        self.assertFalse(self.root.exists())
        self.call("create", "work")
        self.call("create", "work", code=1)
        self.call("use", "work")
        self.call("create", "personal")
        self.call("personal", "login")
        self.assertEqual(self.call("current").stdout, "work\n")
        self.assertEqual(self.call("path").stdout.strip(), str(self.root / "work"))
        listing = self.call().stdout
        for alias in ("ls", "list", "-l", "--list", "--status"):
            with self.subTest(alias=alias):
                self.assertEqual(listing, self.call(alias).stdout)
        self.assertIn("   personal *  signed out\n-> work        signed in\n", listing)
        self.env["TEST_EXIT"] = "33"
        result = self.call("run", "exec", "", "two words", "--", input="my prompt", code=33)
        self.assertEqual(json.loads(result.stdout),
                         [str(self.root / "work"), ["exec", "", "two words", "--"], "my prompt"])
        self.assertIn("-> work *", self.call().stdout)
        self.assertEqual((self.root / "work").stat().st_mode & 0o777, 0o700)

    def test_old_profiles_and_reserved_names(self):
        self.root.mkdir(mode=0o700)
        (self.root / "ls").mkdir(mode=0o700)
        self.call("use", "ls")
        self.assertEqual(json.loads(self.call("--", "ls", "exec").stdout)[1], ["exec"])
        self.assertEqual(self.call("current").stdout, "ls\n")

    def test_deletion_and_confirmation(self):
        self.call("create", "work")
        self.call("work", "login")
        self.call("use", "work")
        self.call("delete", "work", code=1)
        self.assertTrue((self.root / "work").exists())
        self.call("delete", "work", "--yes")
        self.assertFalse((self.root / "work").exists())
        self.call("create", "work")
        self.call("run", code=1)
        self.call("current", code=1)
        self.assertEqual(self.call("ls").stdout.splitlines()[0].split(), ["work", "signed", "in"])

    def test_profile_in_use_survives_switch_and_delete(self):
        self.call("create", "work")
        self.call("use", "work")
        with subprocess.Popen([CLI, "run", "hold"], env=self.env, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                self.assertEqual(proc.stdout.readline().strip(), "ready")
                self.call("create", "personal")
                self.call("use", "personal")
                self.assertIn("in use", self.call("delete", "work", "--yes", code=1).stderr)
            finally:
                proc.communicate("\n", timeout=5)
        self.call("delete", "work", "--yes")
        self.assertEqual(self.call("current").stdout, "personal\n")

    def test_interrupted_deletion_is_hidden_and_retryable(self):
        self.call("create", "work")
        (self.root / "work").rename(self.root / ".deleting-work")
        self.assertNotIn("work", self.call("ls").stdout)
        self.call("work", code=1)
        self.call("create", "work", code=1)
        self.call("delete", "work", "--yes")
        self.call("create", "work")

    def test_state_file_symlink_and_corruption(self):
        self.call("create", "work")
        state = self.root / ".selection.json"
        state.symlink_to(self.real)
        self.call("use", "work", code=1)
        state.unlink()
        state.write_text('{"selected": "../outside"}')
        self.call("run", code=1)
        self.assertFalse((self.base / "outside").exists())

    def test_validation_and_private_directories(self):
        for name in ("../work", "Work", "", "-x", "a" * 33):
            self.call("create", name, code=2)
        self.call("ls", "junk", code=2)
        self.call("create", "work")
        target = self.root / "work"
        target.chmod(0o755)
        self.call("work", code=1)
        link = self.root / "alias"
        link.symlink_to(target)
        listing = self.call("--list", code=1)
        self.assertNotIn("alias", listing.stdout)
        self.assertRegex(listing.stdout, r"work +unknown")
        self.assertIn("0700", listing.stderr)
        self.call("delete", "alias", "--yes", code=1)
        self.assertTrue(target.exists())
        self.root.chmod(0o755)
        self.call("ls", code=1)

    def test_symlinked_profile_root(self):
        self.root.symlink_to(self.bin)
        self.call("ls", code=1)
        self.call("create", "work", code=1)
        self.assertFalse((self.bin / "work").exists())

    def test_login_status(self):
        for name in ("work", "personal", "broken"):
            self.call("create", name)
        result = self.call(code=1)
        self.assertRegex(result.stdout, r"work +signed in")
        self.assertRegex(result.stdout, r"personal +signed out")
        self.assertRegex(result.stdout, r"broken +unknown")
        self.assertNotIn("private diagnostic", result.stdout + result.stderr)
        self.assertFalse((self.root / ".selection.json").exists())

    def test_list_without_codex(self):
        self.real.unlink()
        self.assertIn("No accounts", self.call().stdout)
        self.call("create", "work")
        self.call("use", "work")
        result = self.call(code=1)
        self.assertRegex(result.stdout, r"-> work +unknown")
        self.assertIn("real Codex CLI", result.stderr)

    def test_shim_routes_harness_and_uninstalls(self):
        self.call("install-shim")
        self.call("install-shim")
        self.call("exec", cli="codex", code=1)
        self.call("create", "work")
        self.call("use", "work")
        result = self.call("exec", "-", cli="codex", input="from harness")
        self.assertEqual(json.loads(result.stdout), [str(self.root / "work"), ["exec", "-"], "from harness"])
        self.assertEqual(json.loads(self.call("--help", cli="codex").stdout)[1], ["--help"])
        self.real.unlink()
        self.assertIn("real Codex CLI", self.call("exec", cli="codex", code=1).stderr)
        self.call("uninstall-shim")
        self.call("uninstall-shim")
        self.assertFalse(self.shim.is_symlink())
        self.assertTrue((self.root / "work").exists())

    def test_shim_never_overwrites_another_tool(self):
        self.shim.parent.mkdir(parents=True)
        self.shim.symlink_to(self.real)
        self.call("install-shim", code=1)
        self.call("uninstall-shim", code=1)
        self.assertEqual(self.shim.resolve(), self.real)

    def test_pick_preserves_stdin(self):
        for name in ("a", "b"):
            self.call("create", name)
        master, slave = pty.openpty()
        try:
            os.write(master, b"2\n")

            def attach_terminal():
                os.setsid()
                fcntl.ioctl(2, termios.TIOCSCTTY, 0)

            proc = subprocess.run([CLI, "--pick", "exec", "-"], env=self.env, input="from pipe",
                                  stdout=subprocess.PIPE, stderr=slave, preexec_fn=attach_terminal,
                                  text=True, timeout=5)
            self.assertEqual(proc.returncode, 0)
            self.assertEqual(json.loads(proc.stdout), [str(self.root / "b"), ["exec", "-"], "from pipe"])
        finally:
            os.close(slave)
            os.close(master)

    def test_unrecognized_argument_errors_with_help_without_creating_profile(self):
        for bad_args in (("status",), ("remove", "work"), ("--unknown",), ("-z",), ("",), ("Work",)):
            with self.subTest(phase="empty", bad_args=bad_args):
                result = self.call(*bad_args, code=2)
                self.assertEqual(result.stdout, "")
                self.assertIn("Unknown command or profile", result.stderr)
                self.assertIn("Usage: codex-account", result.stderr)
                self.assertFalse(self.root.exists())
        self.call("create", "work")
        self.real.unlink()
        for bad_args in (("status",), ("remove", "work"), ("--unknown",)):
            with self.subTest(phase="existing-root-no-binary", bad_args=bad_args):
                result = self.call(*bad_args, code=2)
                self.assertEqual(result.stdout, "")
                self.assertIn("Unknown command or profile", result.stderr)
                self.assertIn("Usage: codex-account", result.stderr)
                self.assertFalse((self.root / bad_args[0]).exists())

    def test_explicit_double_dash_does_not_auto_create_profile(self):
        empty = self.call("--", "missing", code=1)
        self.assertEqual(empty.stdout, "")
        self.assertIn("create", empty.stderr)
        self.assertFalse(self.root.exists())
        self.call("create", "work")
        missing = self.call("--", "missing", code=1)
        self.assertEqual(missing.stdout, "")
        self.assertIn("codex-account create missing", missing.stderr)
        self.assertFalse((self.root / "missing").exists())
        self.call("create", "missing")
        launched = self.call("--", "missing", "exec")
        self.assertEqual(json.loads(launched.stdout)[0], str(self.root / "missing"))
