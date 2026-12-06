#!/usr/bin/env python3
"""DockerManager 容器与镜像操作示例，每次执行一个指定操作并展示响应。"""

import argparse
import asyncio
import json
import math
import sys

from common import add_auth_arguments, connect_client, login_with_twofa
from fnos import DockerManager, FnosClient


OPERATIONS = {
    "inspect-container": ("inspect_container", 10.0),
    "container-processes": ("get_container_processes", 10.0),
    "container-stats": ("get_container_stats", 10.0),
    "start-container": ("start_container", 30.0),
    "stop-container": ("stop_container", 30.0),
    "restart-container": ("restart_container", 30.0),
    "kill-container": ("kill_container", 30.0),
    "remove-container": ("remove_container", 30.0),
    "pull-image": ("pull_image", 120.0),
    "inspect-image": ("inspect_image", 10.0),
    "remove-image": ("remove_image", 30.0),
}
REMOVE_OPERATIONS = {"remove-container", "remove-image"}


def positive_seconds(value):
    try:
        seconds = float(value)
    except ValueError:
        raise argparse.ArgumentTypeError("超时秒数必须是有限的正数") from None
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("超时秒数必须是有限的正数")
    return seconds


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="DockerManager 容器与镜像操作示例")
    add_auth_arguments(parser)
    parser.add_argument("operation", choices=OPERATIONS, help="本次要执行的一个操作")
    parser.add_argument("target", help="容器 ID，或镜像 ID/引用（pull-image 使用镜像名或 name:tag）")
    parser.add_argument("--force", action="store_true", help="强制删除，仅删除操作可用")
    parser.add_argument("--timeout", type=positive_seconds, help="请求超时秒数，默认查询 10、变更 30、拉取 120")
    args = parser.parse_args(argv)
    if args.force and args.operation not in REMOVE_OPERATIONS:
        parser.error("--force 仅用于 remove-container 或 remove-image")
    if not args.target.strip():
        parser.error("target 不能为空")
    return args


async def run(args):
    client = FnosClient()
    try:
        print("正在连接到服务器...")
        await connect_client(client, args)
        await login_with_twofa(client, args)
        print("登录成功")
        method, default_timeout = OPERATIONS[args.operation]
        kwargs = {"timeout": default_timeout if args.timeout is None else args.timeout}
        if args.operation in REMOVE_OPERATIONS:
            kwargs["force"] = args.force
        response = await getattr(DockerManager(client), method)(args.target, **kwargs)
        print(f"\n=== {args.operation} ===")
        print(json.dumps(response, ensure_ascii=True, indent=2))
        return 1 if isinstance(response, dict) and response.get("result") == "fail" else 0
    except Exception as error:
        print(f"发生错误: {error}")
        return 1
    finally:
        await client.close()
        print("\n连接已关闭")


if __name__ == "__main__":
    sys.exit(asyncio.run(run(parse_args())))
