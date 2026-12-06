"""Replay captured Docker operation contracts over the real WebSocket client."""

import json

import pytest

from fnos import FnosClient
from tests.docker_operation_cases import DOCKER_OPERATION_CASES
from tests.mock_server_fixtures import MOCK_SERVER_ROOT


pytestmark = pytest.mark.integration


class RecordingFnosClient(FnosClient):
    """Observe actual outgoing requests while retaining real transport and signing."""

    def __init__(self):
        super().__init__()
        self.docker_requests = []

    async def request(self, message):
        packet = json.loads(message)
        if packet.get("req", "").startswith("appcgi.dockermgr."):
            self.docker_requests.append(packet)
        return await super().request(message)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", DOCKER_OPERATION_CASES, ids=lambda case: case.name)
async def test_docker_operation_matches_captured_request_and_response(case):
    request_path = MOCK_SERVER_ROOT / "requests" / case.endpoint / "case-1.json"
    response_path = MOCK_SERVER_ROOT / "responses" / f"{case.endpoint}.json"
    expected_request = json.loads(request_path.read_text(encoding="utf-8"))
    expected_response = json.loads(response_path.read_text(encoding="utf-8"))

    client = RecordingFnosClient()
    try:
        await client.connect("127.0.0.1:5666")
        login = await client.login("admin", "admin", timeout=20.0)
        assert login.get("result") == "succ"

        manager = case.owner(client)
        response = await getattr(manager, case.method)(*case.args, **case.kwargs)

        assert len(client.docker_requests) == 1
        request = client.docker_requests[0]
        reqid = request["reqid"]
        assert isinstance(reqid, str) and reqid
        assert reqid != expected_request["reqid"]
        assert request == {**expected_request, "reqid": reqid}
        assert response.get("result") == "succ"
        assert response == {**expected_response, "reqid": reqid}
    finally:
        await client.close()
