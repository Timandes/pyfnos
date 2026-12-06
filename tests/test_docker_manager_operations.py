import pytest

from fnos import DockerManager
from tests.query_contract import RecordingClient


# These request contracts come from PR #7, not real-device response fixtures.
OPERATIONS = [
    ("inspect_container", "containerInspect", "containerId", 10.0),
    ("get_container_processes", "containerTop", "containerId", 10.0),
    ("get_container_stats", "containerStats", "containerId", 10.0),
    ("start_container", "containerStart", "containerId", 30.0),
    ("stop_container", "containerStop", "containerId", 30.0),
    ("restart_container", "containerRestart", "containerId", 30.0),
    ("kill_container", "containerKill", "containerId", 30.0),
    ("remove_container", "containerRemove", "containerId", 30.0),
    ("inspect_image", "imageInspect", "imageId", 10.0),
    ("remove_image", "imageRemove", "imageId", 30.0),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "selector", "field", "default_timeout"), OPERATIONS)
@pytest.mark.parametrize("timeout", [None, 2.5])
async def test_operations_send_pr_request_and_return_unmodified_response(
    method, selector, field, default_timeout, timeout
):
    client = RecordingClient()
    manager = DockerManager(client)
    kwargs = {} if timeout is None else {"timeout": timeout}

    result = await getattr(manager, method)("target-id", **kwargs)

    assert client.calls == [
        (
            f"appcgi.dockermgr.{selector}",
            {field: "target-id"},
            default_timeout if timeout is None else timeout,
        )
    ]
    assert result is client.response


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "selector", "field"),
    [
        ("remove_container", "containerRemove", "containerId"),
        ("remove_image", "imageRemove", "imageId"),
    ],
)
@pytest.mark.parametrize("force", [False, True])
async def test_remove_sends_force_only_when_explicitly_enabled(method, selector, field, force):
    client = RecordingClient()

    await getattr(DockerManager(client), method)("target-id", force=force)

    expected = {field: "target-id"}
    if force:
        expected["force"] = True
    assert client.calls == [(f"appcgi.dockermgr.{selector}", expected, 30.0)]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        ("nginx", {"fromImage": "nginx", "tag": "latest"}),
        ("nginx:1.27", {"fromImage": "nginx", "tag": "1.27"}),
        ("registry:5000/ns/app", {"fromImage": "registry:5000/ns/app", "tag": "latest"}),
        ("registry:5000/ns/app:1.0", {"fromImage": "registry:5000/ns/app", "tag": "1.0"}),
        ("[::1]:5000/ns/app", {"fromImage": "[::1]:5000/ns/app", "tag": "latest"}),
    ],
)
@pytest.mark.parametrize("timeout", [None, 45.0])
async def test_pull_image_preserves_registry_port_and_defaults_tag(reference, expected, timeout):
    client = RecordingClient()
    kwargs = {} if timeout is None else {"timeout": timeout}

    result = await DockerManager(client).pull_image(reference, **kwargs)

    assert client.calls == [
        ("appcgi.dockermgr.imagePull", expected, 120.0 if timeout is None else timeout)
    ]
    assert result is client.response


@pytest.mark.asyncio
@pytest.mark.parametrize("method", [entry[0] for entry in OPERATIONS] + ["pull_image"])
@pytest.mark.parametrize("value", ["", "   "])
async def test_empty_target_is_rejected_before_sending(method, value):
    client = RecordingClient()

    with pytest.raises(ValueError):
        await getattr(DockerManager(client), method)(value)

    assert client.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reference", ["nginx:", ":latest", "nginx@sha256:abcd"])
async def test_pull_image_rejects_empty_parts_and_unverified_digest_format(reference):
    client = RecordingClient()

    with pytest.raises(ValueError):
        await DockerManager(client).pull_image(reference)

    assert client.calls == []
