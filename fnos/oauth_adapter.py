"""fnOS compatibility for Authlib's OAuth authorization-code client."""

import asyncio
import json
import math
import secrets
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import partial
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urlsplit, urlunsplit

import httpx2
from authlib.common.security import generate_token
from authlib.integrations.httpx_client import AsyncOAuth2Client


FNOS_OAUTH_CLIENT_ID = "YJNMPJUGA9"
FNOS_OAUTH_SCOPES = (
    "trim.user.all", "trim.file.read", "trim.file.write", "trim.download.all",
    "trim.appcenter.all", "trim.photo.all", "trim.baidu_netdisk.all",
    "trim.system.all", "trim.log.all", "trim.storage.all", "trim.docker.all",
)


@dataclass(frozen=True)
class FnosOAuthSession:
    """OAuth credentials with expiry expressed as a Unix timestamp in seconds."""

    access_token: str = field(repr=False)
    refresh_token: str = field(repr=False)
    expires_at: int


@dataclass(frozen=True)
class FnosPendingAuthorization:
    """A browser authorization URL and its five-minute PKCE exchange context."""

    url: str
    code_verifier: str = field(repr=False)
    expires_at: float


def _is_token(value) -> bool:
    return (
        isinstance(value, str) and bool(value) and value.isascii()
        and all(32 < ord(char) < 127 for char in value)
    )


def _origin(endpoint: str, allow_insecure_http: bool) -> str:
    message = "endpoint must be an HTTPS origin without credentials, path, query or fragment"
    try:
        if not isinstance(endpoint, str) or any(char.isspace() or ord(char) < 32 for char in endpoint):
            raise ValueError
        parts = urlsplit(endpoint)
        if (
            not parts.hostname or parts.username is not None or parts.password is not None
            or parts.path not in ("", "/") or parts.query or parts.fragment
            or "\\" in endpoint
        ):
            raise ValueError
        if parts.scheme != "https" and not (parts.scheme == "http" and allow_insecure_http is True):
            raise ValueError
        _ = parts.port
        origin = urlunsplit((parts.scheme, parts.netloc, "", "", ""))
        return str(httpx2.URL(origin)).rstrip("/")
    except (ValueError, TypeError, httpx2.InvalidURL):
        raise ValueError(message) from None


class FnosOAuthAdapter:
    """Adapt fnOS JSON endpoints and token envelopes through public Authlib hooks.

    Close the adapter, or use ``async with``, to release its authorization
    HTTP resources. Restored sessions must reuse their original device ID.
    """

    def __init__(
        self,
        endpoint: str,
        *,
        device_id: str | None = None,
        device_name: str = "pyfnos",
        device_model: str = "CLI",
        device_os: str | None = None,
        client_id: str = FNOS_OAUTH_CLIENT_ID,
        scopes: Sequence[str] = FNOS_OAUTH_SCOPES,
        allow_insecure_http: bool = False,
        transport: httpx2.AsyncBaseTransport | None = None,
    ):
        self.endpoint = _origin(endpoint, allow_insecure_http)
        self.allow_insecure_http = allow_insecure_http is True
        self.device_id = device_id if device_id is not None else f"pyfnos-{secrets.token_hex(8)}"
        self.device_name = device_name
        self.device_model = device_model
        self.device_os = device_os if device_os is not None else (
            "macOS" if sys.platform == "darwin" else "Windows" if sys.platform == "win32" else "Linux"
        )
        self.client_id = client_id
        if isinstance(scopes, (str, bytes)) or not isinstance(scopes, Sequence):
            raise ValueError("scopes must be a sequence of non-empty scope strings")
        self.scopes = tuple(scopes)
        if any(not isinstance(scope, str) or not scope or any(char.isspace() for char in scope) for scope in self.scopes):
            raise ValueError("scopes must be a sequence of non-empty scope strings")
        self._oauth = AsyncOAuth2Client(
            client_id=client_id, scope=" ".join(self.scopes),
            code_challenge_method="S256", token_endpoint_auth_method="fnos_json",
            timeout=10.0, follow_redirects=False, transport=transport, trust_env=False,
        )
        self._oauth.register_client_auth_method(("fnos_json", self._json_client_auth))
        self._oauth.register_compliance_hook("access_token_response", self._token_response)
        self._oauth.register_compliance_hook(
            "refresh_token_response", partial(self._token_response, refreshing=True)
        )

    async def create_authorization_request(self) -> FnosPendingAuthorization:
        """Generate fnOS's manual-code authorization URL using Authlib PKCE."""
        verifier = generate_token(48)
        url, _ = self._oauth.create_authorization_url(
            f"{self.endpoint}/signin", code_verifier=verifier,
            device_id=self.device_id, device_name=self.device_name, device_model=self.device_model,
        )
        parts = urlsplit(url)
        params = [(key, value) for key, value in parse_qsl(parts.query) if key not in {"response_type", "state", "redirect_uri"}]
        url = urlunsplit(parts._replace(query=urlencode(params, quote_via=quote)))
        return FnosPendingAuthorization(url, verifier, time.time() + 300)

    async def exchange_code(self, code: str, pending: FnosPendingAuthorization) -> FnosOAuthSession:
        """Exchange a user-provided code with the verifier that created its URL."""
        if not isinstance(code, str) or not code.strip():
            raise ValueError("authorization code is required")
        if not isinstance(pending, FnosPendingAuthorization) or not math.isfinite(pending.expires_at) or time.time() >= pending.expires_at:
            raise ValueError("authorization code expired; restart authorization")
        return await self._get_session(
            self._oauth.fetch_token(
                f"{self.endpoint}/oauthapi/third-part/token",
                grant_type="authorization_code", code=code.strip(), code_verifier=pending.code_verifier,
            )
        )

    async def refresh(self, session: FnosOAuthSession) -> FnosOAuthSession:
        """Refresh credentials; fnOS may keep or rotate the refresh token."""
        if not _is_token(session.refresh_token):
            raise ValueError("refresh token is unavailable; restart authorization")
        return await self._get_session(
            self._oauth.refresh_token(
                f"{self.endpoint}/oauthapi/refresh", refresh_token=session.refresh_token,
            )
        )

    async def _get_session(self, operation) -> FnosOAuthSession:
        try:
            async with asyncio.timeout(10.0):
                token = await operation
        except (httpx2.TimeoutException, TimeoutError):
            raise RuntimeError("fnOS OAuth request timed out") from None
        except httpx2.RequestError:
            raise RuntimeError("fnOS OAuth network request failed") from None
        return FnosOAuthSession(token["access_token"], token["refresh_token"], token["expires_at"])

    def _json_client_auth(self, client, method, uri, headers, body):
        """Authlib's client-auth extension converts the form body into fnOS JSON."""
        params = parse_qs(body.decode() if isinstance(body, bytes) else body)
        data = {"client_id": client.client_id, "device_id": self.device_id}
        if urlsplit(uri).path == "/oauthapi/refresh":
            data["refresh_token"] = params["refresh_token"][0]
        else:
            data.update(
                code=params["code"][0], code_verifier=params["code_verifier"][0],
                device_name=self.device_name, device_model=self.device_model, device_os=self.device_os,
            )
        headers["Content-Type"] = "application/json"
        headers["Accept"] = "application/json"
        return uri, headers, json.dumps(data, ensure_ascii=False).encode("utf-8")

    @staticmethod
    def _token_response(response: httpx2.Response, *, refreshing: bool = False) -> httpx2.Response:
        """Normalize an fnOS envelope for Authlib without exposing response bodies."""
        error = f"fnOS OAuth request failed (HTTP {response.status_code})"
        if not response.is_success:
            raise RuntimeError(error)
        try:
            envelope = response.json()
        except ValueError:
            raise RuntimeError(f"{error}: invalid JSON") from None
        if not isinstance(envelope, dict) or envelope.get("code") not in (None, 0):
            raise RuntimeError(error)
        data = envelope.get("data")
        if not isinstance(data, dict) or not _is_token(data.get("access_token")):
            raise RuntimeError(f"{error}: invalid access token")
        token_type = data.get("token_type", "Bearer")
        if not isinstance(token_type, str) or token_type.lower() != "bearer":
            raise RuntimeError(f"{error}: unsupported token type")
        refresh = data.get("refresh_token")
        if not (refreshing and refresh is None) and not _is_token(refresh):
            raise RuntimeError(f"{error}: invalid refresh token")
        expiry = data.get("expires_at")
        if expiry is None:
            duration = data.get("expires_in")
            if isinstance(duration, bool) or not isinstance(duration, (float, int)) or not math.isfinite(duration):
                raise RuntimeError(f"{error}: invalid token expiry")
            expiry = int(time.time()) + duration
        elif isinstance(expiry, bool) or not isinstance(expiry, (float, int)) or not math.isfinite(expiry):
            raise RuntimeError(f"{error}: invalid token expiry")
        elif expiry > 1e12:
            expiry /= 1000
        expiry = math.floor(expiry)
        if expiry <= int(time.time()):
            raise RuntimeError(f"{error}: invalid token expiry")
        token = {"access_token": data["access_token"], "token_type": "Bearer", "expires_at": expiry}
        if refresh is not None:
            token["refresh_token"] = refresh
        return httpx2.Response(response.status_code, json=token, request=response.request)

    async def close(self) -> None:
        await self._oauth.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_value, traceback):
        await self.close()
