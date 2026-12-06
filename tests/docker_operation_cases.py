"""Docker operation contracts from fnos-mock-server's captured fixtures."""

from fnos import DockerManager
from tests.query_contract import QueryCase


CONTAINER_ID = "0" * 64
IMAGE_REF = "example/app"

DOCKER_OPERATION_CASES = [
    QueryCase(
        "container-inspect", DockerManager, "inspect_container",
        "appcgi.dockermgr.containerInspect", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "container-top", DockerManager, "get_container_processes",
        "appcgi.dockermgr.containerTop", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "container-stats", DockerManager, "get_container_stats",
        "appcgi.dockermgr.containerStats", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "container-start", DockerManager, "start_container",
        "appcgi.dockermgr.containerStart", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "container-stop", DockerManager, "stop_container",
        "appcgi.dockermgr.containerStop", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "container-restart", DockerManager, "restart_container",
        "appcgi.dockermgr.containerRestart", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "container-kill", DockerManager, "kill_container",
        "appcgi.dockermgr.containerKill", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "container-remove", DockerManager, "remove_container",
        "appcgi.dockermgr.containerRemove", {"containerId": CONTAINER_ID},
        args=(CONTAINER_ID,),
    ),
    QueryCase(
        "image-pull", DockerManager, "pull_image",
        "appcgi.dockermgr.imagePull", {"fromImage": IMAGE_REF, "tag": "latest"},
        args=(IMAGE_REF,),
    ),
    QueryCase(
        "image-inspect", DockerManager, "inspect_image",
        "appcgi.dockermgr.imageInspect", {"imageId": IMAGE_REF},
        args=(IMAGE_REF,),
    ),
    QueryCase(
        "image-remove", DockerManager, "remove_image",
        "appcgi.dockermgr.imageRemove", {"imageId": IMAGE_REF},
        args=(IMAGE_REF,),
    ),
]
