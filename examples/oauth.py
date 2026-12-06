"""fnOS OAuth 授权与 HTTP 查询示例；凭据仅保存在本次进程中。"""

import argparse
import asyncio
import json
import sys

from fnos import FnosOAuthAdapter, FnosOAuthClient, User


async def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="fnOS OAuth HTTP 客户端示例")
    parser.add_argument("endpoint", help="NAS origin，例如 https://nas.example.com:5667")
    parser.add_argument("--device-id", help="复用已有 OAuth 会话的设备 ID")
    parser.add_argument("--allow-insecure-http", action="store_true", help="显式允许明文 HTTP 测试环境")
    args = parser.parse_args(argv)
    try:
        async with FnosOAuthAdapter(
            args.endpoint, device_id=args.device_id, allow_insecure_http=args.allow_insecure_http,
        ) as adapter:
            pending = await adapter.create_authorization_request()
            print(f"请在浏览器打开以下链接并完成授权：\n{pending.url}")
            code = input("请输入授权码: ")
            session = await adapter.exchange_code(code, pending)
            async with FnosOAuthClient(adapter, session) as client:
                response = await User(client).getInfo()
                if not isinstance(response, dict) or response.get("result") != "succ":
                    raise RuntimeError("user.info failed")
                print(json.dumps({"oauth": "ok", "api": "succ", "responseKeys": sorted(response)}))
        return 0
    except Exception:
        # Third-party errors may contain credentials: print a controlled summary.
        print("OAuth 授权或业务请求失败，请检查 endpoint、授权码及账号权限。", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
