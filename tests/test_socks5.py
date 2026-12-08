import io
import socket
import ssl
import unittest
from unittest.mock import MagicMock, patch

from moviebot.verify.socks5 import (
    DEFAULT_NORDVPN_SOCKS5_HOSTS,
    Socks5Error,
    Socks5HTTPSConnection,
    resolve_socks5_host,
    socks5_connect,
)


class FakeSocket:
    def __init__(self, responses: list[bytes]) -> None:
        self._buffer = b"".join(responses)
        self._offset = 0
        self.sent = bytearray()
        self.closed = False
        self.timeout = None

    def recv(self, n: int) -> bytes:
        if self._offset >= len(self._buffer):
            return b""
        chunk = self._buffer[self._offset : self._offset + n]
        self._offset += len(chunk)
        return chunk

    def sendall(self, data: bytes) -> None:
        self.sent.extend(data)

    def close(self) -> None:
        self.closed = True

    def settimeout(self, timeout: float | None) -> None:
        self.timeout = timeout


class TestSocks5HostResolution(unittest.TestCase):
    def test_default_hosts(self) -> None:
        self.assertEqual(DEFAULT_NORDVPN_SOCKS5_HOSTS["US"], "us.socks.nordhold.net")
        self.assertEqual(resolve_socks5_host("us"), "us.socks.nordhold.net")
        self.assertEqual(resolve_socks5_host("NL"), "nl.socks.nordhold.net")
        self.assertIsNone(resolve_socks5_host("GB"))

    def test_overrides_mapping_and_sequence(self) -> None:
        self.assertEqual(
            resolve_socks5_host("gb", {"GB": "gb.socks.example"}),
            "gb.socks.example",
        )
        self.assertEqual(
            resolve_socks5_host("us", [("US", "custom.us.socks")]),
            "custom.us.socks",
        )


class TestSocks5Connect(unittest.TestCase):
    def test_successful_handshake_and_connect(self) -> None:
        # Greeting reply: \x05\x02 (username/password auth)
        # Auth reply: \x01\x00 (success)
        # Connect reply: \x05\x00\x00\x01\x00\x00\x00\x00\x00\x00 (IPv4 0.0.0.0:0)
        sock = FakeSocket([
            b"\x05\x02",
            b"\x01\x00",
            b"\x05\x00\x00\x01\x00\x00\x00\x00\x00\x00",
        ])

        def factory(addr, timeout=None):
            self.assertEqual(addr, ("proxy.example", 1080))
            self.assertEqual(timeout, 5.0)
            return sock

        result = socks5_connect(
            "proxy.example",
            1080,
            "www.netflix.com",
            443,
            "myuser",
            "mypass",
            timeout=5.0,
            socket_factory=factory,
        )
        self.assertIs(result, sock)
        self.assertFalse(sock.closed)

        expected = (
            b"\x05\x01\x02"  # greeting
            b"\x01\x06myuser\x06mypass"  # RFC 1929 auth
            b"\x05\x01\x00\x03\x0fwww.netflix.com\x01\xbb"  # CONNECT ATYP=0x03 port 443
        )
        self.assertEqual(bytes(sock.sent), expected)

    def test_connect_atyp_domain_and_ipv6_replies(self) -> None:
        # ATYP=0x03 domain reply
        sock_domain = FakeSocket([
            b"\x05\x02",
            b"\x01\x00",
            b"\x05\x00\x00\x03\x07example\x01\xbb",
        ])
        socks5_connect(
            "p", 1080, "t", 443, "u", "pw", socket_factory=lambda a, timeout=None: sock_domain
        )
        self.assertFalse(sock_domain.closed)

        # ATYP=0x04 IPv6 reply
        sock_v6 = FakeSocket([
            b"\x05\x02",
            b"\x01\x00",
            b"\x05\x00\x00\x04" + b"\x00" * 16 + b"\x01\xbb",
        ])
        socks5_connect(
            "p", 1080, "t", 443, "u", "pw", socket_factory=lambda a, timeout=None: sock_v6
        )
        self.assertFalse(sock_v6.closed)

    def test_auth_failure_redacts_credentials(self) -> None:
        sock = FakeSocket([b"\x05\x02", b"\x01\x01"])
        with self.assertRaises(Socks5Error) as ctx:
            socks5_connect(
                "proxy.example",
                1080,
                "www.netflix.com",
                443,
                "secret_user",
                "secret_pass",
                socket_factory=lambda a, timeout=None: sock,
            )
        self.assertTrue(sock.closed)
        msg = str(ctx.exception)
        self.assertNotIn("secret_user", msg)
        self.assertNotIn("secret_pass", msg)

    def test_socket_error_redacts_credentials(self) -> None:
        def failing_factory(addr, timeout=None):
            raise OSError("failed for secret_user:secret_pass")

        with self.assertRaises(Socks5Error) as ctx:
            socks5_connect(
                "proxy.example",
                1080,
                "www.netflix.com",
                443,
                "secret_user",
                "secret_pass",
                socket_factory=failing_factory,
            )
        msg = str(ctx.exception)
        self.assertNotIn("secret_user", msg)
        self.assertNotIn("secret_pass", msg)


class TestSocks5HTTPSConnection(unittest.TestCase):
    def test_connect_tunnels_and_wraps_tls(self) -> None:
        raw_sock = MagicMock(spec=socket.socket)
        wrapped_sock = MagicMock(spec=ssl.SSLSocket)
        mock_ctx = MagicMock()
        mock_ctx.wrap_socket.return_value = wrapped_sock

        with (
            patch("moviebot.verify.socks5.socks5_connect", return_value=raw_sock) as mock_connect,
            patch("moviebot.verify.socks5.ssl.create_default_context", return_value=mock_ctx),
        ):
            conn = Socks5HTTPSConnection(
                "www.netflix.com",
                port=443,
                proxy_host="us.socks.nordhold.net",
                proxy_port=1080,
                username="u",
                password="p",
                timeout=7.5,
            )
            conn.connect()

        mock_connect.assert_called_once_with(
            "us.socks.nordhold.net",
            1080,
            "www.netflix.com",
            443,
            "u",
            "p",
            timeout=7.5,
        )
        mock_ctx.wrap_socket.assert_called_once_with(raw_sock, server_hostname="www.netflix.com")
        self.assertIs(conn.sock, wrapped_sock)


if __name__ == "__main__":
    unittest.main()
