"""fnOS wire contracts through the real Authlib OAuth implementation."""

import base64
import asyncio
import hashlib
import json
import time
from dataclasses import replace
from urllib.parse import parse_qs, urlsplit

import httpx2
import pytest
from authlib.integrations.httpx_client import AsyncOAuth2Client

from fnos.oauth_adapter import FnosOAuthAdapter, FnosOAuthSession


@pytest.mark.asyncio
async def test_authorization_url_uses_authlib_pkce(monkeypatch):
    calls = []
    original = AsyncOAuth2Client.create_authorization_url

    def track(self, *args, **kwargs):
        calls.append(True)
        return original(self, *args, **kwargs)

    monkeypatch.setattr(AsyncOAuth2Client, "create_authorization_url", track)
    async with FnosOAuthAdapter("https://nas.example:5667", device_id="test-device") as adapter:
        before = time.time()
        pending = await adapter.create_authorization_request()
        after = time.time()
    query = parse_qs(urlsplit(pending.url).query)
    assert calls == [True]
    assert urlsplit(pending.url).path == "/signin"
    assert query["client_id"] == ["YJNMPJUGA9"]
    assert query["device_id"] == ["test-device"]
    assert query["code_challenge_method"] == ["S256"]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(pending.code_verifier.encode()).digest()).rstrip(b"=").decode()
    assert query["code_challenge"] == [challenge]
    assert set(query) == {"client_id", "scope", "code_challenge", "code_challenge_method", "device_id", "device_name", "device_model"}
    assert query["scope"][0].startswith("trim.user.all trim.file.read ")
    assert "%20" in pending.url and "+" not in pending.url
    assert before + 300 <= pending.expires_at <= after + 300
    assert pending.code_verifier not in repr(pending)


@pytest.mark.asyncio
async def test_exchange_uses_authlib_and_fnos_json(monkeypatch):
    calls = []
    original = AsyncOAuth2Client.fetch_token

    async def track(self, *args, **kwargs):
        calls.append(True)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(AsyncOAuth2Client, "fetch_token", track)
    requests = []

    def handle(request):
        requests.append(request)
        return httpx2.Response(200, json={"code": 0, "data": {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600}})

    async with FnosOAuthAdapter("https://nas.example:5667", device_id="test-device", transport=httpx2.MockTransport(handle)) as adapter:
        pending = await adapter.create_authorization_request()
        session = await adapter.exchange_code(" one-time-code ", pending)
    assert calls == [True]
    assert len(requests) == 1
    request = requests[0]
    assert str(request.url) == "https://nas.example:5667/oauthapi/third-part/token"
    assert request.method == "POST"
    assert request.headers["content-type"] == "application/json"
    body = json.loads(request.content)
    assert set(body) == {"client_id", "code", "code_verifier", "device_id", "device_name", "device_model", "device_os"}
    assert body["code"] == "one-time-code"
    assert body["code_verifier"] == pending.code_verifier
    assert session.access_token == "access"
    assert session.refresh_token == "refresh"
    assert time.time() + 3500 < session.expires_at <= time.time() + 3601
    assert "access" not in repr(session) and "refresh" not in repr(session)


@pytest.mark.asyncio
async def test_refresh_uses_authlib_and_fnos_json(monkeypatch):
    calls = []
    original = AsyncOAuth2Client.refresh_token

    async def track(self, *args, **kwargs):
        calls.append(True)
        return await original(self, *args, **kwargs)

    monkeypatch.setattr(AsyncOAuth2Client, "refresh_token", track)

    def handle(request):
        assert request.url.path == "/oauthapi/refresh"
        assert json.loads(request.content) == {"client_id": "YJNMPJUGA9", "device_id": "test-device", "refresh_token": "old-refresh"}
        return httpx2.Response(200, json={"code": 0, "data": {"access_token": "new-access", "expires_in": 3600}})

    async with FnosOAuthAdapter("https://nas.example", device_id="test-device", transport=httpx2.MockTransport(handle)) as adapter:
        refreshed = await adapter.refresh(FnosOAuthSession("old-access", "old-refresh", 0))
    assert calls == [True]
    assert refreshed.access_token == "new-access"
    assert refreshed.refresh_token == "old-refresh"


@pytest.mark.asyncio
async def test_unicode_device_json_content_length():
    def handle(request):
        assert int(request.headers["content-length"]) == len(request.content)
        assert json.loads(request.content)["device_name"] == "飞牛设备"
        return httpx2.Response(200, json={"data": {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600}})

    async with FnosOAuthAdapter("https://nas.example", device_name="飞牛设备", transport=httpx2.MockTransport(handle)) as adapter:
        await adapter.exchange_code("code", await adapter.create_authorization_request())


@pytest.mark.parametrize("kind", ["seconds", "milliseconds", "duration"])
@pytest.mark.asyncio
async def test_token_expiry_normalization(kind):
    expiry = int(time.time()) + 3600
    data = {"access_token": "access", "refresh_token": "refresh"}
    data.update({"expires_in": 3600} if kind == "duration" else {"expires_at": expiry * (1000 if kind == "milliseconds" else 1)})
    async with FnosOAuthAdapter("https://nas.example", transport=httpx2.MockTransport(lambda _: httpx2.Response(200, json={"data": data}))) as adapter:
        session = await adapter.exchange_code("code", await adapter.create_authorization_request())
    assert abs(session.expires_at - expiry) <= 1


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), "3600", 0, -1])
@pytest.mark.asyncio
async def test_token_expiry_rejects_invalid_values(value):
    data = {"access_token": "access", "refresh_token": "refresh", "expires_at": value}
    # Raw JSON also exercises non-standard NaN/Infinity input from gateways.
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, content=json.dumps({"data": data})))
    async with FnosOAuthAdapter("https://nas.example", transport=transport) as adapter:
        with pytest.raises(RuntimeError, match="expiry"):
            await adapter.exchange_code("code", await adapter.create_authorization_request())


@pytest.mark.parametrize("envelope,status", [
    (None, 200), ([], 200), ({"data": {}}, 200),
    ({"code": 9, "data": {"access_token": "secret-access", "refresh_token": "secret-refresh", "expires_in": 3600}}, 200),
    ({"msg": "sensitive-response-body"}, 403),
    ({"data": {"access_token": "", "refresh_token": "secret-refresh", "expires_in": 3600}}, 200),
    ({"data": {"access_token": 123, "refresh_token": "secret-refresh", "expires_in": 3600}}, 200),
    ({"data": {"access_token": "secret-access", "expires_in": 3600}}, 200),
])
@pytest.mark.asyncio
async def test_invalid_token_envelope_is_redacted(envelope, status):
    transport = httpx2.MockTransport(lambda _: httpx2.Response(status, json=envelope))
    async with FnosOAuthAdapter("https://nas.example", transport=transport) as adapter:
        with pytest.raises(RuntimeError) as caught:
            await adapter.exchange_code("secret-code", await adapter.create_authorization_request())
    assert all(secret not in str(caught.value) for secret in ["secret-access", "secret-refresh", "secret-code", "sensitive-response-body"])


@pytest.mark.asyncio
async def test_invalid_token_json_is_redacted():
    async with FnosOAuthAdapter("https://nas.example", transport=httpx2.MockTransport(lambda _: httpx2.Response(200, content=b"sensitive-body"))) as adapter:
        with pytest.raises(RuntimeError, match="JSON") as caught:
            await adapter.exchange_code("secret-code", await adapter.create_authorization_request())
    assert "sensitive-body" not in str(caught.value)


@pytest.mark.asyncio
async def test_expired_pending_and_blank_code_do_not_send():
    def fail(_):
        pytest.fail("invalid authorization input reached network")

    async with FnosOAuthAdapter("https://nas.example", transport=httpx2.MockTransport(fail)) as adapter:
        pending = await adapter.create_authorization_request()
        with pytest.raises(ValueError):
            await adapter.exchange_code("  ", pending)
        with pytest.raises(ValueError, match="expired"):
            await adapter.exchange_code("code", replace(pending, expires_at=time.time() - 1))
        with pytest.raises(ValueError):
            await adapter.refresh(FnosOAuthSession("access", "", 0))


@pytest.mark.parametrize("endpoint", ["http://nas.example", "ws://nas.example", "https://user:pass@nas.example", "https://nas.example/path", "https://nas.example?q=1", "https://nas.example#hash", "nas.example", "https://", "https://nas.example:bad"])
def test_endpoint_restrictions(endpoint):
    with pytest.raises(ValueError):
        FnosOAuthAdapter(endpoint)


@pytest.mark.asyncio
async def test_insecure_http_requires_explicit_opt_in():
    async with FnosOAuthAdapter("http://nas.example:5666/", allow_insecure_http=True) as adapter:
        assert (await adapter.create_authorization_request()).url.startswith("http://nas.example:5666/signin?")


@pytest.mark.asyncio
async def test_oauth_redirects_are_not_followed():
    requests = []

    def handle(request):
        requests.append(request)
        return httpx2.Response(302, headers={"location": "https://other.example/stolen"})

    async with FnosOAuthAdapter("https://nas.example", transport=httpx2.MockTransport(handle)) as adapter:
        with pytest.raises(RuntimeError, match="302"):
            await adapter.exchange_code("code", await adapter.create_authorization_request())
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_oauth_timeout_and_cancellation():
    async def handle(request):
        assert set(request.extensions["timeout"].values()) == {10.0}
        raise httpx2.ReadTimeout("secret-response", request=request)

    async with FnosOAuthAdapter("https://nas.example", transport=httpx2.MockTransport(handle)) as adapter:
        with pytest.raises(RuntimeError, match="timed out") as caught:
            await adapter.exchange_code("code", await adapter.create_authorization_request())
        assert "secret-response" not in str(caught.value)

    async def cancel(_):
        raise asyncio.CancelledError

    async with FnosOAuthAdapter("https://nas.example", transport=httpx2.MockTransport(cancel)) as adapter:
        with pytest.raises(asyncio.CancelledError):
            await adapter.exchange_code("code", await adapter.create_authorization_request())


@pytest.mark.asyncio
async def test_adapter_context_closes_transport():
    class Transport(httpx2.MockTransport):
        closed = False

        async def aclose(self):
            self.closed = True

    transport = Transport(lambda _: httpx2.Response(200))
    with pytest.raises(LookupError):
        async with FnosOAuthAdapter("https://nas.example", transport=transport):
            raise LookupError
    assert transport.closed


@pytest.mark.parametrize("refreshing", [False, True])
@pytest.mark.parametrize("token_type", ["DPoP", "Basic", "", None, 123])
@pytest.mark.asyncio
async def test_explicit_non_bearer_token_type_is_rejected(refreshing, token_type):
    data = {"access_token": "secret-access", "refresh_token": "secret-refresh", "expires_in": 3600, "token_type": token_type}
    transport = httpx2.MockTransport(lambda _: httpx2.Response(200, json={"data": data}))
    async with FnosOAuthAdapter("https://nas.example", transport=transport) as adapter:
        with pytest.raises(RuntimeError, match="token type") as caught:
            if refreshing:
                await adapter.refresh(FnosOAuthSession("old-access", "old-refresh", 0))
            else:
                await adapter.exchange_code("code", await adapter.create_authorization_request())
    assert "secret-access" not in str(caught.value) and "secret-refresh" not in str(caught.value)


@pytest.mark.parametrize("token_type", ["Bearer", "bearer", "BEARER"])
@pytest.mark.asyncio
async def test_explicit_bearer_token_type_is_case_insensitive(token_type):
    data = {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600, "token_type": token_type}
    async with FnosOAuthAdapter("https://nas.example", transport=httpx2.MockTransport(lambda _: httpx2.Response(200, json={"data": data}))) as adapter:
        assert (await adapter.exchange_code("code", await adapter.create_authorization_request())).access_token == "access"


@pytest.mark.parametrize("scopes", ["trim.user.all", b"trim.user.all", None, [""], [" "], [123]])
def test_invalid_scope_configuration_is_rejected(scopes):
    with pytest.raises(ValueError, match="scopes"):
        FnosOAuthAdapter("https://nas.example", scopes=scopes)


@pytest.mark.asyncio
async def test_custom_scope_sequence_preserves_complete_scopes():
    async with FnosOAuthAdapter("https://nas.example", scopes=["trim.user.all", "trim.file.read"]) as adapter:
        query = parse_qs(urlsplit((await adapter.create_authorization_request()).url).query)
    assert query["scope"] == ["trim.user.all trim.file.read"]


@pytest.mark.parametrize("endpoint", ["https://nas.example?", "https://nas.example#", "https://nas.example/?", "https://nas.example/#"])
@pytest.mark.asyncio
async def test_empty_url_delimiters_normalize_to_origin(endpoint):
    def handle(request):
        assert str(request.url) == "https://nas.example/oauthapi/third-part/token"
        return httpx2.Response(200, json={"data": {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600}})

    async with FnosOAuthAdapter(endpoint, transport=httpx2.MockTransport(handle)) as adapter:
        pending = await adapter.create_authorization_request()
        assert adapter.endpoint == "https://nas.example"
        assert urlsplit(pending.url).path == "/signin"
        await adapter.exchange_code("code", pending)
