"""HTTP gateway and token lifecycle contracts, using real Authlib auth."""

import asyncio
import json
import re
import time
from contextlib import asynccontextmanager

import httpx2
import pytest
from authlib.integrations.httpx_client import OAuth2Auth

from fnos.oauth_adapter import FnosOAuthAdapter, FnosOAuthSession
from fnos.oauth_client import FnosOAuthClient


def session(seconds=3600):
    return FnosOAuthSession("old-access", "old-refresh", int(time.time()) + seconds)


@asynccontextmanager
async def clients(api_handler, *, initial=None, refresh_handler=None, save=None):
    if refresh_handler is None:
        refresh_handler = lambda _: httpx2.Response(200, json={"data": {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}})
    async with FnosOAuthAdapter("https://nas.example:5667", transport=httpx2.MockTransport(refresh_handler)) as adapter:
        async with FnosOAuthClient(adapter, initial or session(), save_session=save, transport=httpx2.MockTransport(api_handler)) as client:
            yield client, adapter


@pytest.mark.asyncio
async def test_gateway_request_uses_authlib_and_preserves_payload(monkeypatch):
    signed = []
    original = OAuth2Auth.auth_flow

    def track(self, request):
        signed.append(True)
        yield from original(self, request)

    monkeypatch.setattr(OAuth2Auth, "auth_flow", track)

    def handle(request):
        assert request.method == "POST"
        assert str(request.url) == "https://nas.example:5667/ogh/ac/w"
        assert request.headers["authorization"] == "Bearer old-access"
        body = json.loads(request.content)
        assert body["req"] == "user.info"
        assert re.fullmatch(r"\d{13}[a-f0-9]{12}", body["reqid"])
        assert body["data"] == {"name": "飞牛"}
        assert set(request.extensions["timeout"].values()) == {2.5}
        return httpx2.Response(200, json=[{"result": "succ"}])

    payload = {"req": "wrong", "reqid": "wrong", "data": {"name": "飞牛"}}
    async with clients(handle) as (client, _):
        assert await client.request_payload_with_response("user.info", payload, 2.5) == {"result": "succ"}
    assert payload == {"req": "wrong", "reqid": "wrong", "data": {"name": "飞牛"}}
    assert signed == [True]


@pytest.mark.parametrize("value", [[], [{"a": 1}, {"b": 2}], {"result": "fail", "errno": 4352}])
@pytest.mark.asyncio
async def test_response_shapes_are_preserved(value):
    async with clients(lambda _: httpx2.Response(200, json=value)) as (client, _):
        assert await client.request_payload_with_response("user.info", {}) == value


@pytest.mark.parametrize("req,payload,timeout", [("", {}, 1), (" ", {}, 1), (None, {}, 1), ("user.info", [], 1), ("user.info", None, 1), ("user.info", {}, 0), ("user.info", {}, -1), ("user.info", {}, True), ("user.info", {}, float("nan")), ("user.info", {}, float("inf")), ("user.info", {}, "1")])
@pytest.mark.asyncio
async def test_request_validation(req, payload, timeout):
    def fail(_):
        pytest.fail("invalid request reached network")

    async with clients(fail) as (client, _):
        with pytest.raises(ValueError):
            await client.request_payload_with_response(req, payload, timeout)


@pytest.mark.asyncio
async def test_expiring_token_refreshes_before_send():
    order = []

    async def save(value):
        assert value.access_token == "new-access"
        order.append("save")

    def api(request):
        assert request.headers["authorization"] == "Bearer new-access"
        order.append("api")
        return httpx2.Response(200, json={"result": "succ"})

    async with clients(api, initial=session(60), save=save) as (client, _):
        await client.request_payload_with_response("user.info", {})
        assert client.session.refresh_token == "new-refresh"
    assert order == ["save", "api"]


@pytest.mark.asyncio
async def test_refresh_is_shared_between_concurrent_requests():
    entered, release = asyncio.Event(), asyncio.Event()
    refreshes = []

    async def refresh(_):
        refreshes.append(True)
        entered.set()
        await release.wait()
        return httpx2.Response(200, json={"data": {"access_token": "new-access", "refresh_token": "new-refresh", "expires_in": 3600}})

    async with clients(lambda _: httpx2.Response(200, json={"result": "succ"}), initial=session(0), refresh_handler=refresh) as (client, _):
        tasks = [asyncio.create_task(client.request_payload_with_response("user.info", {})) for _ in range(6)]
        await asyncio.wait_for(entered.wait(), 1)
        release.set()
        assert await asyncio.gather(*tasks) == [{"result": "succ"}] * 6
    assert refreshes == [True]


@pytest.mark.parametrize("second_status", [200, 401])
@pytest.mark.asyncio
async def test_401_refreshes_once_and_reuses_reqid(second_status):
    requests, refreshes = [], []

    def api(request):
        requests.append(request)
        status = 401 if len(requests) == 1 else second_status
        return httpx2.Response(status, json={"result": "succ"})

    def refresh(_):
        refreshes.append(True)
        return httpx2.Response(200, json={"data": {"access_token": "new-access", "expires_in": 3600}})

    async with clients(api, refresh_handler=refresh) as (client, _):
        if second_status == 401:
            with pytest.raises(RuntimeError, match="401"):
                await client.request_payload_with_response("user.info", {})
        else:
            assert await client.request_payload_with_response("user.info", {}) == {"result": "succ"}
    assert len(requests) == 2 and refreshes == [True]
    assert json.loads(requests[0].content)["reqid"] == json.loads(requests[1].content)["reqid"]
    assert requests[1].headers["authorization"] == "Bearer new-access"


@pytest.mark.asyncio
async def test_simultaneous_401_reuses_new_session():
    refreshed = asyncio.Event()
    old_requests, refreshes = [], []

    async def api(request):
        if request.headers["authorization"] == "Bearer old-access":
            old_requests.append(True)
            if len(old_requests) == 1:
                await refreshed.wait()
            return httpx2.Response(401)
        return httpx2.Response(200, json={"result": "succ"})

    async def refresh(_):
        refreshes.append(True)
        refreshed.set()
        return httpx2.Response(200, json={"data": {"access_token": "new-access", "expires_in": 3600}})

    async with clients(api, refresh_handler=refresh) as (client, _):
        results = await asyncio.wait_for(asyncio.gather(*(client.request_payload_with_response("user.info", {}) for _ in range(2))), 2)
    assert results == [{"result": "succ"}] * 2
    assert refreshes == [True] and len(old_requests) == 2


@pytest.mark.asyncio
async def test_cancelling_one_waiter_preserves_shared_refresh():
    entered, release = asyncio.Event(), asyncio.Event()
    refreshes = []

    async def refresh(_):
        refreshes.append(True)
        entered.set()
        await release.wait()
        return httpx2.Response(200, json={"data": {"access_token": "new-access", "expires_in": 3600}})

    async with clients(lambda _: httpx2.Response(200, json={"result": "succ"}), initial=session(0), refresh_handler=refresh) as (client, _):
        first = asyncio.create_task(client.request_payload_with_response("user.info", {}))
        await asyncio.wait_for(entered.wait(), 1)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        second = asyncio.create_task(client.request_payload_with_response("user.info", {}))
        release.set()
        assert await asyncio.wait_for(second, 1) == {"result": "succ"}
    assert refreshes == [True]


@pytest.mark.asyncio
async def test_session_is_published_only_after_save():
    saving, release = asyncio.Event(), asyncio.Event()
    api_calls = []

    async def save(_):
        saving.set()
        await release.wait()

    def api(_):
        api_calls.append(True)
        return httpx2.Response(200, json={"result": "succ"})

    async with clients(api, initial=session(0), save=save) as (client, _):
        task = asyncio.create_task(client.request_payload_with_response("user.info", {}))
        await asyncio.wait_for(saving.wait(), 1)
        assert client.session.access_token == "old-access" and api_calls == []
        release.set()
        await task
        assert client.session.access_token == "new-access"


@pytest.mark.asyncio
async def test_failed_session_save_blocks_future_requests():
    refreshes = []

    async def save(_):
        raise OSError("secret-storage-message")

    def refresh(_):
        refreshes.append(True)
        return httpx2.Response(200, json={"data": {"access_token": "new-access", "refresh_token": "rotated", "expires_in": 3600}})

    def api(_):
        pytest.fail("request sent after session storage failed")

    async with clients(api, initial=session(0), refresh_handler=refresh, save=save) as (client, _):
        for _ in range(2):
            with pytest.raises(RuntimeError, match="restart authorization") as caught:
                await client.request_payload_with_response("user.info", {})
            assert "secret-storage-message" not in str(caught.value)
        assert client.session.access_token == "old-access"
    assert refreshes == [True]


@pytest.mark.asyncio
async def test_response_body_is_within_timeout():
    class SlowStream(httpx2.AsyncByteStream):
        async def __aiter__(self):
            await asyncio.Event().wait()
            yield b"{}"

    async with clients(lambda _: httpx2.Response(200, stream=SlowStream())) as (client, _):
        with pytest.raises(RuntimeError, match="timed out"):
            await client.request_payload_with_response("user.info", {}, 0.01)


@pytest.mark.parametrize("status,body", [(403, b"secret-body"), (302, b"secret-body"), (200, b"secret-body")])
@pytest.mark.asyncio
async def test_http_errors_and_redirects_are_redacted(status, body):
    requests = []

    def api(request):
        requests.append(request)
        return httpx2.Response(status, content=body, headers={"location": "https://other.example"})

    async with clients(api) as (client, _):
        with pytest.raises(RuntimeError) as caught:
            await client.request_payload_with_response("user.info", {})
    assert "secret-body" not in str(caught.value)
    assert len(requests) == 1


@pytest.mark.asyncio
async def test_client_context_closes_only_its_transport():
    class Transport(httpx2.MockTransport):
        closed = False

        async def aclose(self):
            self.closed = True

    transport = Transport(lambda _: httpx2.Response(200, json={"result": "succ"}))
    async with FnosOAuthAdapter("https://nas.example") as adapter:
        with pytest.raises(LookupError):
            async with FnosOAuthClient(adapter, session(), transport=transport):
                raise LookupError
        assert transport.closed
        assert (await adapter.create_authorization_request()).url.startswith("https://nas.example/signin?")


@pytest.mark.asyncio
async def test_request_cancellation_preserves_next_request():
    calls = []

    async def api(_):
        calls.append(True)
        if len(calls) == 1:
            raise asyncio.CancelledError
        return httpx2.Response(200, json={"result": "succ"})

    async with clients(api) as (client, _):
        with pytest.raises(asyncio.CancelledError):
            await client.request_payload_with_response("user.info", {})
        assert await client.request_payload_with_response("user.info", {}) == {"result": "succ"}
