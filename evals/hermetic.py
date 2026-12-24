"""Run `claude -p` with nothing from the user's setup except the login.

CLAUDE_CONFIG_DIR points at a temporary folder that holds only a copy of the
credentials.  That leaves out the user's skills, plugins, settings, memory and
MCP servers.  It does not sandbox the file system.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path


def claude(args, prompt, cwd, timeout):
    config = Path(tempfile.mkdtemp(prefix="cfg-"))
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
        shutil.rmtree(config)
