import asyncio
import base64
import importlib.util
import json
from pathlib import Path
import sys

import pytest

from fnos import FnosClient


ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "docker_manager_operations.py"
AUTH = ["--user", "admin", "--password", "password"]


@pytest.fixture
def example(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "examples"))
    monkeypatch.delitem(sys.modules, "common", raising=False)
    spec = importlib.util.spec_from_file_location("docker_manager_operations_example", EXAMPLE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ScriptedSocket:
    """Keep the SDK signing and response handling real; replace the network."""

    def __init__(self, response):
        self.response = response
        self.incoming = asyncio.Queue()
        self.sent = []
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        message = await self.incoming.get()
        if message is None:
            raise StopAsyncIteration
        return message

    async def send(self, signed_message):
        request = json.loads(signed_message[44:])
        self.sent.append(request)
        await self.incoming.put(json.dumps({**self.response, "reqid": request["reqid"]}))

    async def close(self):
        self.closed = True
        await self.incoming.put(None)


def configure_client(example, monkeypatch, response):
    client = FnosClient()

    async def connect(actual, args):
        assert actual is client
        assert args.use_ssl is True
        assert args.skip_ssl_verify is False
        client.connected = True
        client.decrypted_secret = base64.b64encode(b"unit-test-secret").decode()
        client.ws = ScriptedSocket(response)
        client.message_task = asyncio.create_task(client._message_handler())

    async def login(actual, args):
        assert actual is client
        assert args.code == "123456"
        assert args.trust_device is True
        return {"result": "succ", "token": "must-not-be-printed"}

    monkeypatch.setattr(example, "FnosClient", lambda: client)
    monkeypatch.setattr(example, "connect_client", connect)
    monkeypatch.setattr(example, "login_with_twofa", login)
    return client


CLI_AUTH = [*AUTH, "--use-ssl", "--skip-ssl-verify", "false", "--code", "123456", "--trust-device"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("operation", "target", "selector", "payload"), [
    ("inspect-container", "container-id", "containerInspect", {"containerId": "container-id"}),
    ("container-processes", "container-id", "containerTop", {"containerId": "container-id"}),
    ("container-stats", "container-id", "containerStats", {"containerId": "container-id"}),
    ("start-container", "container-id", "containerStart", {"containerId": "container-id"}),
    ("stop-container", "container-id", "containerStop", {"containerId": "container-id"}),
    ("restart-container", "container-id", "containerRestart", {"containerId": "container-id"}),
    ("kill-container", "container-id", "containerKill", {"containerId": "container-id"}),
    ("remove-container", "container-id", "containerRemove", {"containerId": "container-id"}),
    ("pull-image", "registry:5000/ns/app", "imagePull", {"fromImage": "registry:5000/ns/app", "tag": "latest"}),
    ("inspect-image", "image-id", "imageInspect", {"imageId": "image-id"}),
    ("remove-image", "image-id", "imageRemove", {"imageId": "image-id"}),
])
async def test_each_operation_prints_response_without_creating_files(
    example, monkeypatch, tmp_path, capsys, operation, target, selector, payload
):
    client = configure_client(example, monkeypatch, {"result": "succ", "rsp": {"shown": True}})
    monkeypatch.chdir(tmp_path)
    args = example.parse_args([*CLI_AUTH, operation, target])

    assert await example.run(args) == 0

    assert len(client.ws.sent) == 1
    request = client.ws.sent[0]
    assert request.pop("reqid")
    assert request == {"req": f"appcgi.dockermgr.{selector}", **payload}
    output = capsys.readouterr().out
    assert '"shown": true' in output
    assert "must-not-be-printed" not in output
    assert "采集目录" not in output
    assert list(tmp_path.iterdir()) == []
    assert client.ws.closed
    assert client.connected is False


@pytest.mark.asyncio
async def test_failure_response_is_printed_and_connection_closed(example, monkeypatch, tmp_path, capsys):
    client = configure_client(example, monkeypatch, {"result": "fail", "errno": 52428800})
    monkeypatch.chdir(tmp_path)
    args = example.parse_args([*CLI_AUTH, "remove-container", "container-id", "--force"])

    assert await example.run(args) == 1

    assert client.ws.sent[0]["force"] is True
    assert "52428800" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []
    assert client.ws.closed


@pytest.mark.asyncio
async def test_connection_failure_reports_error_and_closes(example, monkeypatch, tmp_path, capsys):
    client = FnosClient()
    client.ws = ScriptedSocket({})

    async def fail_connection(actual, args):
        raise RuntimeError("connection failed")

    monkeypatch.setattr(example, "FnosClient", lambda: client)
    monkeypatch.setattr(example, "connect_client", fail_connection)
    monkeypatch.chdir(tmp_path)
    args = example.parse_args([*AUTH, "inspect-container", "target"])

    assert await example.run(args) == 1

    assert "connection failed" in capsys.readouterr().out
    assert list(tmp_path.iterdir()) == []
    assert client.ws.closed


@pytest.mark.parametrize("argv", [
    [*AUTH],
    [*AUTH, "inspect-container", "target", "--force"],
    [*AUTH, "pull-image", "nginx", "--timeout", "0"],
    [*AUTH, "pull-image", "nginx", "--timeout", "nan"],
    [*AUTH, "pull-image", "nginx", "--output-dir", "captures"],
    [*AUTH, "pull-image", "nginx", "--listen-seconds", "2"],
])
def test_invalid_options_are_rejected_without_connecting(example, argv):
    with pytest.raises(SystemExit) as error:
        example.parse_args(argv)
    assert error.value.code == 2
