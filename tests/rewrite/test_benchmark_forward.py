"""Exercise the private HTTP exit fixture without requiring Xray or Linux."""
import base64
import socket
import unittest

from benchmark_forward import accept_fixture_connect, receive


class ExitFixture(unittest.TestCase):
    request = b"CONNECT 192.0.2.1:443 HTTP/1.1\r\n"
    field = b"Proxy-Authorization: Basic " + base64.b64encode(b"fixture:local") + b"\r\n"

    def test_preserves_coalesced_bytes(self):
        client, server = socket.socketpair()
        with client, server:
            client.settimeout(1)
            server.settimeout(1)
            client.sendall(self.request + self.field + b"\r\neX")
            accept_fixture_connect(server)
            self.assertEqual(receive(server, 2), b"eX")
            self.assertTrue(client.recv(100).startswith(b"HTTP/1.1 200 "))

    def test_requires_exact_target_and_fixture_user(self):
        for data in (
            self.request,
            self.request + self.field * 2,
            self.request.replace(b":443", b":80") + self.field,
            self.request + self.field.replace(b"Basic", b"Other"),
            b"x" * 8192,
        ):
            client, server = socket.socketpair()
            with client, server:
                client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 32768)
                client.settimeout(1)
                server.settimeout(1)
                client.sendall(data + b"\r\n")
                with self.assertRaises(ValueError):
                    accept_fixture_connect(server)
