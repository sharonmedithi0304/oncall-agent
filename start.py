import os
import signal
import sys
import subprocess
import time

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))


def main() -> int:
    port = str(int(os.environ.get("PORT", "8001")))
    demo_port = str(int(os.environ.get("DEMO_APP_PORT", "8000")))

    demo_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "demo_app.main:app",
        "--host",
        "127.0.0.1",
        "--port",
        demo_port,
    ]
    agent_cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "agent.api:app",
        "--host",
        "0.0.0.0",
        "--port",
        port,
    ]

    print(f"[start] Launching demo_app on 127.0.0.1:{demo_port} and agent API on 0.0.0.0:{port}")
    demo_proc = subprocess.Popen(demo_cmd, cwd=ROOT_DIR)
    agent_proc = subprocess.Popen(agent_cmd, cwd=ROOT_DIR)
    procs = [("demo_app", demo_proc), ("agent_api", agent_proc)]

    stopping = False

    def _shutdown(signum=None, frame=None):
        nonlocal stopping
        if stopping:
            return
        stopping = True
        for name, proc in procs:
            if proc.poll() is None:
                print(f"[start] Stopping {name} (pid={proc.pid})...")
                proc.terminate()
        deadline = time.time() + 5.0
        for name, proc in procs:
            if proc.poll() is None:
                remaining = max(0.1, deadline - time.time())
                try:
                    proc.wait(timeout=remaining)
                except subprocess.TimeoutExpired:
                    print(f"[start] Killing {name} (pid={proc.pid})...")
                    proc.kill()

    signal.signal(signal.SIGINT, _shutdown)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _shutdown)

    exit_code = 0
    try:
        while True:
            for name, proc in procs:
                rc = proc.poll()
                if rc is not None:
                    print(f"[start] Process {name} exited with code {rc}; shutting down.")
                    exit_code = rc if rc != 0 else 1
                    _shutdown()
                    return exit_code
            time.sleep(0.5)
    finally:
        _shutdown()


if __name__ == "__main__":
    sys.exit(main())
