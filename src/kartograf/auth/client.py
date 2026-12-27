"""
CLMS Authentication Proxy Client.

This module provides a client for communicating with the CLMS Auth Proxy.
The proxy is automatically started as a subprocess when needed.
"""

import atexit
import contextlib
import logging
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO, Any, Optional

import requests

from kartograf._version import agent
from kartograf.config import CLMS_CREDENTIALS, credential_source
from kartograf.messages import message

logger = logging.getLogger(__name__)

# The header of a POST that carries the key of the running proxy
KEY_HEADER = "X-Kartograf-Proxy-Key"

# How long a proxy that still runs may take to start; one that stopped is seen at once
PROXY_STARTUP_TIMEOUT = 30  # seconds
PROXY_HEALTH_CHECK_INTERVAL = 0.2  # seconds


def _ascii(text: object) -> str:
    """Return ``text`` as a notice can carry it: other characters escaped."""
    return str(text).encode("ascii", "backslashreplace").decode("ascii")


class AuthProxyClient:
    """
    Client for CLMS Authentication Proxy.

    Manages the proxy subprocess lifecycle and provides methods
    for authenticated CLMS API requests.

    The proxy runs as a separate subprocess, isolating credentials
    from the main application. This ensures that sensitive data
    (private keys, tokens) are never exposed to the parent process.

    Examples
    --------
    >>> client = AuthProxyClient()
    >>> if client.is_available():
    ...     response = client.proxy_request(
    ...         url="https://land.copernicus.eu/api/...",
    ...         method="POST",
    ...         payload={"key": "value"},
    ...     )
    ...     client.download_file(
    ...         url="https://land.copernicus.eu/...",
    ...         output_path=Path("clc.tif"),
    ...     )
    """

    _instance: Optional["AuthProxyClient"] = None
    # Subprocess state is CLASS state, like _proxy_port: a second object
    # (a lost __new__ race, or an explicitly reset singleton) must see the
    # already running child instead of starting a second proxy.
    _proxy_process: subprocess.Popen[str] | None = None
    _proxy_port: int | None = None
    # The key of the running child, which it asks of every POST.
    _proxy_key: str | None = None
    # Why the proxy has no credentials although a source is configured (the
    # ``credentials_error`` of its last health check: a text, never a secret).
    _credentials_error: str | None = None
    _stderr_thread: threading.Thread | None = None
    # The last line of the child's stderr that is not empty: why it stopped.
    _stderr_line: str = ""
    # Guards the whole start/check sequence: without it a second thread sees
    # a live process with _proxy_port still unset and builds "None/health".
    _lock = threading.Lock()

    def __new__(cls) -> "AuthProxyClient":
        """Singleton pattern - only one proxy instance.

        Double-checked under ``_lock``: the first client is routinely built
        from several threads at once (parallel downloads with ``workers``),
        and two instances would mean two proxy
        subprocesses. ``__new__`` never runs under ``_ensure_proxy``, so the
        non-reentrant lock is never taken twice.
        """
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        """Initialize proxy client."""
        if not hasattr(self, "_initialized"):
            self._initialized = True
            self.last_error: str | None = None
            """Why the proxy did not start or the last ``proxy_request`` returned
            ``None`` (the callers put it into their exception or notice: the log line
            does not reach ``--json``)."""
            self._session = requests.Session()
            self._session.headers["User-Agent"] = agent()
            atexit.register(self._cleanup)

    def _cleanup(self) -> None:
        """Cleanup proxy process on exit."""
        proc = AuthProxyClient._proxy_process
        if proc:
            logger.debug("Shutting down auth proxy...")
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                # kill() only delivers the signal - reap the child so it
                # does not linger as a zombie for the rest of the session.
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=5)
            AuthProxyClient._proxy_process = None
            AuthProxyClient._proxy_port = None

    def _start_proxy(self) -> bool:
        """Start the proxy subprocess.

        Called under ``_lock`` from :meth:`_ensure_proxy` (the lock is not
        reentrant, so it is never taken again here).
        """
        proc_running = AuthProxyClient._proxy_process
        if proc_running and proc_running.poll() is None:
            return True  # Already running

        logger.info("Starting CLMS auth proxy...")

        try:
            # Start proxy as subprocess
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "kartograf.auth.proxy",
                    "--port",
                    "0",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            AuthProxyClient._proxy_process = proc
            AuthProxyClient._stderr_line = ""
            # Both pipes exist (stdout/stderr=PIPE); the check narrows the
            # Optional types of Popen.stdout/stderr.
            stdout, stderr = proc.stdout, proc.stderr
            if stdout is None or stderr is None:
                raise RuntimeError("Proxy process pipes are not available")

            # The child logs one line per request to stderr. Nobody reading
            # that pipe means the child blocks on write() once the ~64 kB
            # pipe buffer fills (a few dozen downloads) - drain it.
            AuthProxyClient._stderr_thread = threading.Thread(
                target=self._drain_stderr,
                args=(stderr,),
                daemon=True,
            )
            AuthProxyClient._stderr_thread.start()

            # Read the port and the key in a thread: a child that never prints
            # them (and never exits) would otherwise block this call forever.
            first_lines: list[str] = []
            reader = threading.Thread(
                target=lambda: first_lines.extend(
                    (stdout.readline(), stdout.readline())
                ),
                daemon=True,
            )
            reader.start()
            reader.join(PROXY_STARTUP_TIMEOUT)

            if reader.is_alive() or len([x for x in first_lines if x.strip()]) < 2:
                self._fail_proxy(self._why_not_started(proc))
                return False

            AuthProxyClient._proxy_port = int(first_lines[0].strip())
            AuthProxyClient._proxy_key = first_lines[1].strip()
            logger.info("Auth proxy started on port %s", self._proxy_port)

            # Wait for proxy to be ready
            if not self._wait_for_proxy():
                self._fail_proxy(self._why_not_started(proc))
                return False

            return True

        except Exception as e:
            self._fail_proxy(message("auth.proxy_not_started", error=_ascii(e)))
            return False

    @staticmethod
    def _why_not_started(proc: subprocess.Popen[str]) -> str:
        """Tell a child that stopped, with its last words, from one that is slow."""
        try:
            code = proc.wait(timeout=1)  # its pipe may close just before it ends
        except subprocess.TimeoutExpired:
            return message("auth.proxy_slow", seconds=PROXY_STARTUP_TIMEOUT)
        if AuthProxyClient._stderr_thread is not None:
            AuthProxyClient._stderr_thread.join(1)
        error = _ascii(AuthProxyClient._stderr_line) or "-"
        return message("auth.proxy_stopped", code=code, error=error)

    @staticmethod
    def _drain_stderr(stream: IO[str]) -> None:
        """Forward the child's stderr to DEBUG logs until it closes."""
        try:
            for line in stream:
                logger.debug("auth proxy: %s", line.rstrip())
                if line.strip():
                    AuthProxyClient._stderr_line = line.strip()
        except Exception as e:  # pragma: no cover - stream closed abruptly
            logger.debug("Stopped draining proxy stderr: %s", e)

    def _fail_proxy(self, problem: str) -> None:
        """Log a startup failure and leave no half-started child behind."""
        logger.error("%s", problem)
        self.last_error = problem

        proc = AuthProxyClient._proxy_process
        if proc is not None:
            try:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    # kill() only delivers the signal - reap the child.
                    with contextlib.suppress(subprocess.TimeoutExpired):
                        proc.wait(timeout=5)
            except Exception as e:  # pragma: no cover - already dead
                logger.debug("Failed to terminate proxy: %s", e)

        AuthProxyClient._proxy_process = None
        AuthProxyClient._proxy_port = None

    def _wait_for_proxy(self) -> bool:
        """Wait for proxy to become ready; one that stopped never will."""
        proc = AuthProxyClient._proxy_process
        start = time.time()
        while time.time() - start < PROXY_STARTUP_TIMEOUT:
            if proc is not None and proc.poll() is not None:
                return False
            try:
                resp = self._session.get(
                    f"http://127.0.0.1:{self._proxy_port}/health",
                    timeout=1,
                )
                if resp.status_code == 200:
                    return True
            except requests.RequestException:
                pass
            time.sleep(PROXY_HEALTH_CHECK_INTERVAL)

        return False

    def _ensure_proxy(self) -> bool:
        """Ensure proxy is running.

        The whole check-and-start sequence runs under ``_lock`` so that a
        concurrent caller either waits for the port or sees a ready proxy -
        never a live process with ``_proxy_port`` still unset.
        """
        with AuthProxyClient._lock:
            proc = AuthProxyClient._proxy_process
            if AuthProxyClient._proxy_port and proc:
                # Check if still running
                if proc.poll() is None:
                    return True
                # Process died, restart
                logger.warning("Proxy process died, restarting...")

            return self._start_proxy()

    @property
    def proxy_url(self) -> str | None:
        """Return proxy base URL if available."""
        if self._proxy_port:
            return f"http://127.0.0.1:{self._proxy_port}"
        return None

    @staticmethod
    def _key_header() -> dict[str, str]:
        """Return the header with the key of the running proxy."""
        return {KEY_HEADER: AuthProxyClient._proxy_key or ""}

    def is_available(self) -> bool:
        """
        Check if auth proxy is available and has credentials.

        Returns
        -------
        bool
            True if proxy can provide authentication.

        Raises
        ------
        ConfigError
            ``CLMS_CREDENTIALS`` is set in the environment, or
            ``CLMS_CREDENTIALS_FILE`` is blank.
        """
        self.last_error = None
        # The proxy reads credentials from their key file or (macOS only) from
        # the Keychain. With neither source the answer is already known, so do
        # not pay for a subprocess and an open localhost port.
        source = credential_source(CLMS_CREDENTIALS)
        if source.path is None and platform.system() != "Darwin":
            logger.debug("No CLMS credentials source available - proxy not started")
            return False

        if not self._ensure_proxy():
            return False

        try:
            resp = self._session.get(
                f"{self.proxy_url}/health",
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                AuthProxyClient._credentials_error = data.get("credentials_error")
                return bool(data.get("credentials_available", False))
        except requests.RequestException as e:
            logger.debug("Health check failed: %s", e)

        return False

    def credentials_problem(self) -> str | None:
        """
        Why the CLMS credentials cannot be used, as the proxy tells it.

        A proxy that did not start tells nothing: then why it did not.

        Returns
        -------
        str or None
            The text of the proxy (e.g. the file is not valid JSON), why the
            proxy did not start, or ``None`` when the credentials are usable or
            nothing is configured.
        """
        if self.is_available():
            return None
        return self.last_error or AuthProxyClient._credentials_error

    def proxy_request(
        self,
        url: str,
        method: str = "GET",
        headers: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any] | None:
        """
        Send authenticated request through proxy.

        Parameters
        ----------
        url : str
            Target URL for the request.
        method : str
            HTTP method (GET, POST).
        headers : dict, optional
            Additional headers.
        payload : dict, optional
            Request payload for POST.

        Returns
        -------
        dict or None
            Response with status_code, headers, body.
        """
        self.last_error = None
        if not self._ensure_proxy():
            return None

        try:
            resp = self._session.post(
                f"{self.proxy_url}/proxy",
                json={
                    "url": url,
                    "method": method,
                    "headers": headers or {},
                    "payload": payload,
                },
                headers=self._key_header(),
                timeout=120,
            )
            if resp.status_code == 200:
                answer: dict[str, Any] = resp.json()
                return answer
            else:
                self.last_error = f"Proxy request failed: {resp.text}"
        except requests.RequestException as e:
            self.last_error = f"Proxy request error: {e}"

        logger.debug(self.last_error)
        return None

    def download_file(
        self,
        url: str,
        output_path: Path,
    ) -> bool:
        """
        Download file through authenticated proxy.

        Parameters
        ----------
        url : str
            URL to download.
        output_path : Path
            Local path to save the file.

        Returns
        -------
        bool
            True only if the whole body was received and moved into place.
            A truncated download returns False and leaves no file behind.
        """
        if not self._ensure_proxy():
            return False

        # Write through a per-process/per-thread temp file so that a partial
        # body never becomes the output: the proxy signals a truncated stream
        # by dropping the connection (missing terminating chunk or a short
        # read against Content-Length), which surfaces here as a
        # RequestException in the middle of iter_content.
        tmp_path = output_path.with_name(
            f"{output_path.name}.{os.getpid()}_{threading.get_ident()}.tmp"
        )

        resp = None
        try:
            resp = self._session.post(
                f"{self.proxy_url}/download",
                json={"url": url},
                headers=self._key_header(),
                timeout=300,
                stream=True,
            )

            if resp.status_code != 200:
                logger.error("Download failed: %s", resp.status_code)
                return False

            output_path.parent.mkdir(parents=True, exist_ok=True)
            written = 0
            with open(tmp_path, "wb") as f:
                for chunk in resp.iter_content(chunk_size=8192):
                    f.write(chunk)
                    written += len(chunk)

            if not self._body_complete(resp, written):
                return False

            os.replace(tmp_path, output_path)
            return True

        except requests.RequestException as e:
            logger.error("Download error: %s", e)
        finally:
            # stream=True keeps the connection open until the body is read to
            # the end; a truncated read would otherwise leak the socket.
            if resp is not None:
                resp.close()
            # No-op after a successful os.replace.
            tmp_path.unlink(missing_ok=True)

        return False

    @staticmethod
    def _body_complete(resp: requests.Response, written: int) -> bool:
        """
        Check the received size against Content-Length where comparable.

        The proxy forwards the upstream body verbatim (raw bytes plus the
        original Content-Encoding), so Content-Length counts the *encoded*
        bytes while iter_content yields decoded ones. The comparison is
        therefore only meaningful when no content coding is in play.
        """
        expected = resp.headers.get("Content-Length")
        if expected is None:
            return True

        encoding = resp.headers.get("Content-Encoding")
        if encoding and encoding.lower() != "identity":
            return True

        try:
            expected_bytes = int(expected)
        except (TypeError, ValueError):
            logger.debug("Unparsable Content-Length: %r", expected)
            return True

        if written != expected_bytes:
            logger.error(
                "Download truncated: got %d B, expected %d B", written, expected_bytes
            )
            return False

        return True

    def shutdown(self) -> None:
        """Explicitly shutdown the proxy."""
        self._cleanup()
