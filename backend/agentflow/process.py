"""Subprocess execution with argv (never shell interpolation) and group cancellation."""

from __future__ import annotations

import asyncio
import os
import signal
from pathlib import Path


async def execute(argv: list[str], cwd: Path, timeout: int) -> dict:
    process = await asyncio.create_subprocess_exec(
        *argv,
        cwd=str(cwd),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        try:
            os.killpg(process.pid, signal.SIGTERM)
            await asyncio.wait_for(process.wait(), timeout=3)
        except (ProcessLookupError, asyncio.TimeoutError):
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await process.wait()
        raise
    return {
        "command": argv,
        "exit_code": process.returncode,
        "stdout": stdout.decode("utf-8", errors="replace")[-200000:],
        "stderr": stderr.decode("utf-8", errors="replace")[-100000:],
    }
