# SPDX-License-Identifier: GPL-3.0-only
"""A disposable PoB2 process for each analysis or experiment."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from .runtime import ASSETS, engine_dir


@contextmanager
def open_engine():
    root = engine_dir()
    if not (root / "PoE2/Launch.lua").is_file():
        raise ValueError("Run python -m poe2 setup to install the calculation engine.")
    game = root / "PoE2"
    prefix = (
        [str(root / "bin/luajit")]
        if os.name != "nt"
        else [sys.executable, str(Path(__file__).with_name("win_lua_host.py"))]
    )
    args = prefix + [
        str(ASSETS / "lua/headless_runner.lua"),
        str(game),
        str(root / "Data/bridge/bridge.lua"),
    ]
    with tempfile.TemporaryDirectory() as user_dir, tempfile.TemporaryFile() as errors:
        env = {
            key: os.environ[key]
            for key in ("PATH", "SystemRoot", "HOME", "TMP", "TEMP", "LANG")
            if key in os.environ
        }
        env.update(
            POB2_ENGINE_ROOT=str(root),
            POB2_DATA_ROOT=str(root / "Data"),
            POB2_USER_PATH=user_dir,
            POB2_READONLY_GAME_DIR="1",
        )
        proc = subprocess.Popen(
            args,
            cwd=game,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=errors,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        replies = queue.Queue()

        def read():
            try:
                for line in proc.stdout:
                    replies.put(json.loads(line))
            except (ValueError, OSError) as exc:
                replies.put(exc)
            finally:
                replies.put(None)

        reader = threading.Thread(target=read, daemon=True)
        reader.start()
        seq = 0

        def call(method, **params):
            nonlocal seq
            seq += 1
            proc.stdin.write(
                json.dumps({"id": seq, "method": method, "params": params}) + "\n"
            )
            proc.stdin.flush()
            deadline = time.monotonic() + 120
            while True:
                try:
                    msg = replies.get(timeout=max(0, deadline - time.monotonic()))
                except queue.Empty:
                    raise RuntimeError(f"PoB2 timed out during {method}") from None
                if msg is None or isinstance(msg, Exception):
                    errors.seek(0)
                    raise RuntimeError(
                        f"PoB2 stopped during {method}: "
                        + errors.read()[-1800:].decode(errors="replace")
                    )
                if (
                    msg.get("event") == "gate_result"
                    and msg.get("data", {}).get("ok") is False
                ):
                    raise RuntimeError(
                        f"PoB2 startup failed: {msg['data'].get('failed')}"
                    )
                if msg.get("id") == seq:
                    if msg.get("error"):
                        raise ValueError(
                            f"{method}: " + msg["error"]["message"].split("\n")[0]
                        )
                    return msg["result"]

        try:
            yield call
        finally:
            proc.kill()
            proc.wait()
            reader.join()
            proc.stdin.close()
            proc.stdout.close()
