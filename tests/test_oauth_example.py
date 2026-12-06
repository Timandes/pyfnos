import importlib.util
import time
from pathlib import Path

import pytest

from fnos import FnosOAuthSession, FnosPendingAuthorization, FnosRequestClient


def load_example():
    path = Path(__file__).resolve().parents[1] / "examples/oauth.py"
    spec = importlib.util.spec_from_file_location("oauth_example", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def configure(module, monkeypatch, failure=None):
    state = {"adapter_closed": False, "client_closed": False, "requests": []}

    class Adapter:
        def __init__(self, endpoint, **kwargs):
            state["endpoint"] = endpoint
            state["options"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            state["adapter_closed"] = True

        async def create_authorization_request(self):
            return FnosPendingAuthorization("https://nas.example/signin?code_challenge=public-challenge", "secret-verifier", time.time() + 300)

        async def exchange_code(self, code, pending):
            assert code == "secret-code"
            assert pending.code_verifier == "secret-verifier"
            if failure == "exchange":
                raise RuntimeError("secret-code secret-verifier secret-access")
            return FnosOAuthSession("secret-access", "secret-refresh", int(time.time()) + 3600)

    class Client(FnosRequestClient):
        def __init__(self, adapter, session):
            assert session.access_token == "secret-access"

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            state["client_closed"] = True

        async def request_payload_with_response(self, req, payload, timeout=10.0):
            state["requests"].append((req, payload, timeout))
            if failure == "api":
                raise RuntimeError("secret-access secret-refresh")
            if failure == "business":
                return {"result": "fail", "errmsg": "secret-access"}
            return {"result": "succ", "userInfo": {"secret": "secret-access"}}

    monkeypatch.setattr(module, "FnosOAuthAdapter", Adapter)
    monkeypatch.setattr(module, "FnosOAuthClient", Client)
    monkeypatch.setattr("builtins.input", lambda _: "secret-code")
    return state


@pytest.mark.asyncio
async def test_help_does_not_connect(monkeypatch, capsys):
    module = load_example()

    def fail(*_, **__):
        pytest.fail("--help attempted a connection")

    monkeypatch.setattr(module, "FnosOAuthAdapter", fail)
    with pytest.raises(SystemExit) as caught:
        await module.main(["--help"])
    assert caught.value.code == 0
    output = capsys.readouterr().out
    assert "--device-id" in output and "--allow-insecure-http" in output


@pytest.mark.parametrize("allow_http", [False, True])
@pytest.mark.asyncio
async def test_oauth_example_reports_only_summary_and_closes(monkeypatch, capsys, allow_http):
    module = load_example()
    state = configure(module, monkeypatch)
    endpoint = "http://nas.example:5666" if allow_http else "https://nas.example:5667"
    argv = [endpoint, "--device-id", "stable-device"]
    if allow_http:
        argv.append("--allow-insecure-http")
    assert await module.main(argv) == 0
    assert state["endpoint"] == endpoint
    assert state["options"] == {"device_id": "stable-device", "allow_insecure_http": allow_http}
    assert state["requests"] == [("user.info", {}, 10.0)]
    assert state["adapter_closed"] and state["client_closed"]
    output = capsys.readouterr().out
    assert '"oauth": "ok"' in output and '"api": "succ"' in output
    assert "https://nas.example/signin?code_challenge=public-challenge" in output
    assert all(secret not in output for secret in ("secret-code", "secret-verifier", "secret-access", "secret-refresh"))


@pytest.mark.parametrize("failure", ["exchange", "api", "business"])
@pytest.mark.asyncio
async def test_oauth_example_errors_close_resources_without_secrets(monkeypatch, capsys, failure):
    module = load_example()
    state = configure(module, monkeypatch, failure)
    assert await module.main(["https://nas.example:5667"]) == 1
    assert state["adapter_closed"]
    assert state["client_closed"] == (failure != "exchange")
    output = capsys.readouterr()
    combined = output.out + output.err
    assert all(secret not in combined for secret in ("secret-code", "secret-verifier", "secret-access", "secret-refresh"))
