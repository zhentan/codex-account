"""Run installed native Linux CLIs offline with no host home, keyring or credentials mounted."""
import concurrent.futures
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
TOOLS = ("codex", "claude", "grok", "agy")


def sandbox():
    command = ["bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv",
               "--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin",
               "--ro-bind", "/lib", "/lib", "--proc", "/proc", "--dev", "/dev",
               "--tmpfs", "/tmp", "--dir", "/home/test", "--dir", "/vendor",
               "--ro-bind", str(ROOT), "/project", "--chdir", "/tmp",
               "--setenv", "HOME", "/home/test", "--setenv", "PATH", "/vendor:/usr/bin",
               "--setenv", "TERM", "dumb"]
    if Path("/lib64").exists():
        command.extend(["--ro-bind", "/lib64", "/lib64"])
    for name in TOOLS:
        binary = shutil.which(name)
        if not binary or Path(binary).resolve().name in ("codex-account", "agent-profile"):
            raise SystemExit(f"Put the real {name} binary on PATH to run this four-tool qualification.")
        command.extend(["--ro-bind", str(Path(binary).resolve()), "/vendor/" + name])
    return subprocess.call(command + ["/usr/bin/python3", "/project/tests/vendor_smoke.py", "--inside"])


def check():
    if ROOT != Path("/project") or Path.home() != Path("/home/test") or os.environ["PATH"] != "/vendor:/usr/bin":
        raise SystemExit("Run the smoke test without arguments so it creates its isolated environment.")
    cli = str(ROOT / "agent-profile")

    def invoke(*args, expected=0):
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=20)
        if p.returncode != expected:
            raise RuntimeError(f"{Path(args[0]).name} {args[1:3]} exited {p.returncode}")
        return p.stdout

    for name in TOOLS:
        version = invoke("/vendor/" + name, "--version")
        print(name, re.search(rb"\d+\.\d+\.\d+", version).group().decode(), flush=True)
    for tool in ("grok", "agy-adc"):
        invoke(cli, "plugin", "add", str(ROOT / "plugins" / tool))
    for tool in ("codex", "claude", "grok", "agy-adc"):
        homes = []
        for name in ("a", "b"):
            invoke(cli, tool, "create", name)
            invoke(cli, tool, "use", name)
            home = Path(invoke(cli, tool, "path").decode().strip())
            homes.append(home)
            if tool == "agy-adc":
                # Deliberately invalid configuration. No usable credential enters this test.
                (home / "adc.json").write_text('{"type":"invalid-fixture"}')
                (home / "adc.json").chmod(0o600)
            invoke(cli, tool, "run", "--version")
        assert homes[0] != homes[1]
        if tool in ("codex", "claude"):
            assert invoke(cli, tool, "ls").count(b"signed out") == 2, tool
        if tool == "codex":
            listing = invoke("/usr/bin/env", "CODEX_API_KEY=offline-fixture", str(ROOT / "codex-account"))
            assert listing.count(b"signed out") == 2
        if tool == "grok":
            for name in ("a", "b"):
                invoke(cli, tool, name, "login", "--help")
            assert invoke(cli, tool, "ls").count(b"status unavailable") == 2
            grok_leaders(cli, homes)

    def negative_adc(name):
        result = subprocess.run([cli, "agy-adc", name, "--print-timeout", "8s", "-p", "Reply OK."],
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
        # Distinguish a vendor failure from an early manager rejection.
        if result.returncode == 0 or b"codex-account:" in result.stderr or b"agent-profile:" in result.stderr:
            raise RuntimeError("Expected the real Antigravity CLI to reject the offline request.")
        return result.returncode

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        codes = list(pool.map(negative_adc, ("a", "b")))
    print("Two concurrent offline agy -p negative controls:", codes)
    print("Offline checks passed. No authenticated model request was made.")


def grok_leaders(cli, homes):
    processes = []
    try:
        for name in ("a", "b"):
            processes.append(subprocess.Popen(
                [cli, "grok", name, "agent", "leader", "--relay-on-demand", "--no-auto-update",
                 "--no-exit-on-disconnect"], stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        sockets = [home / "leader.sock" for home in homes]
        deadline = time.monotonic() + 10
        while not all(s.is_socket() for s in sockets):
            if any(p.poll() is not None for p in processes) or time.monotonic() >= deadline:
                raise RuntimeError("The two Grok leaders did not open their profile sockets.")
            time.sleep(0.05)
        assert not sockets[0].samefile(sockets[1])
        processes[1].terminate()
        processes[1].wait(timeout=5)
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(2)
            client.connect(str(sockets[0]))
        assert processes[0].poll() is None
        print("Two real Grok leader sockets; A accepts a connection after B exits.")
    finally:
        for proc in processes:
            if proc.poll() is None:
                proc.kill()
            proc.wait()


if __name__ == "__main__":
    if sys.argv[1:] == ["--inside"]:
        check()
    elif not sys.argv[1:]:
        sys.exit(sandbox())
    else:
        raise SystemExit("Usage: python3 tests/vendor_smoke.py")
