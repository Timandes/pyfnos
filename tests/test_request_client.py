import inspect
import time

import httpx2
import pytest

from fnos.client import FnosClient
from fnos.oauth_adapter import FnosOAuthAdapter, FnosOAuthSession
from fnos.oauth_client import FnosOAuthClient
from fnos.request_client import FnosRequestClient


@pytest.mark.asyncio
async def test_abstract_client_requires_request_implementation():
    with pytest.raises(TypeError):
        FnosRequestClient()

    class IncompleteClient(FnosRequestClient):
        pass

    with pytest.raises(TypeError):
        IncompleteClient()

    class CompleteClient(FnosRequestClient):
        async def request_payload_with_response(self, req, payload, timeout=10.0):
            return {"result": "succ"}

    assert await CompleteClient().request_payload_with_response("user.info", {}) == {"result": "succ"}


@pytest.mark.asyncio
async def test_transports_explicitly_implement_the_shared_base():
    for cls in (FnosClient, FnosOAuthClient):
        assert FnosRequestClient in cls.__bases__
        assert not inspect.isabstract(cls)
    ws = FnosClient()
    await ws.close()
    async with FnosOAuthAdapter("https://nas.example") as adapter:
        async with FnosOAuthClient(adapter, FnosOAuthSession("access", "refresh", int(time.time()) + 3600), transport=httpx2.MockTransport(lambda _: httpx2.Response(200, json={"result": "succ"}))) as client:
            assert isinstance(client, FnosRequestClient)
            assert await client.request_payload_with_response("user.info", {}) == {"result": "succ"}
