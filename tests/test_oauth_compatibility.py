import json
import re
import time

import httpx2
import pytest

from fnos import (
    FNOS_OAUTH_CLIENT_ID, FNOS_OAUTH_SCOPES, FnosClient, FnosOAuthAdapter,
    FnosOAuthClient, FnosOAuthSession, FnosPendingAuthorization, FnosRequestClient,
)
from tests.query_cases import ALL_REQUEST_CASES
from tests.query_contract import RecordingClient


@pytest.mark.asyncio
async def test_recording_client_obeys_abstract_contract():
    assert issubclass(FnosClient, FnosRequestClient)
    assert issubclass(FnosOAuthClient, FnosRequestClient)
    assert issubclass(RecordingClient, FnosRequestClient)
    recorder = RecordingClient()
    assert await recorder.request_payload_with_response("user.info", {}) is recorder.response
    assert recorder.calls == [("user.info", {}, 10.0)]


@pytest.mark.parametrize("case", ALL_REQUEST_CASES, ids=lambda case: case.name)
@pytest.mark.asyncio
async def test_existing_queries_over_oauth(case):
    requests = []
    response = {"result": "succ", "data": {"query": case.name}}

    def handle(request):
        requests.append(request)
        assert request.method == "POST"
        assert str(request.url) == "https://nas.example:5667/ogh/ac/w"
        assert request.headers["authorization"] == "Bearer access"
        body = json.loads(request.content)
        assert body.pop("req") == case.endpoint
        assert re.fullmatch(r"\d{13}[a-f0-9]{12}", body.pop("reqid"))
        assert body == case.payload
        assert set(request.extensions["timeout"].values()) == {2.5}
        return httpx2.Response(200, json=[response])

    async with FnosOAuthAdapter("https://nas.example:5667") as adapter:
        assert adapter.client_id == FNOS_OAUTH_CLIENT_ID
        assert adapter.scopes == FNOS_OAUTH_SCOPES
        assert isinstance(await adapter.create_authorization_request(), FnosPendingAuthorization)
        async with FnosOAuthClient(adapter, FnosOAuthSession("access", "refresh", int(time.time()) + 3600), transport=httpx2.MockTransport(handle)) as client:
            kwargs = {**case.kwargs, "timeout": 2.5}
            result = await getattr(case.owner(client), case.method)(*case.args, **kwargs)
    assert result == response
    assert len(requests) == 1
