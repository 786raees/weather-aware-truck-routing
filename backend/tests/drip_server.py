"""A real local HTTP server that answers a byte at a time, to test wall-clock limits."""

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from itertools import cycle
from typing import Final

DRIP_EVERY_S: Final = 0.05
# Header lines forever: never the blank line that ends the headers.
HEADERS_FOREVER: Final = (b"HTTP/1.1 200 OK\r\n", b"X-Slow: a\r\n")
# Complete headers, then a body far longer than will ever arrive.
BODY_FOREVER: Final = (b"HTTP/1.1 200 OK\r\nContent-Length: 1000000\r\n\r\n", b"x")


def _drip(conn: socket.socket, head: bytes, repeat: bytes, stop: threading.Event) -> None:
    with conn:
        try:
            conn.recv(65536)  # the request
            conn.sendall(head)
            for byte in cycle(repeat):
                if stop.is_set():
                    return
                conn.sendall(bytes([byte]))
                time.sleep(DRIP_EVERY_S)
        except OSError:  # the client gave up and closed the connection
            return


@contextmanager
def drip_server(head: bytes, repeat: bytes) -> Iterator[str]:
    """Yield the server's base URL; every connection gets `head`, then `repeat` byte by byte."""
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.05)
    stop = threading.Event()
    workers: list[threading.Thread] = []

    def serve() -> None:
        while not stop.is_set():
            try:
                conn, _ = listener.accept()
            except TimeoutError:
                continue
            worker = threading.Thread(target=_drip, args=(conn, head, repeat, stop))
            workers.append(worker)
            worker.start()

    acceptor = threading.Thread(target=serve)
    acceptor.start()
    try:
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"
    finally:
        stop.set()
        acceptor.join()
        for worker in workers:
            worker.join()
        listener.close()
