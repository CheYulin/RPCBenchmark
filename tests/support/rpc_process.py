"""Shared bounded server/client fixture for native integration tests."""
import contextlib
import selectors
import socket
import subprocess

@contextlib.contextmanager
def server(binary, flags=()):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = str(probe.getsockname()[1])
    process = subprocess.Popen([binary, "server", "--port", port, "--workers", "4", *flags],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            assert selector.select(5) and process.stdout.readline().strip() == "READY"
        yield port
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    assert process.returncode == 0


def client(binary, port, *extra):
    return subprocess.run([binary, "client", "--port", port, "--workers", "4", "--concurrency", "32",
                           "--payload", "4096", "--pipeline", "8", "--warmup", "1", "--seconds", "1", *extra],
                          capture_output=True, text=True, timeout=6)
