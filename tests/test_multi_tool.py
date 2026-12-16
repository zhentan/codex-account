import json
import os
import pty
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VENDOR = """#!/usr/bin/env python3
import json, os, pathlib, sys
tool = pathlib.Path(sys.argv[0]).name
args = sys.argv[1:]
if tool == "codex":
    assert args[:4] == ["-c", 'cli_auth_credentials_store="file"', "-c", 'forced_login_method="chatgpt"']
    args = args[4:]
    profile = pathlib.Path(os.environ["CODEX_HOME"])
elif tool == "grok":
    profile = pathlib.Path(os.environ["GROK_HOME"])
    assert args[:2] == ["--leader-socket", str(profile / "leader.sock")]
    args = args[2:]
elif tool == "agy":
    assert os.environ["AGY_ADC_AUTH"] == "true"
    profile = pathlib.Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]).parent
else:
    profile = pathlib.Path(os.environ["CLAUDE_CONFIG_DIR"])
marker = profile / "fixture-session"
if args == ["auth", "login"] or args == ["login"]:
    marker.touch()
elif args == ["auth", "logout"]:
    marker.unlink()
elif args == ["auth", "status", "--json"]:
    print(json.dumps(dict(loggedIn=marker.exists(), authMethod="claude.ai" if marker.exists() else "none",
                          configDirectory=str(profile))))
    sys.exit(0 if marker.exists() else 1)
elif args == ["hold"]:
    print("ready", flush=True)
    sys.stdin.readline()
    print(json.dumps([str(profile), marker.exists()]))
elif args == ["tty"]:
    sys.exit(0 if os.isatty(0) and os.isatty(1) else 11)
else:
    print(json.dumps([str(profile), args, sys.stdin.read(), os.getcwd()]))
    sys.exit(int(os.environ.get("FIXTURE_EXIT", "0")))
"""


class MultiTool(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="v2 profiles ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.bin = self.home / ".local/bin"
        self.bin.mkdir(parents=True)
        # Upgrade exactly like a v1 single-file install, including an existing shim.
        self.legacy = self.bin / "codex-account"
        self.shims = self.home / ".local/share/codex-account/shims"
        self.shims.mkdir(parents=True)
        (self.shims / "codex").symlink_to(self.legacy)
        shutil.copy2(ROOT / "codex-account", self.legacy)
        self.cli = self.bin / "agent-profile"
        self.cli.symlink_to("codex-account")
        (self.bin / "python3").symlink_to(sys.executable)
        for name in ("claude", "codex", "grok", "agy"):
            binary = self.bin / name
            binary.write_text(VENDOR)
            binary.chmod(0o755)
        self.env = {"HOME": str(self.home), "PATH": os.pathsep.join(map(str, [self.shims, self.bin]))}

    def call(self, *args, cli=None, code=0, data=""):
        result = subprocess.run([cli or self.cli, *args], env=self.env, cwd=self.home,
                                input=data, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, code, result.stderr)
        return result

    def profile(self, tool, name):
        self.call(tool, "create", name)
        self.call(tool, "use", name)
        return Path(self.call(tool, "path").stdout.strip())

    def test_upgrade_uses_existing_home_selection_last_and_shim(self):
        root = self.home / ".codex-accounts"
        root.mkdir(mode=0o700)
        old = root / "claude"
        old.mkdir(mode=0o700)
        (root / ".selection.json").write_text('{"selected":"claude","last":"claude"}')
        self.assertEqual(self.call("codex", "path").stdout.strip(), str(old))
        self.assertEqual(self.call("current", cli=self.legacy).stdout, "claude\n")
        self.assertIn("-> claude *", self.call("codex", "ls").stdout)
        self.assertEqual(json.loads(self.call("exec", cli="codex").stdout)[0], str(old))
        missing_login = self.call("login", cli=self.legacy, code=2)
        self.assertIn("Usage: codex-account", missing_login.stderr)
        self.assertFalse((root / "login").exists())
        self.call("create", "login", cli=self.legacy)
        self.assertEqual(json.loads(self.call("login", "exec", cli=self.legacy).stdout)[0], str(root / "login"))

    def test_concurrent_profiles_logout_delete_recreate_and_stdin(self):
        a = self.profile("claude", "a")
        self.call("claude", "login")
        self.call("claude", "install-shim")
        with subprocess.Popen(["claude", "hold"], env=self.env, cwd=self.home, text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as live:
            try:
                self.assertTrue(select.select([live.stdout], [], [], 5)[0])
                self.assertEqual(live.stdout.readline(), "ready\n")
                b = self.profile("claude", "b")
                self.call("claude", "login")
                self.assertIn("signed in", self.call("claude", "ls").stdout)
                self.assertEqual(self.call("codex", "create", "a").returncode, 0)
                self.call("codex", "use", "a")
                self.assertEqual(self.call("claude", "current").stdout, "b\n")
                self.assertIn("in use", self.call("claude", "delete", "a", "--yes", code=1).stderr)
                self.env["FIXTURE_EXIT"] = "23"
                self.assertEqual(json.loads(self.call("-p", "", "two words", cli="claude", data="pipe", code=23).stdout),
                                 [str(b), ["-p", "", "two words"], "pipe", str(self.home)])
                self.call("auth", "logout", cli="claude")
                self.call("claude", "delete", "b", "--yes")
                new = self.profile("claude", "b")
                self.assertNotEqual(b, new)
                self.assertFalse(b.exists())
                self.assertFalse((new / "fixture-session").exists())
            finally:
                output, _ = live.communicate("\n", timeout=5)
        self.assertEqual(json.loads(output), [str(a), True])

    def test_terminal_and_signal_passthrough(self):
        self.profile("claude", "a")
        master, slave = pty.openpty()
        try:
            completed = subprocess.run([self.cli, "claude", "run", "tty"], env=self.env,
                                       stdin=slave, stdout=slave, stderr=slave, timeout=5)
            self.assertEqual(completed.returncode, 0)
        finally:
            os.close(master)
            os.close(slave)
        with subprocess.Popen([self.cli, "claude", "run", "hold"], env=self.env, stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE) as proc:
            try:
                self.assertTrue(select.select([proc.stdout], [], [], 5)[0])
                self.assertEqual(proc.stdout.readline(), b"ready\n")
            finally:
                proc.terminate()
                proc.wait(timeout=5)
            self.assertEqual(proc.returncode, -signal.SIGTERM)
        self.call("claude", "delete", "a", "--yes")

    def test_external_grok_install_run_remove_and_reinstall(self):
        plugin = ROOT / "plugins/grok"
        self.call("plugin", "add", plugin)
        self.assertIn("grok", self.call("plugin", "list").stdout)
        a = self.profile("grok", "a")
        b = self.profile("grok", "b")
        self.call("grok", "install-shim")
        self.env["FIXTURE_EXIT"] = "23"
        result = self.call("-p", "", "two words", cli="grok", data="pipe", code=23)
        self.assertEqual(json.loads(result.stdout), [str(b), ["-p", "", "two words"], "pipe", str(self.home)])
        del self.env["FIXTURE_EXIT"]
        self.assertEqual(json.loads(self.call("grok", "a", "-p").stdout)[0], str(a))
        self.assertIn("status unavailable", self.call("grok", "ls").stdout)
        self.env["XAI_API_KEY"] = "fixture-override"
        error = self.call("-p", cli="grok", code=1)
        self.assertIn("XAI_API_KEY", error.stderr)
        self.assertNotIn("fixture-override", error.stderr)
        self.call("plugin", "remove", "grok")
        self.assertFalse((self.shims / "grok").is_symlink())
        self.call("grok", "ls", code=2)
        self.call("plugin", "add", plugin)
        self.assertEqual(self.call("grok", "path").stdout.strip(), str(b))
        # A user replacement in the shim directory belongs to the user.
        link = self.shims / "grok"
        link.symlink_to(self.bin / "grok")
        self.call("plugin", "remove", "grok")
        self.assertEqual(link.resolve(), self.bin / "grok")

    def test_python_plugin_cannot_shadow_manager_interpreter(self):
        source = self.home / "interpreter-plugin"
        source.mkdir()
        (source / "plugin.json").write_text(json.dumps({"schema": 1, "id": "py", "executable": "python3"}))
        self.call("plugin", "add", source)
        self.profile("py", "work")
        self.assertEqual(self.call("py", "run", "-c", "print(42)").stdout, "42\n")
        self.assertIn("python3", self.call("py", "install-shim", code=1).stderr)
        self.assertFalse((self.shims / "python3").is_symlink())

    def test_external_adc_requires_explicit_private_configuration(self):
        self.call("plugin", "add", ROOT / "plugins/agy-adc")
        home = self.profile("agy-adc", "a")
        self.call("agy-adc", "run", "-p", code=1)
        self.call("agy-adc", "login", code=2)
        config = home / "adc.json"
        config.symlink_to(self.cli)
        self.call("agy-adc", "run", "-p", code=1)
        config.unlink()
        config.write_text("{}")
        config.chmod(0o644)
        self.call("agy-adc", "run", "-p", code=1)
        config.chmod(0o600)
        self.assertEqual(json.loads(self.call("agy-adc", "run", "-p").stdout)[0], str(home))
        self.call("agy-adc", "install-shim")
        self.assertEqual(json.loads(self.call("-p", cli="agy").stdout)[0], str(home))
        self.env["GEMINI_API_KEY"] = "fixture-override"
        self.call("agy-adc", "run", "-p", code=1)

    def test_builtin_auth_environment_conflicts(self):
        for tool, key in (("codex", "CODEX_API_KEY"), ("claude", "ANTHROPIC_AUTH_TOKEN")):
            self.profile(tool, "a")
            self.env[key] = "fixture-override"
            output = self.call(tool, "run", code=1)
            self.assertIn(key, output.stderr)
            self.assertNotIn(self.env[key], output.stderr)
            self.assertIn("unknown", self.call(tool, "ls", code=1).stdout)
            if tool == "codex":
                self.assertIn(key, self.call("run", cli=self.legacy).stderr)
                listing = self.call(cli=self.legacy)
                self.assertIn("signed in", listing.stdout)
                self.assertIn(key, listing.stderr)
                self.assertNotIn(self.env[key], listing.stdout + listing.stderr)
            del self.env[key]

    def test_hook_snapshot_protocol_and_registry_validation(self):
        source = self.home / "extension"
        hook = source / "bin/check"
        hook.parent.mkdir(parents=True)
        spec = {"schema": 1, "id": "test-tool", "executable": "sample", "env": {"SAMPLE_HOME":"{profile_dir}"},
                "prepend_args":["--config","{profile_dir}/config"], "status_hook": "bin/check"}
        (self.bin / "sample").symlink_to(self.bin / "claude")
        hook.write_text("""#!/usr/bin/env python3
import os,sys,time
assert sys.stdin.read() == ""
assert sys.argv[1:] == [os.environ["HOME"]+"/.local/bin/sample","--config",os.environ["SAMPLE_HOME"]+"/config"]
mode=os.getenv("FIXTURE_MODE")
if mode=="slow": time.sleep(12)
print("sensitive test diagnostic" if mode=="bad" else "signed_in")
print("private stderr", file=sys.stderr)
""")
        hook.chmod(0o755)
        manifest = source / "plugin.json"
        for patch in ({"id":"../escape"}, {"schema":2}, {"status_hook":"../other"}, {"executable":"codex"},
                      {"executable":"agent-profile"}, {"env":{"X":1}}, {"extra":True},
                      {"env":{"SAMPLE_HOME":"{profile_dri}"}}):
            manifest.write_text(json.dumps(dict(spec, **patch)))
            self.call("plugin", "add", source, code=1)
        manifest.write_text(json.dumps(spec))
        self.call("plugin", "add", source)
        self.call("plugin", "add", source, code=1)
        hook.unlink()
        self.profile("test-tool", "a")
        self.assertIn("signed in", self.call("test-tool", "ls").stdout)
        for mode in ("bad", "slow"):
            self.env["FIXTURE_MODE"] = mode
            result = self.call("test-tool", "ls", code=1)
            self.assertIn("unknown", result.stdout)
            self.assertNotIn("diagnostic", result.stdout + result.stderr)
            self.assertNotIn("private stderr", result.stdout + result.stderr)
        installed = self.home / ".local/share/agent-profile/plugins/test-tool/bin/check"
        installed.unlink()
        installed.symlink_to(self.cli)
        result = self.call("test-tool", "ls", code=1)
        self.assertIn("unknown", result.stdout)
        self.assertIn("symlinked", result.stderr)
        self.call("plugin", "remove", "test-tool")
        self.call("plugin", "remove", "codex", code=1)

    def test_generic_unrecognized_argument_errors_with_help_without_creating_profile(self):
        claude_root = self.home / ".local/share/agent-profile/profiles-claude"
        for bad_args in (("typo",), ("--badflag",)):
            with self.subTest(phase="empty", bad_args=bad_args):
                result = self.call("claude", *bad_args, code=2)
                self.assertEqual(result.stdout, "")
                self.assertIn("Unknown command or profile", result.stderr)
                self.assertIn("Usage: agent-profile", result.stderr)
                self.assertFalse(claude_root.exists())
        self.profile("claude", "a")
        result = self.call("claude", "typo", code=2)
        self.assertIn("Unknown command or profile", result.stderr)
        self.assertIn("Usage: agent-profile", result.stderr)
        self.assertFalse((claude_root / "typo").exists())
        explicit = self.call("claude", "--", "missing", code=1)
        self.assertIn("agent-profile claude create missing", explicit.stderr)
        self.assertFalse((claude_root / "missing").exists())
