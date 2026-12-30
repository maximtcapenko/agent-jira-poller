import json
import os
import signal
import subprocess
import sys
import time

import pytest

INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}},
}
SERVER = [sys.executable, "-m", "agent_jira_poller.server"]


def _initialize(process):
    process.stdin.write(json.dumps(INITIALIZE) + "\n")
    process.stdin.flush()
    assert process.stdout.readline()


@pytest.mark.parametrize("signum", [signal.SIGTERM, signal.SIGINT])
def test_server_exits_on_signal_while_stdin_is_open(tmp_path, signum):
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path}/test.db")
    process = subprocess.Popen(
        SERVER, env=env, text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
    )
    try:
        _initialize(process)
        process.send_signal(signum)
        assert process.wait(timeout=5) == 0
    finally:
        process.kill()


def test_server_exits_when_parent_dies_and_stdin_stays_open(tmp_path):
    env = dict(os.environ, DATABASE_URL=f"sqlite:///{tmp_path}/test.db")
    # The test keeps the server's stdin open, so EOF cannot be what stops it.
    read_end, write_end = os.pipe()
    launcher = (
        "import subprocess, sys, time\n"
        f"p = subprocess.Popen({SERVER!r}, stdin={read_end}, pass_fds=[{read_end}], "
        "stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)\n"
        "p.stdout.readline()\n"
        "print(p.pid, flush=True)\n"
        "time.sleep(60)\n"
    )
    parent = subprocess.Popen(
        [sys.executable, "-c", launcher], env=env, pass_fds=[read_end], stdout=subprocess.PIPE, text=True
    )
    pid = None
    try:
        os.write(write_end, (json.dumps(INITIALIZE) + "\n").encode())
        pid = int(parent.stdout.readline())
        parent.kill()
        parent.wait()

        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pid = None
                break
            time.sleep(0.2)
        assert pid is None, "orphaned server is still running"
    finally:
        parent.kill()
        if pid is not None:
            os.kill(pid, signal.SIGKILL)
        os.close(read_end)
        os.close(write_end)
