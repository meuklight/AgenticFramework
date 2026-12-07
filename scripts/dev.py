"""Start local API + Vite; keep Devin on the host with its existing authentication."""

import os
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    children = []
    commands = [
        [
            sys.executable,
            "-m",
            "uvicorn",
            "agentflow.api:create_app",
            "--factory",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        ["npm", "--prefix", "frontend", "run", "dev"],
    ]
    try:
        for command in commands:
            children.append(subprocess.Popen(command, cwd=ROOT, start_new_session=True))
        print("\nTicketFlow: http://127.0.0.1:5173\nAPI docs: http://127.0.0.1:8000/docs\n", flush=True)
        while all(child.poll() is None for child in children):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        for child in children:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
        for child in children:
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()


if __name__ == "__main__":
    main()
