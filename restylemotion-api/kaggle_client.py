"""
kaggle_client.py – shared gradio_client wrapper for the Kaggle servers.

- Long httpx timeouts (the Kaggle GPU calls take minutes).
- One cached Client per env var; rebuilt when the URL changes, dropped after a connection error.
- submit() + job.result(timeout) with an overall time limit; the job is cancelled on timeout.
- One retry after 5 s for connection-type failures (never for ZeroGPU quota errors).
"""
import os, ssl, socket, time, threading
import httpx
from gradio_client import Client

HTTPX_TIMEOUT = httpx.Timeout(connect=60, read=900, write=120, pool=60)
RETRY_DELAY = 5  # seconds

_CONNECTION_HINTS = (
    "timed out", "timeout", "handshake", "ssl", "connection reset", "connection aborted",
    "connection refused", "could not fetch config", "cannot connect", "failed to connect",
    "connecterror", "connection error", "server disconnected", "remoteprotocolerror",
    "temporary failure in name resolution", "getaddrinfo failed",
)

# Client factory; tests swap this for a fake.
client_factory = lambda url: Client(url, verbose=False, httpx_kwargs={"timeout": HTTPX_TIMEOUT})


class JobTimeout(TimeoutError):
    """The remote job did not finish within the overall limit."""


def is_quota_error(msg: str) -> bool:
    m = msg.lower()
    return "zerogpu quota" in m or "exceeded your" in m


def is_connection_error(e: BaseException) -> bool:
    """True for network-level failures worth one retry (timeouts, SSL handshake, resets, config fetch)."""
    if isinstance(e, JobTimeout):
        return False  # the overall limit was hit; retrying would just double the wait
    seen = set()
    while e is not None and id(e) not in seen:
        seen.add(id(e))
        if isinstance(e, (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError,
                          ssl.SSLError, ConnectionError, socket.timeout, TimeoutError)):
            return True
        text = f"{type(e).__name__}: {e}".lower()
        if any(h in text for h in _CONNECTION_HINTS):
            return True
        e = e.__cause__ or e.__context__
    return False


def short(e: BaseException) -> str:
    """First 200 chars of the real error, for showing after the friendly message."""
    return f"{type(e).__name__}: {e}"[:200]


class KaggleClient:
    def __init__(self, env_var: str):
        self.env_var = env_var
        self._client = None
        self._url = None
        self._lock = threading.Lock()

    def reset(self):
        with self._lock:
            self._client = None
            self._url = None

    def get(self):
        url = os.environ.get(self.env_var, "").strip()
        if not url:
            raise RuntimeError(f"{self.env_var} is not set.")
        with self._lock:
            if self._client is None or self._url != url:
                self._client = client_factory(url)
                self._url = url
            return self._client

    def _attempt(self, args, api_name: str, timeout: float):
        job = self.get().submit(*args, api_name=api_name)
        try:
            return job.result(timeout=timeout)
        except TimeoutError as e:
            # Future.result raises TimeoutError only when our wait ran out
            if not job.done():
                try:
                    job.cancel()
                except Exception:
                    pass
                raise JobTimeout(f"No result after {int(timeout)} seconds.") from e
            raise

    def call(self, *args, api_name: str, limit: float):
        """Run the endpoint with an overall time limit, retrying once on connection errors."""
        deadline = time.monotonic() + limit
        try:
            return self._attempt(args, api_name, limit)
        except Exception as e:
            if is_quota_error(str(e)) or not is_connection_error(e):
                if not isinstance(e, JobTimeout):
                    self.reset()
                raise
            self.reset()
            print(f"[{self.env_var}] connection error, retrying once in {RETRY_DELAY}s: {short(e)}")
            time.sleep(RETRY_DELAY)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise JobTimeout(f"No result after {int(limit)} seconds.") from e
            try:
                return self._attempt(args, api_name, remaining)
            except Exception:
                self.reset()
                raise
