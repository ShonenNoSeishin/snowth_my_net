"""The only way an integration talks to an API: GET, JSON, bounded, and TLS that is checked.

An integration reads an inventory; it never changes one. This client has no other method than
GET, so a mistake elsewhere in the code cannot become a request that writes. TLS is never
switched off: a certificate is checked against a CA file, the system's CAs, or a pinned
SHA-256 fingerprint (a self-signed hypervisor), and a certificate that matches none of them
ends the connection before anything is sent.
"""

from __future__ import annotations

import hashlib
import hmac
import http.client
import json
import socket
import ssl
from dataclasses import dataclass
from urllib.parse import quote, urlencode, urlparse

MAX_BODY = 16 * 1024 * 1024
TIMEOUT = 15.0


class IntegrationError(Exception):
    pass


def normalize_fingerprint(text: str) -> str:
    """``AB:CD:…`` or ``abcd…`` (64 hex digits) -> lower case hex without separators."""
    digits = text.replace(":", "").replace(" ", "").lower()
    if len(digits) != 64 or any(c not in "0123456789abcdef" for c in digits):
        raise IntegrationError("a fingerprint is the SHA-256 of the certificate: 64 hex digits")
    return digits


class _UnixConnection(http.client.HTTPConnection):
    def __init__(self, path: str, timeout: float) -> None:
        super().__init__("localhost", timeout=timeout)
        self._path = path

    def connect(self) -> None:
        if not hasattr(socket, "AF_UNIX"):
            raise IntegrationError("no unix:// socket on this system: use http:// or https://")
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(self.timeout)
        sock.connect(self._path)
        self.sock = sock


class _PinnedConnection(http.client.HTTPSConnection):
    """TLS whose certificate must have this SHA-256, whatever signed it (self-signed)."""

    def __init__(self, host: str, port: int | None, fingerprint: str, timeout: float,
                 context: ssl.SSLContext) -> None:
        super().__init__(host, port, timeout=timeout, context=context)
        self._fingerprint = fingerprint

    def connect(self) -> None:
        super().connect()
        der = self.sock.getpeercert(binary_form=True) or b""
        if not hmac.compare_digest(hashlib.sha256(der).hexdigest(), self._fingerprint):
            self.sock.close()
            raise IntegrationError("the server's certificate is not the pinned one "
                                   "(fingerprint mismatch): nothing was sent")


@dataclass
class Client:
    url: str                          # unix:///path, http://host:port, https://host:port
    headers: dict[str, str]
    ca_file: str | None = None
    fingerprint: str | None = None    # normalized
    client_cert: tuple[str, str] | None = None     # (cert file, key file) for mutual TLS
    timeout: float = TIMEOUT
    # The reader's explicit choice, never a default: any certificate is accepted, so whoever
    # sits between this host and the server can read the token. Logged at every read, and
    # shown as "not verified" on the page.
    insecure: bool = False

    def _connection(self) -> http.client.HTTPConnection:
        parsed = urlparse(self.url)
        if parsed.scheme == "unix":
            return _UnixConnection(parsed.path, self.timeout)
        if parsed.scheme == "http":
            return http.client.HTTPConnection(parsed.hostname, parsed.port, timeout=self.timeout)
        if parsed.scheme != "https":
            raise IntegrationError(f"{self.url}: unix://, http:// or https:// only")
        if self.insecure and not self.fingerprint:
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE   # asked for, by name, by an admin
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            return http.client.HTTPSConnection(parsed.hostname, parsed.port,
                                               timeout=self.timeout, context=context)
        if self.fingerprint:
            # A self-signed certificate has no CA to check it against: it is checked against
            # its pinned fingerprint instead, right after the handshake and before a single
            # byte of the request is sent (_PinnedConnection.connect). Not "no verification".
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        else:
            context = ssl.create_default_context(cafile=self.ca_file)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        if self.client_cert:
            context.load_cert_chain(*self.client_cert)
        if self.fingerprint:
            return _PinnedConnection(parsed.hostname, parsed.port, self.fingerprint,
                                     self.timeout, context)
        return http.client.HTTPSConnection(parsed.hostname, parsed.port, timeout=self.timeout,
                                           context=context)

    def get(self, path: str, query: dict | None = None):
        """The decoded JSON at ``path``; any other answer is an ``IntegrationError``."""
        base = urlparse(self.url).path if not self.url.startswith("unix:") else ""
        target = base.rstrip("/") + "/" + "/".join(quote(p, safe="") for p in
                                                    path.strip("/").split("/"))
        if query:
            target += "?" + urlencode(query)
        conn = None
        try:
            conn = self._connection()
            conn.request("GET", target, headers={"Accept": "application/json", **self.headers})
            response = conn.getresponse()
            body = response.read(MAX_BODY + 1)
        except IntegrationError:
            raise
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            raise IntegrationError(f"{_where(self.url)}: {exc}") from None
        finally:
            if conn is not None:
                conn.close()
        if len(body) > MAX_BODY:
            raise IntegrationError(f"{_where(self.url)}: an answer larger than 16 MiB, refused")
        if response.status in (401, 403):
            raise IntegrationError(f"{_where(self.url)}: refused ({response.status}): check the "
                                   "token and its rights")
        if response.status != 200:
            raise IntegrationError(f"{_where(self.url)}: {path} answered {response.status}")
        try:
            return json.loads(body)
        except ValueError:
            raise IntegrationError(f"{_where(self.url)}: {path} did not answer JSON") from None


@dataclass(frozen=True)
class Certificate:
    fingerprint: str              # AB:CD:… as the server's own pages show it
    subject: str
    issuer: str
    not_after: str
    self_signed: bool


def peek_certificate(url: str, timeout: float = TIMEOUT) -> Certificate:
    """The certificate an https server presents, read before anything is sent to it — what
    the reader compares with the server's own before trusting it."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise IntegrationError("only an https:// address has a certificate to show")
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE           # to read it, not to trust it
    try:
        with socket.create_connection((parsed.hostname, parsed.port or 443), timeout) as raw, \
                context.wrap_socket(raw, server_hostname=parsed.hostname) as tls:
            der = tls.getpeercert(binary_form=True) or b""
    except (OSError, ssl.SSLError) as exc:
        raise IntegrationError(f"{_where(url)}: {exc}") from None
    digest = hashlib.sha256(der).hexdigest().upper()
    subject = issuer = not_after = ""
    try:
        from cryptography import x509

        cert = x509.load_der_x509_certificate(der)
        subject, issuer = cert.subject.rfc4514_string(), cert.issuer.rfc4514_string()
        not_after = cert.not_valid_after_utc.strftime("%Y-%m-%d")
    except (ImportError, ValueError):
        pass
    return Certificate(":".join(digest[i:i + 2] for i in range(0, 64, 2)), subject, issuer,
                       not_after, bool(subject) and subject == issuer)


def _where(url: str) -> str:
    """The URL without anything a user may have put in it by mistake (a token, a password)."""
    parsed = urlparse(url)
    if parsed.scheme == "unix":
        return url
    return f"{parsed.scheme}://{parsed.hostname}:{parsed.port or ''}".rstrip(":")
