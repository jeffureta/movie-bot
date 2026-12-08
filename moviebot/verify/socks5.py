"""Pure-stdlib SOCKS5 (RFC 1928 / RFC 1929) client and HTTPSConnection."""

from __future__ import annotations

import http.client
import socket
import ssl
from collections.abc import Callable, Mapping, Sequence

DEFAULT_NORDVPN_SOCKS5_HOSTS: dict[str, str] = {
    "US": "us.socks.nordhold.net",
    "NL": "nl.socks.nordhold.net",
    "SE": "se.socks.nordhold.net",
}


class Socks5Error(Exception):
    """Raised when SOCKS5 negotiation or tunneling fails."""


def resolve_socks5_host(
    country_code: str,
    overrides: Mapping[str, str] | Sequence[tuple[str, str]] = (),
) -> str | None:
    """Resolve a SOCKS5 proxy hostname for the given ISO country code."""
    code = country_code.strip().upper()
    if isinstance(overrides, Mapping):
        for k, v in overrides.items():
            if k.strip().upper() == code:
                return v
    else:
        for k, v in overrides:
            if k.strip().upper() == code:
                return v
    return DEFAULT_NORDVPN_SOCKS5_HOSTS.get(code)


def _redact(message: str, username: str, password: str) -> str:
    redacted = message
    if username:
        redacted = redacted.replace(username, "***")
    if password:
        redacted = redacted.replace(password, "***")
    return redacted


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    chunks: list[bytes] = []
    remaining = n
    while remaining > 0:
        chunk = sock.recv(remaining)
        if not chunk:
            raise Socks5Error("Unexpected EOF from SOCKS5 proxy")
        chunks.append(chunk)
        remaining -= len(chunk)
    return b"".join(chunks)


def socks5_connect(
    proxy_host: str,
    proxy_port: int,
    target_host: str,
    target_port: int,
    username: str,
    password: str,
    timeout: float = 10.0,
    socket_factory: Callable[..., socket.socket] = socket.create_connection,
) -> socket.socket:
    """Open a TCP connection through a SOCKS5 proxy using RFC 1929 user/pass auth."""
    user_bytes = username.encode("utf-8")
    pass_bytes = password.encode("utf-8")
    host_bytes = target_host.encode("idna")
    if len(user_bytes) > 255 or len(pass_bytes) > 255:
        raise Socks5Error("SOCKS5 username/password exceeds 255 bytes")
    if len(host_bytes) > 255:
        raise Socks5Error("Target hostname exceeds 255 bytes")

    sock: socket.socket | None = None
    try:
        sock = socket_factory((proxy_host, proxy_port), timeout=timeout)
        sock.settimeout(timeout)

        # 1. RFC 1928 greeting: VER=5, NMETHODS=1, METHOD=2 (username/password)
        sock.sendall(b"\x05\x01\x02")
        ver, method = _recv_exact(sock, 2)
        if ver != 0x05 or method != 0x02:
            raise Socks5Error(f"SOCKS5 proxy rejected username/password auth (ver={ver}, method={method})")

        # 2. RFC 1929 username/password subnegotiation
        auth_req = bytes([0x01, len(user_bytes)]) + user_bytes + bytes([len(pass_bytes)]) + pass_bytes
        sock.sendall(auth_req)
        auth_ver, auth_status = _recv_exact(sock, 2)
        if auth_ver != 0x01 or auth_status != 0x00:
            raise Socks5Error(f"SOCKS5 authentication failed (status={auth_status})")

        # 3. RFC 1928 CONNECT with ATYP=0x03 (domain name, remote DNS)
        port_bytes = target_port.to_bytes(2, "big")
        connect_req = bytes([0x05, 0x01, 0x00, 0x03, len(host_bytes)]) + host_bytes + port_bytes
        sock.sendall(connect_req)

        rep_ver, rep_code, _rsv, atyp = _recv_exact(sock, 4)
        if rep_ver != 0x05 or rep_code != 0x00:
            raise Socks5Error(f"SOCKS5 CONNECT failed (reply={rep_code})")

        if atyp == 0x01:
            _recv_exact(sock, 4 + 2)
        elif atyp == 0x03:
            addr_len = _recv_exact(sock, 1)[0]
            _recv_exact(sock, addr_len + 2)
        elif atyp == 0x04:
            _recv_exact(sock, 16 + 2)
        else:
            raise Socks5Error(f"SOCKS5 proxy returned unsupported ATYP={atyp}")

        return sock
    except Socks5Error as exc:
        if sock is not None:
            sock.close()
        raise Socks5Error(_redact(str(exc), username, password)) from None
    except OSError as exc:
        if sock is not None:
            sock.close()
        raise Socks5Error(_redact(f"SOCKS5 connection error: {exc}", username, password)) from None


class Socks5HTTPSConnection(http.client.HTTPSConnection):
    """HTTPSConnection that tunnels TCP through a SOCKS5 proxy."""

    def __init__(
        self,
        host: str,
        port: int | None = None,
        *,
        proxy_host: str,
        proxy_port: int = 1080,
        username: str = "",
        password: str = "",
        timeout: float = 10.0,
        context: ssl.SSLContext | None = None,
    ) -> None:
        super().__init__(host, port=port or 443, timeout=timeout, context=context)
        self._custom_context = context
        self._proxy_host = proxy_host
        self._proxy_port = proxy_port
        self._username = username
        self._password = password

    def connect(self) -> None:
        raw_sock = socks5_connect(
            self._proxy_host,
            self._proxy_port,
            self.host,
            self.port,
            self._username,
            self._password,
            timeout=self.timeout if self.timeout is not None else 10.0,
        )
        ctx = self._custom_context if self._custom_context is not None else ssl.create_default_context()
        self.sock = ctx.wrap_socket(raw_sock, server_hostname=self.host)
