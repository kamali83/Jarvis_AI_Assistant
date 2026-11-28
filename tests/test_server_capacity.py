from __future__ import annotations

import socket
import threading
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler

from server import BoundedThreadingHTTPServer


class BlockingHandler(BaseHTTPRequestHandler):
    entered = threading.Event()
    release = threading.Event()

    def log_message(self, _format: str, *_args: object) -> None:
        return

    def do_GET(self) -> None:
        self.entered.set()
        self.release.wait(timeout=2)
        body = str(self.request.gettimeout()).encode("ascii")
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class BoundedServerTests(unittest.TestCase):
    def test_worker_limit_returns_503_and_sets_request_timeout(self) -> None:
        BlockingHandler.entered.clear()
        BlockingHandler.release.clear()
        httpd = BoundedThreadingHTTPServer(
            ("127.0.0.1", 0),
            BlockingHandler,
            max_workers=1,
            request_timeout=2,
        )
        host, port = httpd.server_address
        server_thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        server_thread.start()
        first_result: list[bytes] = []

        def first_request() -> None:
            with urllib.request.urlopen(f"http://{host}:{port}/", timeout=3) as response:
                first_result.append(response.read())

        client_thread = threading.Thread(target=first_request, daemon=True)
        client_thread.start()
        try:
            self.assertTrue(BlockingHandler.entered.wait(timeout=2))
            with socket.create_connection((host, port), timeout=2) as client:
                client.sendall(f"GET / HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n".encode("ascii"))
                overloaded_response = client.recv(1024)
            self.assertIn(b"503 Service Unavailable", overloaded_response)
        finally:
            BlockingHandler.release.set()
            httpd.shutdown()
            server_thread.join(timeout=3)
            client_thread.join(timeout=3)
            httpd.server_close()

        self.assertEqual(len(first_result), 1)
        self.assertAlmostEqual(float(first_result[0]), 2.0)

    def test_rejects_nonpositive_limits(self) -> None:
        with self.assertRaisesRegex(ValueError, "max_workers"):
            BoundedThreadingHTTPServer(("127.0.0.1", 0), BlockingHandler, max_workers=0)

        with self.assertRaisesRegex(ValueError, "request_timeout"):
            BoundedThreadingHTTPServer(("127.0.0.1", 0), BlockingHandler, request_timeout=0)


if __name__ == "__main__":
    unittest.main()
