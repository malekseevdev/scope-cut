"""Run `claude -p` with nothing from the user's setup except the login.

CLAUDE_CONFIG_DIR points at a temporary folder that holds only a copy of the
credentials.  That leaves out the user's skills, plugins, settings, memory and
MCP servers.  It does not sandbox the file system.

Linux only: it needs /proc and ~/.claude/.credentials.json.  On macOS the login
is in the Keychain, so a run would start without one.
"""
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

PREFIX = "scope-cut-login-"


def stop_leftovers(config):
    """Stop what the run left behind, such as a test script in an endless loop.

    A command that Claude starts has its own session, so stopping Claude does
    not stop it.  The run's own config folder in the environment identifies it.
    """
    mark = f"CLAUDE_CONFIG_DIR={config}".encode()
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if mark in (proc / "environ").read_bytes().split(b"\0"):
                os.kill(int(proc.name), signal.SIGKILL)
        except OSError:
            pass  # gone already, or not ours


def remove_old_logins():
    """Remove login copies that a stopped batch could not clean up."""
    for old in Path(tempfile.gettempdir()).glob(PREFIX + "*"):
        if time.time() - old.stat().st_mtime > 3600:
            shutil.rmtree(old, ignore_errors=True)


def claude(args, prompt, cwd, timeout):
    remove_old_logins()
    config = Path(tempfile.mkdtemp(prefix=PREFIX))
    try:
        login = Path.home() / ".claude" / ".credentials.json"
        if login.exists():
            shutil.copy(login, config)
        env = {k: v for k, v in os.environ.items() if not k.startswith("CLAUDE")}
        return subprocess.run(
            ["claude", "-p", "--setting-sources", "project", "--strict-mcp-config",
             "--no-session-persistence", *args],
            input=prompt, cwd=cwd, env={**env, "CLAUDE_CONFIG_DIR": str(config)},
            capture_output=True, text=True, timeout=timeout)
    finally:
        stop_leftovers(config)
        shutil.rmtree(config, ignore_errors=True)
