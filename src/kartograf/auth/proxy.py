#!/usr/bin/env python3
"""
CLMS Authentication Proxy Server.

This script runs as a separate subprocess to handle CLMS API authentication.
It reads credentials (JSON) from their key file, keys/kartograf-clms-credentials.key
of nogat's configuration directory or the file CLMS_CREDENTIALS_FILE names (DEV-13.1),
or, as a fallback, from macOS Keychain, and performs OAuth2 token exchange,
keeping credentials isolated from the main application process.

Security model:
- Credentials are only accessible to this subprocess
- Main application receives only access tokens or proxied responses
- Communication via localhost HTTP (not exposed externally)

Usage:
    python -m kartograf.auth.proxy --port 0  # Auto-select port
    python -m kartograf.auth.proxy --port 9876  # Specific port

The server prints the actual port and then a random key to stdout for the parent
process, a line each. A POST must carry the key (``KEY_HEADER``), so only the process
that started the proxy, which alone reads its stdout, can use it.

The proxy is a server and keeps the logs of DEV-12.4 with Nogat's ``ServerLog``, in
``<state_dir>/kartograf/logs`` beside those of ``kartograf server``: no record holds an
address, a body, a URL of a download or a key.
"""

import argparse
import hmac
import json
import logging
import os
import platform
import re
import secrets
import signal
import socketserver
import stat
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any
from urllib.parse import urlparse

from kartograf._version import agent, build_version
from kartograf.auth.client import KEY_HEADER
from kartograf.config import CLMS_CREDENTIALS, TOOL, credential_source, state_dir
from kartograf.messages import message, reason
from kartograf.server.nogat_logging import ServerLog, agent_class

logger = logging.getLogger(__name__)

# Keychain service name
KEYCHAIN_SERVICE = "clms-token"

# Only these hosts may receive the CLMS access token. /proxy (the CLMS API)
# refuses anything else outright; /download forwards to other https hosts as
# well - a presigned DownloadURL may point at a CDN - but then WITHOUT the
# Authorization header, so the token never leaves the allowlist.
ALLOWED_HOST_SUFFIXES = ("copernicus.eu", "eea.europa.eu")


def _host_allowed(url: str) -> bool:
    """Check whether the token may be forwarded to this URL (https + allowlist).

    The host is read from the URL as ``requests`` would send it. A URL with a user
    name or a backslash is no address of the CLMS API.
    """
    import requests
    from urllib3.exceptions import LocationParseError
    from urllib3.util import parse_url

    if "\\" in url:
        return False
    try:
        sent = parse_url(requests.Request("GET", url).prepare().url or "")
    except (requests.RequestException, LocationParseError):
        return False
    if sent.scheme != "https" or sent.auth is not None:
        return False

    hostname = (sent.host or "").lower()
    return any(
        hostname == suffix or hostname.endswith("." + suffix)
        for suffix in ALLOWED_HOST_SUFFIXES
    )


class CLMSCredentials:
    """
    Manages CLMS OAuth2 credentials.

    Credentials come from their key file (JSON; ``config.credential_source``)
    or, as a fallback, macOS Keychain (service clms-token).
    """

    def __init__(self) -> None:
        self._credentials: dict[str, Any] | None = None
        self._access_token: str | None = None
        self._token_expires: float = 0
        # Why the key file is there but not usable (a text without its content:
        # shown by the health check); None while it is fine or missing.
        self.file_error: str | None = None

    def load_from_file(self) -> bool:
        """Load credentials from their key file, which only its owner may read.

        Raises
        ------
        ConfigError
            ``CLMS_CREDENTIALS`` is set in the environment (DEV-13.1), or
            ``CLMS_CREDENTIALS_FILE`` is blank.
        """
        source = credential_source(CLMS_CREDENTIALS)
        if source.path is None:
            return False
        self.file_error = None
        try:
            mode = source.path.stat().st_mode
            if os.name == "posix" and mode & (stat.S_IRWXO | stat.S_IWGRP):
                self.file_error = message(
                    "auth.clms_credentials_open", file=source.source
                )
                return False
            creds = json.loads(source.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            self.file_error = message(
                "auth.clms_credentials_bad_json", file=source.source, error=reason(e)
            )
            return False
        except (OSError, UnicodeDecodeError) as e:  # a decoding error has the bytes
            self.file_error = message(
                "auth.clms_credentials_unreadable",
                file=source.source,
                error=type(e).__name__,
            )
            return False

        if (
            not isinstance(creds, dict)
            or not creds.get("client_id")
            or not creds.get("private_key")
        ):
            self.file_error = message(
                "auth.clms_credentials_bad_shape", file=source.source
            )
            return False

        self._credentials = creds
        return True

    def load_from_keychain(self) -> bool:
        """Load credentials from macOS Keychain."""
        if platform.system() != "Darwin":
            # Normal case: the key file is the primary source.
            logger.debug("Keychain only available on macOS")
            return False

        try:
            result = subprocess.run(
                ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-w"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode != 0:
                logger.error("Keychain access failed: %s", result.stderr)
                return False

            creds_data = result.stdout.strip()
            if not creds_data:
                return False

            # Handle hex-encoded data
            if not creds_data.startswith("{"):
                try:
                    decoded = bytes.fromhex(creds_data).decode("utf-8")
                    decoded = re.sub(r"\x1b\[\d+~", "", decoded)
                    decoded = decoded.lstrip("\x1b")
                    creds_data = decoded.strip()
                except (ValueError, UnicodeDecodeError):
                    pass

            self._credentials = json.loads(creds_data)
            return True

        except Exception as e:
            logger.error("Failed to load credentials: %s", type(e).__name__)
            return False

    def get_access_token(self) -> str | None:
        """Get valid access token, refreshing if needed."""
        if not self._credentials and not self.load_from_file():
            self.load_from_keychain()
        creds = self._credentials
        if not creds:
            return None

        # Return cached token if still valid
        if self._access_token and time.time() < self._token_expires - 60:
            return self._access_token

        # Exchange for new token
        try:
            import jwt
            import requests

            now = int(time.time())

            payload = {
                "iss": creds.get("client_id"),
                "sub": creds.get("user_id") or creds.get("client_id"),
                "aud": creds.get("token_uri"),
                "iat": now,
                "exp": now + 300,
            }

            headers = {}
            if creds.get("key_id"):
                headers["kid"] = creds["key_id"]

            private_key = creds.get("private_key")
            if not private_key:
                logger.error("Token exchange failed: credentials lack 'private_key'")
                return None

            assertion = jwt.encode(
                payload,
                private_key,
                algorithm="RS256",
                headers=headers if headers else None,
            )

            response = requests.post(
                creds.get("token_uri") or "",
                headers={"User-Agent": agent()},
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": assertion,
                },
                timeout=30,
            )
            response.raise_for_status()
            result = response.json()

            self._access_token = result.get("access_token")
            self._token_expires = time.time() + 3600
            return self._access_token

        except Exception as e:
            logger.error("Token exchange failed: %s", type(e).__name__)
            return None

    @property
    def is_available(self) -> bool:
        """Check if credentials are available."""
        if self._credentials:
            return True
        return self.load_from_file() or self.load_from_keychain()


class ProxyHandler(BaseHTTPRequestHandler):
    """HTTP request handler for the auth proxy."""

    credentials: CLMSCredentials  # Set by run_server() before serving
    key: str  # Set by run_server() before serving
    log: ServerLog  # Set by run_server() before serving

    def handle_one_request(self) -> None:
        """Answer a request and write its access record (DEV-12.4)."""
        started = time.perf_counter()
        self._status = 0  # of the answer; 0 before it
        self._sent = 0  # bytes of its body
        try:
            super().handle_one_request()
        finally:
            if self._status:
                headers = getattr(self, "headers", None)  # none of a broken request
                self.log.access(
                    request_id=secrets.token_hex(8),
                    method=self.command or "",
                    path=urlparse(getattr(self, "path", "")).path,
                    status=self._status,
                    size=self._sent,
                    duration_ms=(time.perf_counter() - started) * 1000,
                    agent=agent_class(headers.get("User-Agent") if headers else None),
                )

    def log_message(self, format: str, *args: Any) -> None:
        """Drop the line of ``http.server``, which names the client (DEV-12.5)."""

    def send_response(self, code: int, message: str | None = None) -> None:
        """Start an answer and keep its status for the access record."""
        self._status = code
        super().send_response(code, message)

    def _send_body(self, data: bytes) -> None:
        """Write a part of the body of the answer."""
        self.wfile.write(data)
        self._sent += len(data)

    def send_json(self, data: dict[str, Any], status: int = 200) -> None:
        """Send JSON response."""
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self._send_body(body)

    def do_GET(self) -> None:
        """Handle GET requests."""
        parsed = urlparse(self.path)

        if parsed.path == "/health":
            available = self.credentials.is_available
            self.send_json(
                {
                    "status": "ok",
                    "credentials_available": available,
                    "credentials_error": None
                    if available
                    else self.credentials.file_error,
                }
            )
        else:
            self.send_json({"error": "Not found"}, 404)

    def do_POST(self) -> None:
        """Handle POST requests - proxy to CLMS API.

        ``/proxy`` forwards an API call with the Bearer token and answers
        with JSON; the target host must be on ``ALLOWED_HOST_SUFFIXES``.
        ``/download`` streams a file body back to the client: an allowlisted
        host gets the token, any other **https** host is forwarded WITHOUT
        the Authorization header (presigned CLMS DownloadURLs may live on a
        CDN), and a non-https URL is refused with 403. A request without the key
        of this start (``KEY_HEADER``) is refused with 403 before its body is read.
        """
        import requests
        import urllib3

        given = self.headers.get(KEY_HEADER, "")
        if not hmac.compare_digest(given.encode(), self.key.encode()):
            self.send_json({"error": f"{KEY_HEADER} missing or wrong"}, 403)
            return

        parsed = urlparse(self.path)

        if parsed.path == "/proxy":
            # Read request body
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length) if content_length else b""

            try:
                request_data = json.loads(body) if body else {}
            except json.JSONDecodeError:
                self.send_json({"error": "Invalid JSON"}, 400)
                return

            # Get target URL and method
            target_url = request_data.get("url")
            method = request_data.get("method", "GET").upper()
            headers = request_data.get("headers", {})
            payload = request_data.get("payload")

            if not target_url:
                self.send_json({"error": "Missing 'url' in request"}, 400)
                return

            if not _host_allowed(target_url):
                self.send_json(
                    {"error": f"Host not allowed: {urlparse(target_url).hostname}"},
                    403,
                )
                return

            # Add authorization
            token = self.credentials.get_access_token()
            if not token:
                self.send_json({"error": "Failed to get access token"}, 500)
                return

            headers["Authorization"] = f"Bearer {token}"
            headers.setdefault("User-Agent", agent())

            # Proxy the request
            try:
                if method == "GET":
                    resp = requests.get(target_url, headers=headers, timeout=60)
                elif method == "POST":
                    headers.setdefault("Content-Type", "application/json")
                    resp = requests.post(
                        target_url,
                        headers=headers,
                        json=payload,
                        timeout=60,
                    )
                else:
                    self.send_json({"error": f"Unsupported method: {method}"}, 400)
                    return

                # Return proxied response
                self.send_json(
                    {
                        "status_code": resp.status_code,
                        "headers": dict(resp.headers),
                        "body": resp.text,
                    }
                )

            except requests.RequestException as e:
                self.send_json({"error": f"Proxy request failed: {e}"}, 502)

        elif parsed.path == "/download":
            # Direct file download with auth
            import requests

            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length) if content_length else b""

            try:
                request_data = json.loads(body) if body else {}
            except json.JSONDecodeError:
                self.send_json({"error": "Invalid JSON"}, 400)
                return

            url = request_data.get("url")
            if not url:
                self.send_json({"error": "Missing 'url'"}, 400)
                return

            # The last step of the CLMS GeoTIFF flow is a presigned DownloadURL, which
            # the API may place on a host outside the allowlist (CDN/object storage).
            # Refusing it would break the whole download, so forward it - but strip the
            # token: a presigned link carries its own authorization. Plain http is still
            # refused (the request itself, and any token, would go in clear text).
            if urlparse(url).scheme != "https":
                self.send_json(
                    {"error": f"Scheme not allowed: {urlparse(url).scheme}"},
                    403,
                )
                return

            headers = {"User-Agent": agent()}
            if _host_allowed(url):
                token = self.credentials.get_access_token()
                if not token:
                    self.send_json({"error": "Failed to get access token"}, 500)
                    return
                headers["Authorization"] = f"Bearer {token}"

            # Phase 1: connect. Nothing has been written to the client yet,
            # so a failure here is still reportable as JSON.
            try:
                resp = requests.get(
                    url,
                    headers=headers,
                    timeout=120,
                    stream=True,
                )
            except requests.RequestException as e:
                self.send_json({"error": f"Download failed: {e}"}, 502)
                return

            # The body is forwarded verbatim (decode_content=False), so the upstream
            # Content-Encoding/Content-Length keep describing exactly the bytes the
            # client receives. Without an upstream Content-Length the body would be
            # delimited by closing the connection (protocol_version is HTTP/1.0), which
            # makes a truncated download indistinguishable from a complete one - frame
            # it as chunked instead and withhold the terminating chunk on failure.
            use_chunked = "Content-Length" not in resp.headers

            try:
                if use_chunked:
                    self.protocol_version = "HTTP/1.1"

                self.send_response(resp.status_code)
                for key, value in resp.headers.items():
                    if key.lower() not in ("transfer-encoding", "connection"):
                        self.send_header(key, value)
                if use_chunked:
                    self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Connection", "close")
                self.end_headers()

                # Phase 2: stream the body. The headers are already out, so an
                # error MUST NOT be reported with send_json - that would append
                # a whole HTTP response to the file the client is writing.
                # Drop the connection instead: the client sees a short read
                # against Content-Length, or a missing terminating chunk.
                try:
                    for chunk in resp.raw.stream(8192, decode_content=False):
                        if use_chunked:
                            self.wfile.write(b"%X\r\n" % len(chunk))
                            self._send_body(chunk)
                            self.wfile.write(b"\r\n")
                        else:
                            self._send_body(chunk)

                    if use_chunked:
                        self.wfile.write(b"0\r\n\r\n")

                except (requests.RequestException, urllib3.exceptions.HTTPError) as e:
                    logger.error("Download stream aborted: %s", type(e).__name__)
                    self.close_connection = True
            finally:
                resp.close()

        else:
            self.send_json({"error": "Not found"}, 404)


class _Server(HTTPServer):
    """An ``HTTPServer`` that does not look up the name of the machine.

    The one of the standard library asks the resolver for it as it binds, which on
    macOS can take longer than the parent waits. Nothing here uses the name.
    """

    def server_bind(self) -> None:
        """Bind to the address and keep it as the name."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = "127.0.0.1", self.server_address[1]


def _interrupt(number: int, frame: object) -> None:
    """End ``serve_forever`` on ``SIGTERM``, with which the parent stops the proxy."""
    raise KeyboardInterrupt


def run_server(port: int = 0) -> None:
    """Run the proxy server until Ctrl+C or ``SIGTERM``."""
    log = ServerLog(TOOL, build_version(), state_dir() / TOOL / "logs")
    ProxyHandler.log = log
    credentials = CLMSCredentials()
    ProxyHandler.credentials = credentials
    ProxyHandler.key = secrets.token_urlsafe(32)

    server = _Server(("127.0.0.1", port), ProxyHandler)
    actual_port = server.server_address[1]

    in_main = threading.current_thread() is threading.main_thread()
    before = signal.signal(signal.SIGTERM, _interrupt) if in_main else None
    log.start({"server": "clms auth proxy", "port": actual_port})

    # Print port and key to stdout for parent process (MUST be the first lines)
    print(actual_port, ProxyHandler.key, sep="\n", flush=True)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        log.stop()
        if in_main:
            signal.signal(signal.SIGTERM, before)


def main() -> None:
    """Run the CLMS authentication proxy from the command line."""
    parser = argparse.ArgumentParser(description="CLMS Authentication Proxy")
    parser.add_argument(
        "--port",
        "-p",
        type=int,
        default=0,
        help="Port to listen on (0 = auto-select)",
    )
    args = parser.parse_args()

    run_server(args.port)


if __name__ == "__main__":
    main()
