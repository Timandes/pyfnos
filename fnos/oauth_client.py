"""Bearer-protected HTTP transport for fnOS business requests."""

import asyncio
import math
import secrets
import time
from collections.abc import Awaitable, Callable
from typing import Any

import httpx2
from authlib.integrations.httpx_client import OAuth2Auth

from .oauth_adapter import FnosOAuthAdapter, FnosOAuthSession, _is_token
from .request_client import FnosRequestClient


class FnosOAuthClient(FnosRequestClient):
    """Call the fnOS CGI gateway with an OAuth session.

    ``save_session`` is awaited before publishing refreshed credentials.
    Closing this client releases its HTTP resources; the caller owns the
    adapter's separate authorization resources.
    """

    def __init__(
        self,
        adapter: FnosOAuthAdapter,
        session: FnosOAuthSession,
        *,
        save_session: Callable[[FnosOAuthSession], Awaitable[None]] | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
    ):
        if not isinstance(session, FnosOAuthSession) or not _is_token(session.access_token) or not _is_token(session.refresh_token):
            raise ValueError("a valid OAuth session is required")
        try:
            if isinstance(session.expires_at, bool) or not isinstance(session.expires_at, (int, float)) or not math.isfinite(session.expires_at):
                raise ValueError
        except (ValueError, OverflowError):
            raise ValueError("session expiry must be a finite Unix timestamp") from None
        self.adapter = adapter
        self._session = session
        self._save_session = save_session
        self._refresh_task: asyncio.Task | None = None
        self._refresh_storage_failed = False
        self._closed = False
        self._http = httpx2.AsyncClient(
            timeout=10.0, follow_redirects=False, transport=transport, trust_env=False,
        )

    @property
    def session(self) -> FnosOAuthSession:
        """Current immutable session, including any successfully saved refresh."""
        return self._session

    def _ensure_usable(self) -> None:
        if self._refresh_storage_failed:
            raise RuntimeError("refreshed session could not be saved; restart authorization")
        if self._closed:
            raise RuntimeError("OAuth client is closed")

    async def request_payload_with_response(
        self, req: str, payload: dict, timeout: float = 10.0
    ) -> Any:
        self._ensure_usable()
        if not isinstance(req, str) or not req.strip():
            raise ValueError("req is required")
        if not isinstance(payload, dict):
            raise ValueError("payload must be a dict")
        try:
            if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not math.isfinite(timeout) or timeout <= 0:
                raise ValueError
        except (ValueError, OverflowError):
            raise ValueError("timeout must be a finite positive number of seconds") from None
        request = {**payload, "req": req, "reqid": f"{int(time.time() * 1000)}{secrets.token_hex(6)}"}
        if self._session.expires_at <= int(time.time()) + 60:
            await self._refresh()
        token = self._session.access_token
        response = await self._send(request, timeout, token)
        if response.status_code == 401:
            if self._session.access_token == token:
                await self._refresh()
            response = await self._send(request, timeout, self._session.access_token)
        if not response.is_success:
            raise RuntimeError(f"fnOS API request failed (HTTP {response.status_code})")
        try:
            value = response.json()
        except ValueError:
            raise RuntimeError(f"fnOS API returned invalid JSON (HTTP {response.status_code})") from None
        return value[0] if isinstance(value, list) and len(value) == 1 else value

    async def _send(self, request: dict, timeout: float, token: str) -> httpx2.Response:
        self._ensure_usable()
        try:
            async with asyncio.timeout(timeout):
                return await self._http.post(
                    f"{self.adapter.endpoint}/ogh/ac/w", json=request,
                    headers={"accept": "application/json"}, timeout=timeout,
                    auth=OAuth2Auth({"access_token": token, "token_type": "Bearer"}),
                )
        except (httpx2.TimeoutException, TimeoutError):
            raise RuntimeError("fnOS API request timed out") from None
        except httpx2.RequestError:
            raise RuntimeError("fnOS API network request failed") from None

    async def _refresh(self) -> None:
        self._ensure_usable()
        if self._refresh_task is None:
            self._refresh_task = asyncio.create_task(self._refresh_session())
            self._refresh_task.add_done_callback(self._refresh_finished)
        await asyncio.shield(self._refresh_task)

    def _refresh_finished(self, task: asyncio.Task) -> None:
        if self._refresh_task is task:
            self._refresh_task = None
        # All waiters may have been cancelled while the shared task continued.
        if not task.cancelled():
            task.exception()

    async def _refresh_session(self) -> None:
        next_session = await self.adapter.refresh(self._session)
        if self._save_session is not None:
            try:
                await self._save_session(next_session)
            except asyncio.CancelledError:
                self._refresh_storage_failed = True
                raise
            except Exception:
                self._refresh_storage_failed = True
                raise RuntimeError("refreshed session could not be saved; restart authorization") from None
        self._session = next_session

    async def close(self) -> None:
        """Finish any shared refresh and close this client's HTTP resources."""
        self._closed = True
        try:
            if self._refresh_task is not None:
                await asyncio.shield(self._refresh_task)
        except Exception:
            # Refresh errors have already been delivered to request waiters.
            pass
        finally:
            await self._http.aclose()

    async def __aenter__(self):
        self._ensure_usable()
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.close()
