"""Run the Django web server and durable notification worker in one Docker container.

The web and worker share the same Django settings and database. If either process
exits unexpectedly, the supervisor stops the other process and exits non-zero so
the container runtime can restart the container.
"""
import os
import signal
import subprocess
import sys
import time


stopping = False
children = []


def request_shutdown(signum, _frame):
    global stopping
    stopping = True


def terminate_children():
    for child in children:
        if child.poll() is None:
            child.terminate()
    deadline = time.monotonic() + 20
    for child in children:
        if child.poll() is None:
            remaining = max(0, deadline - time.monotonic())
            try:
                child.wait(timeout=remaining)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def main():
    signal.signal(signal.SIGTERM, request_shutdown)
    signal.signal(signal.SIGINT, request_shutdown)

    poll_interval = max(5, min(int(os.environ.get("NOTIFICATION_POLL_INTERVAL", "15")), 300))
    batch_limit = max(1, min(int(os.environ.get("NOTIFICATION_BATCH_LIMIT", "50")), 500))
    port = os.environ.get("PORT", "8000")

    web_command = [
        "gunicorn", "--bind", f"0.0.0.0:{port}", "--workers",
        os.environ.get("WEB_CONCURRENCY", "3"), "--threads", "2",
        "--timeout", "120", "main.wsgi:application",
    ]
    worker_command = [
        sys.executable, "manage.py", "process_notifications", "--loop",
        "--interval", str(poll_interval), "--limit", str(batch_limit),
    ]

    try:
        print("==> Starting notification worker...", flush=True)
        children.append(subprocess.Popen(worker_command))
        print("==> Starting Gunicorn web server...", flush=True)
        children.append(subprocess.Popen(web_command))

        while not stopping:
            for child in children:
                exit_code = child.poll()
                if exit_code is not None:
                    print(
                        f"==> Managed process {child.args[0]!r} exited "
                        f"with code {exit_code}; stopping container.",
                        flush=True,
                    )
                    return exit_code or 1
            time.sleep(1)
        return 0
    finally:
        terminate_children()
        print("==> All application processes stopped.", flush=True)


if __name__ == "__main__":
    raise SystemExit(main())
