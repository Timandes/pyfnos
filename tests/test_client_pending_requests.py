"""Request lifecycle cleanup without connecting to a NAS."""

import asyncio
import json
from unittest.mock import AsyncMock

import pytest

from fnos import FnosClient, NotConnectedError


@pytest.fixture
def client():
    client = FnosClient()
    client.connected = True
    client.request = AsyncMock()
    return client


@pytest.mark.asyncio
@pytest.mark.parametrize("response_kind", ["reqid", "host_name", "no_reqid", "non_json"])
async def test_response_is_unchanged_and_pending_request_is_removed(client, response_kind):
    async def respond(raw):
        request = json.loads(raw)
        if response_kind == "reqid":
            response = {"reqid": request["reqid"], "result": "succ", "rsp": 123}
        elif response_kind == "host_name":
            response = {
                "reqid": request["reqid"],
                "req": "appcgi.sysinfo.getHostName",
                "result": "succ",
                "data": {"hostName": "stub-nas", "trimVersion": "1.0"},
            }
        elif response_kind == "no_reqid":
            response = '{"result":"succ","rsp":123}'
        else:
            response = "stub raw response"
        responses.append(response)
        await client._process_message(
            json.dumps(response) if isinstance(response, dict) else response
        )

    responses = []
    client.request.side_effect = respond
    payload = {"name": "stub"}

    response = await client.request_payload_with_response("sysinfo.uptime", payload)

    assert response == responses[0]
    assert payload == {"name": "stub"}
    assert client.pending_requests == {}


@pytest.mark.asyncio
async def test_response_timeout_cleans_pending_and_preserves_existing_exception(client):
    with pytest.raises(Exception) as error:
        await client.request_payload_with_response("sysinfo.uptime", {}, timeout=0)

    assert type(error.value) is Exception
    assert str(error.value) == "请求 sysinfo.uptime 超时"
    assert client.pending_requests == {}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "source_error",
    [OSError("send failed"), TimeoutError("send timed out"), NotConnectedError("disconnected")],
)
async def test_send_failure_cleans_pending_and_propagates_original_error(client, source_error):
    futures = []

    async def fail(raw):
        futures.append(client.pending_requests[json.loads(raw)["reqid"]]["future"])
        raise source_error

    client.request.side_effect = fail

    with pytest.raises(type(source_error)) as error:
        await client.request_payload_with_response("sysinfo.uptime", {})

    assert error.value is source_error
    assert client.pending_requests == {}
    assert futures[0].cancelled()


@pytest.mark.asyncio
async def test_serialization_failure_does_not_leave_pending_requests(client):
    with pytest.raises(TypeError):
        await client.request_payload_with_response("sysinfo.uptime", {"bad": object()})

    assert client.pending_requests == {}


@pytest.mark.asyncio
async def test_not_connected_does_not_register_pending_requests(client):
    client.connected = False

    with pytest.raises(NotConnectedError):
        await client.request_payload_with_response("sysinfo.uptime", {})

    assert client.pending_requests == {}


@pytest.mark.asyncio
@pytest.mark.parametrize("during_send", [False, True])
async def test_cancellation_cleans_pending_and_propagates(client, during_send):
    started = asyncio.Event()
    futures = []

    async def send(raw):
        futures.append(client.pending_requests[json.loads(raw)["reqid"]]["future"])
        started.set()
        if during_send:
            await asyncio.Future()

    client.request.side_effect = send
    task = asyncio.create_task(client.request_payload_with_response("sysinfo.uptime", {}))
    try:
        await asyncio.wait_for(started.wait(), timeout=1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert client.pending_requests == {}
        assert futures[0].cancelled()
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["timeout", "send_failure", "cancel"])
async def test_cleanup_keeps_other_requests_and_ignores_late_responses(client, outcome):
    sent = asyncio.Queue()

    async def send(raw):
        request = json.loads(raw)
        sent.put_nowait(request)
        if request["req"] == "stub.expired" and outcome == "send_failure":
            raise OSError("send failed")

    client.request.side_effect = send
    active = None
    expired = asyncio.create_task(
        client.request_payload_with_response(
            "stub.expired", {}, timeout=0 if outcome == "timeout" else 10
        )
    )
    try:
        expired_request = await asyncio.wait_for(sent.get(), timeout=1)
        active = asyncio.create_task(client.request_payload_with_response("stub.active", {}))
        active_request = await asyncio.wait_for(sent.get(), timeout=1)
        if outcome == "cancel":
            expired.cancel()
        expected_error = {
            "timeout": Exception,
            "send_failure": OSError,
            "cancel": asyncio.CancelledError,
        }[outcome]
        with pytest.raises(expected_error):
            await expired

        assert set(client.pending_requests) == {active_request["reqid"]}

        await client._process_message(
            json.dumps({"reqid": expired_request["reqid"], "result": "succ"})
        )
        assert not active.done()
        assert set(client.pending_requests) == {active_request["reqid"]}

        # A response without reqid must reach the active request, rather than
        # being consumed by a stale entry from a failed request.
        await client._process_message('{"result":"succ","rsp":"active"}')
        assert await active == '{"result":"succ","rsp":"active"}'
        assert client.pending_requests == {}
    finally:
        tasks = [task for task in (active, expired) if task is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["timeout", "send_failure", "cancel"])
async def test_late_host_name_response_keeps_existing_heartbeat(client, outcome):
    client.ws = AsyncMock()
    await client._send_second_request()
    initial_request = json.loads(client.ws.send.call_args.args[0])
    initial_response = {
        "reqid": initial_request["reqid"],
        "req": "appcgi.sysinfo.getHostName",
        "result": "succ",
        "data": {"hostName": "initial-nas", "trimVersion": "1.0"},
    }
    await client._process_message(json.dumps(initial_response))
    heartbeat = client.heartbeat_task
    heartbeat_tasks = {heartbeat}
    sent = asyncio.Queue()

    async def send(raw):
        sent.put_nowait(json.loads(raw))
        if outcome == "send_failure":
            raise OSError("send failed")

    client.request.side_effect = send
    task = asyncio.create_task(
        client.request_payload_with_response(
            "appcgi.sysinfo.getHostName", {}, timeout=0 if outcome == "timeout" else 10
        )
    )
    try:
        request = await asyncio.wait_for(sent.get(), timeout=1)
        if outcome == "cancel":
            task.cancel()
        expected_error = {
            "timeout": Exception,
            "send_failure": OSError,
            "cancel": asyncio.CancelledError,
        }[outcome]
        with pytest.raises(expected_error):
            await task
        assert client.pending_requests == {}

        late_response = {
            **initial_response,
            "reqid": request["reqid"],
            "data": {"hostName": "late-nas", "trimVersion": "2.0"},
        }
        await client._process_message(json.dumps(late_response))
        heartbeat_tasks.add(client.heartbeat_task)

        assert client.heartbeat_task is heartbeat
        assert client.host_name == "initial-nas"
        assert client.trim_version == "1.0"
        await client.close()
        await asyncio.gather(heartbeat, return_exceptions=True)
        assert heartbeat.cancelled()
    finally:
        task.cancel()
        for heartbeat_task in heartbeat_tasks:
            heartbeat_task.cancel()
        await asyncio.gather(task, *heartbeat_tasks, return_exceptions=True)


@pytest.mark.asyncio
async def test_unknown_host_name_response_does_not_initialize_connection(client):
    client.ws = AsyncMock()
    await client._send_second_request()
    initial_request = json.loads(client.ws.send.call_args.args[0])
    response = {
        "reqid": "unknown-host-request",
        "req": "appcgi.sysinfo.getHostName",
        "result": "succ",
        "data": {"hostName": "initial-nas", "trimVersion": "1.0"},
    }
    try:
        await client._process_message(json.dumps(response))
        assert client.heartbeat_task is None
        assert client.host_name is None
        assert client.trim_version is None

        response["reqid"] = initial_request["reqid"]
        await client._process_message(json.dumps(response))
        assert client.host_name == "initial-nas"
        assert client.trim_version == "1.0"
        assert client.heartbeat_task is not None
    finally:
        await client.close()
        if client.heartbeat_task is not None:
            await asyncio.gather(client.heartbeat_task, return_exceptions=True)


@pytest.mark.asyncio
async def test_duplicate_initial_host_name_response_keeps_single_heartbeat(client):
    client.ws = AsyncMock()
    await client._send_second_request()
    initial_request = json.loads(client.ws.send.call_args.args[0])
    response = json.dumps({
        "reqid": initial_request["reqid"],
        "req": "appcgi.sysinfo.getHostName",
        "result": "succ",
        "data": {"hostName": "initial-nas", "trimVersion": "1.0"},
    })
    await client._process_message(response)
    heartbeat = client.heartbeat_task
    try:
        await client._process_message(response)
        assert client.heartbeat_task is heartbeat
    finally:
        await client.close()
        heartbeat.cancel()
        await asyncio.gather(heartbeat, client.heartbeat_task, return_exceptions=True)
