# pyfnos

[![PyPI](https://img.shields.io/pypi/v/fnos)](https://pypi.org/project/fnos/)
[![GitHub](https://img.shields.io/github/license/Timandes/pyfnos)](https://github.com/Timandes/pyfnos)
[![DeepWiki](https://img.shields.io/badge/deepwiki-Timandes/pyfnos-blue)](https://deepwiki.com/Timandes/pyfnos)

飞牛fnOS的Python SDK。

*注意：这个SDK非官方提供。*

## 项目信息

- **源代码仓库**: [https://github.com/Timandes/pyfnos](https://github.com/Timandes/pyfnos)
- **问题追踪**: [GitHub Issues](https://github.com/Timandes/pyfnos/issues)

## 上手

```python
import asyncio
import argparse

def on_message_handler(message):
    """消息回调处理函数"""
    print(f"收到消息: {message}")


async def login_with_twofa(client, args):
    result = await client.login(args.user, args.password)
    if result.get("twofaRequired"):
        code = args.code or input("请输入 6 位两步验证码: ")
        result = await client.submit_twofa_code(code, trust_device=args.trust_device)
    elif result.get("twofaSetupRequired"):
        raise RuntimeError("该账号需要先绑定两步验证后才能继续登录")
    return result


async def main():
    # 解析命令行参数
    parser = argparse.ArgumentParser(description='Fnos客户端')
    parser.add_argument('--user', type=str, required=True, help='用户名')
    parser.add_argument('--password', type=str, required=True, help='密码')
    parser.add_argument('-e', '--endpoint', type=str, default='your-custom-endpoint.com:5666', help='服务器地址 (默认: your-custom-endpoint.com:5666)')
    parser.add_argument('--code', type=str, help='6位两步验证码；不提供时从终端读取')
    parser.add_argument('--trust-device', action='store_true', help='请求服务器信任当前设备')
    parser.add_argument('--use-ssl', action='store_true', help='使用 SSL/WSS 连接')
    parser.add_argument('--skip-ssl-verify', type=lambda x: x.lower() == 'true', default=True, help='跳过 SSL 证书验证 (默认: True)')

    args = parser.parse_args()

    client = FnosClient()

    # 设置消息回调
    client.on_message(on_message_handler)

    # 连接到服务器（必须指定endpoint）
    # 可选参数：use_ssl=True 使用 WSS 连接，skip_ssl_verify=False 验证证书
    await client.connect(args.endpoint, use_ssl=args.use_ssl, skip_ssl_verify=args.skip_ssl_verify)

    # 登录
    result = await login_with_twofa(client, args)
    print("登录结果:", result)

    # 发送请求
    await client.request_payload("user.info", {})
    print("已发送请求，等待响应...")
    # 等待一段时间以接收响应
    await asyncio.sleep(5)

    # 演示重连功能（手动方式）
    await client.close()  # 先关闭连接
    print("连接已关闭，尝试重连...")
    await client.connect(args.endpoint, use_ssl=args.use_ssl, skip_ssl_verify=args.skip_ssl_verify)  # 重新连接（现在会等待连接完成）
    result = await login_with_twofa(client, args)  # 重新登录
    print("重连登录结果:", result)

    # 关闭连接
    await client.close()

# 运行异步主函数
if __name__ == "__main__":
    asyncio.run(main())
```

## 两步验证登录

如果账号已开启两步验证，`login()` 会先返回挑战信息，而不是完整登录凭据：

```python
result = await client.login(user, password)

if result.get("twofaRequired"):
    result = await client.submit_twofa_code("123456", trust_device=False)

if result.get("twofaSetupRequired"):
    raise RuntimeError("该账号需要先绑定两步验证后才能继续登录")
```

只有最终响应中包含 `token` 和 `secret` 后，SDK 才会保存登录态并允许后续 API 请求。`trust_device=True` 会请求服务器信任当前设备，后续是否免验证码由 fnOS 服务端决定。

也可以直接运行两步验证示例：

```bash
uv run examples/twofa_login.py --user myuser --password mypassword -e my-server.com:5666
```

## OAuth HTTP 客户端

SDK 提供 `FnosOAuthAdapter` 和 `FnosOAuthClient`，支持浏览器 OAuth 授权后通过 HTTP
调用现有业务模块。此能力记录于 `Unreleased`，当前包版本仍为 `0.14.0`。

- `FnosOAuthAdapter` 使用 [Authlib](https://docs.authlib.org/en/stable/oauth2/client/http/index.html)
  完成 PKCE S256、换码和刷新，通过兼容钩子处理 fnOS 特有的 JSON 请求及 token 信封。
- `FnosOAuthClient` 使用 HTTPX2 与 Authlib Bearer 认证调用 `/ogh/ac/w`，提供业务请求、
  临期刷新、并发刷新合并和 HTTP 401 后最多一次刷新重试。
- `FnosRequestClient` 是 ABC 抽象基类；WebSocket `FnosClient` 与 HTTP
  `FnosOAuthClient` 均显式继承它。公共抽象方法只有
  `request_payload_with_response(req, payload, timeout=10.0)`，超时单位为秒。

完整交互示例见 [examples/oauth.py](examples/oauth.py)：

```bash
uv run python examples/oauth.py https://nas.example.com:5667

# 明文 HTTP 测试环境须显式允许
uv run python examples/oauth.py http://nas.example.com:5666 --allow-insecure-http

uv run python examples/oauth.py --help
```

程序显示授权链接，由用户在浏览器登录、确认授权，再将页面上的一次性授权码输入终端。
授权 URL 不包含 `redirect_uri`，授权码与对应的 PKCE verifier 在创建链接后的 5 分钟内使用。
示例调用 `User.getInfo()` 后只输出成功摘要与响应字段名，不输出 code、verifier 或 token。

```python
import asyncio
from fnos import FnosOAuthAdapter, FnosOAuthClient, User

async def main():
    async with FnosOAuthAdapter("https://nas.example.com:5667") as adapter:
        pending = await adapter.create_authorization_request()
        print(pending.url)
        session = await adapter.exchange_code(input("授权码: "), pending)
        async with FnosOAuthClient(adapter, session) as client:
            response = await User(client).getInfo()
            print(response.get("result"))

asyncio.run(main())
```

`FnosOAuthSession` 使用 `access_token`、`refresh_token` 和 Unix 秒时间戳 `expires_at`。
默认只保留内存会话；跨进程恢复时，调用方应安全保存会话并复用原 endpoint、`client_id`
和 `device_id`。设备 ID 可以从 `adapter.device_id` 读取，示例支持 `--device-id`。
默认 client ID 和 scopes 与 TS SDK 0.5.0 一致，也可通过 Adapter 参数自行配置。
`scopes` 须传列表或元组等字符串序列，例如 `scopes=["trim.user.all"]`，每项是完整的 scope；
不要传单个字符串。

如果需要持久保存刷新结果，构造 Client 时传入异步 `save_session` 回调，签名为
`async def save_session(session: FnosOAuthSession) -> None`。Client 在新凭据保存成功后
才更新 `client.session` 并发送业务请求；保存失败后，该实例后续请求将要求重新授权，
避免反复使用可能已轮换的旧 refresh token。SDK 不提供隐式文件存储，不读取其他 CLI 的凭据。

OAuth endpoint 仅接受 origin，默认要求 HTTPS 并验证 TLS 证书；HTTP 需要
`allow_insecure_http=True`。OAuth 和业务 HTTP 请求均不自动跟随重定向。
Client 与 Adapter 分别管理自己的 HTTP 资源，应各自关闭；推荐使用上面的嵌套异步上下文。

21 个业务类的 122 个方法均接受公共 Client 基类，方法参数保持原样。契约测试覆盖了
93 种请求组合、82 个端点通过 OAuth HTTP 发送时的 payload 和响应解包。
实际成功范围还取决于 token scopes、账号权限以及 fnOS OAuth 网关开放的端点；这些测试
不代表全部端点已经通过 Python 真机验证。

`connect()`、账号密码登录、两步验证、消息回调、心跳和重连仍由 WebSocket `FnosClient`
提供。`FnosOAuthAdapter` 是独立授权适配类，未纳入 Client 继承体系。本次 HTTP Client
只提供 CGI 网关请求，不提供原生应用 HTTP 路由、上传或多包聚合。

## 参考

| 类名 | 方法名 | 简介 |
| ---- | ---- | ---- |
| FnosClient | `__init__` | 初始化客户端，支持type参数（"main"、"timer"或"file"，默认为"main"） |
| FnosClient | `connect` | 连接到WebSocket服务器（必填参数：endpoint；可选参数：use_ssl、skip_ssl_verify） |
| FnosClient | `login` | 用户登录方法 |
| FnosClient | `submit_twofa_code` | 提交两步验证码完成登录 |
| FnosClient | `get_decrypted_secret` | 获取解密后的secret |
| FnosClient | `on_message` | 设置消息回调函数 |
| FnosClient | `request` | 发送请求 |
| FnosClient | `request_payload` | 以payload为主体发送请求 |
| FnosClient | `request_payload_with_response` | 以payload为主体发送请求并返回响应 |
| FnosClient | `reconnect` | 重新连接到服务器 |
| FnosClient | `close` | 关闭WebSocket连接 |
| Store | `__init__` | 初始化Store类 |
| Store | `general` | 请求存储通用信息（需要管理员权限，非管理员访问会返回4352错误） |
| Store | `calculate_space` | 计算存储空间信息（需要管理员权限，非管理员访问会返回4352错误） |
| Store | `list_disks` | 列出磁盘信息（支持no_hot_spare参数，需要管理员权限，非管理员访问会返回4352错误） |
| Store | `get_disk_smart` | 获取磁盘SMART信息（支持disk参数，需要管理员权限，非管理员访问会返回4352错误） |
| Store | `get_state` | 获取存储状态信息（支持name和uuid参数，需要管理员权限，非管理员访问会返回4352错误） |
| ResourceMonitor | `__init__` | 初始化ResourceMonitor类 |
| ResourceMonitor | `cpu` | 请求CPU资源监控信息 |
| ResourceMonitor | `gpu` | 请求GPU资源监控信息 |
| ResourceMonitor | `memory` | 请求内存资源监控信息 |
| ResourceMonitor | `disk` | 请求磁盘资源监控信息 |
| ResourceMonitor | `net` | 请求网络资源监控信息 |
| ResourceMonitor | `general` | 请求通用资源监控信息（支持指定监控项列表，默认为["storeSpeed","netSpeed","cpuBusy","memPercent"]） |
| SAC | `__init__` | 初始化SAC类 |
| SAC | `ups_status` | 请求UPS状态信息 |
| SystemInfo | `__init__` | 初始化SystemInfo类 |
| SystemInfo | `get_host_name` | 请求主机名信息 |
| SystemInfo | `get_trim_version` | 请求Trim版本信息 |
| SystemInfo | `get_machine_id` | 请求机器ID信息 |
| SystemInfo | `get_hardware_info` | 请求硬件信息 |
| SystemInfo | `get_uptime` | 请求系统运行时间信息 |
| User | `__init__` | 初始化User类 |
| User | `getInfo` | 获取用户信息 |
| User | `listUserGroups` | 请求用户和组列表信息 |
| User | `groupUsers` | 请求用户分组信息 |
| User | `isAdmin` | 检查当前用户是否为管理员 |
| Network | `__init__` | 初始化Network类 |
| Network | `list` | 列出网络信息（支持type参数，可选值为0和1） |
| Network | `detect` | 检测网络接口（支持ifName参数） |
| File | `list` | 列出指定目录下的文件和文件夹 |
| File | `mkdir` | 创建文件夹 |
| File | `remove` | 删除文件或文件夹 |
| File | `get_acl` | 获取文件的ACL（访问控制列表）信息 |
| DockerManager | `__init__` | 初始化DockerManager类 |
| DockerManager | `list_composes` | 获取Docker Compose项目列表 |
| DockerManager | `list_containers` | 获取容器列表（支持all参数，默认为True） |
| DockerManager | `stats` | 获取容器统计信息 |
| DockerManager | `get_system_settings` | 获取Docker系统设置 |
| DockerManager | `inspect_container(container_id)` | 查看容器详情 |
| DockerManager | `get_container_processes(container_id)` | 查看运行中容器的进程 |
| DockerManager | `get_container_stats(container_id)` | 查看单容器资源统计 |
| DockerManager | `start_container(container_id)` | 启动容器 |
| DockerManager | `stop_container(container_id)` | 停止容器 |
| DockerManager | `restart_container(container_id)` | 重启容器 |
| DockerManager | `kill_container(container_id)` | 强制终止容器 |
| DockerManager | `remove_container(container_id, force=False)` | 删除容器 |
| DockerManager | `pull_image(image_ref)` | 拉取镜像，未指定标签时使用 latest |
| DockerManager | `inspect_image(image_id)` | 按镜像 ID 或引用查看详情 |
| DockerManager | `remove_image(image_id, force=False)` | 按镜像 ID 或引用删除镜像 |
| EventLogger | `__init__` | 初始化EventLogger类 |
| EventLogger | `common_list` | 获取事件日志列表 |
| Share | `__init__` | 初始化Share类 |
| Share | `smb_opt` | 获取SMB共享配置信息 |
| Notify | `__init__` | 初始化Notify类 |
| Notify | `unread_total` | 获取未读通知总数 |
| IscsiManager | `__init__` | 初始化IscsiManager类 |
| IscsiManager | `get_config` | 获取 iSCSI 配置信息 |
| IscsiManager | `list_initiators` | 获取 Initiator 列表 |
| IscsiManager | `list_luns` | 获取 LUN 列表 |
| IscsiManager | `list_lun_usergroups` | 获取 LUN 用户组列表（支持lunName和wwn参数） |
| IscsiManager | `list_targets` | 获取 Target 列表 |

### 扩展只读查询 API

| 模块 | 方法 | 功能说明 |
| --- | --- | --- |
| DockerManager | `list_image_downloads` | 获取 Docker 镜像下载任务 |
| DockerManager | `list_images` | 获取 Docker 镜像列表 |
| DockerManager | `list_networks` | 获取 Docker 网络列表 |
| DockerManager | `list_registry_repositories(keyword="", page=1, page_size=20)` | 分页查询镜像仓库 |
| Network | `get_gateway` | 获取默认网关信息 |
| Network | `get_multi_gateway_status` | 获取多网关状态 |
| Network | `get_nic_performance_mode` | 获取网卡性能模式 |
| Network | `get_info` | 获取指定网卡详情 |
| Network | `get_ssh_status` | 获取 SSH 服务状态 |
| ResourceMonitor | `npu` | 获取 NPU 资源监控信息 |
| ResourceMonitor | `processes` | 获取进程资源监控信息 |
| ResourceMonitor | `service_processes` | 获取服务进程资源监控信息 |
| ResourceMonitor | `system_fan` | 获取系统风扇信息 |
| File | `list_app_directories` | 获取应用目录列表 |
| File | `list_favorites` | 获取收藏文件列表 |
| File | `list_directory_entries` | 获取目录视图条目 |
| File | `list_recent` | 获取最近文件列表 |
| File | `list_shared` | 获取当前用户共享列表 |
| File | `list_shared_by_others` | 获取其他用户共享列表 |
| File | `list_team_trash_bins` | 获取团队回收站列表 |
| File | `list_trash` | 获取个人回收站内容 |
| Store | `get_cache_device_state` | 获取缓存设备状态 |
| Store | `get_disk_idle_time` | 获取磁盘空闲时间配置 |
| Store | `get_disk_wakeup` | 获取磁盘唤醒配置 |
| Store | `get_removable_config` | 获取可移动设备配置 |
| Store | `list_cache_devices` | 获取缓存设备列表 |
| Store | `list_removable_devices` | 获取可移动设备列表 |
| User | `list_tokens` | 获取当前账号登录令牌列表 |
| User | `get_my_twofa_config` | 获取当前用户两步验证配置 |
| User | `get_global_twofa_config` | 获取系统级两步验证配置 |
| User | `get_user_twofa_config` | 获取指定用户两步验证配置 |
| User | `get_active_state` | 获取当前用户活跃状态 |
| User | `get_group_info` | 获取指定用户组详情 |
| User | `list_groups` | 获取用户组列表 |
| User | `list_login_devices` | 获取登录设备列表 |
| User | `get_preference` | 获取指定用户偏好 |
| Share | `dlna_options` | 获取 DLNA 服务配置 |
| Share | `dlna_share_options` | 获取 DLNA 共享配置 |
| Share | `ftp_options` | 获取 FTP 服务配置 |
| Share | `ftp_share_options` | 获取 FTP 共享配置 |
| Share | `nfs_options` | 获取 NFS 服务配置 |
| Share | `nfs_share_options` | 获取 NFS 共享配置 |
| Share | `smb_share_options` | 获取 SMB 共享配置 |
| Share | `webdav_options` | 获取 WebDAV 服务配置 |
| Share | `webdav_share_options` | 获取 WebDAV 共享配置 |
| Share | `get_link_defaults` | 获取分享链接默认配置 |
| Share | `get_default_link` | 获取默认分享链接 |
| Share | `list_links(is_admin=False, keyword="", page=1, page_size=100, sort_column="createdTime", sort_type="DESC")` | 分页查询分享链接 |
| Share | `get_link_permission` | 获取分享链接权限配置 |
| SAC | `get_email_config` | 获取邮件通知配置 |
| SAC | `list_email_providers` | 获取邮件服务商列表 |
| SystemInfo | `get_reserved_partition` | 获取系统保留分区信息 |
| BackupManager | `list_tasks` | 按方向获取备份任务 |
| DownloadCenter | `get_default_save_directory` | 获取默认下载保存目录 |
| DownloadCenter | `get_statistics` | 获取下载中心统计信息 |
| DownloadCenter | `query_tasks(state_filter=65535, init_flag=True)` | 按状态位掩码查询下载任务 |
| IPBlocker | `list_allowed_addresses` | 获取 IP 允许列表 |
| IPBlocker | `get_auto_block_rule` | 获取自动阻止规则 |
| IPBlocker | `list_denied_addresses` | 获取 IP 拒绝列表 |
| Security | `get_firewall` | 获取防火墙配置 |
| Security | `get_process_traffic` | 获取指定进程流量信息 |
| LicenseManager | `list(page=1, page_size=200)` | 分页获取软件许可列表 |
| SystemRestore | `get_info` | 获取系统恢复信息 |
| LiveUpdate | `get_status` | 获取在线更新状态 |
| MountManager | `list_mounts` | 获取挂载列表 |
| MountManager | `get_settings` | 获取挂载设置 |
| NetworkServer | `list_certificates` | 获取证书列表 |
| NetworkServer | `get_connection_config` | 获取连接配置 |
| NetworkServer | `get_connection_status` | 获取连接状态 |
| NetworkServer | `list_ddns_providers` | 获取 DDNS 服务商列表 |
| NetworkServer | `list_ddns_records(page=1, page_size=200)` | 分页获取 DDNS 记录 |

### 尚未封装的抓包端点

以下响应 fixture 尚无配套的脱敏请求 fixture，因此本版本不猜测其请求参数：

- `appcgi.license.soft.get`
- `appcgi.license.soft.ipc.get`
- `appcgi.mountmgr.task.list`
- `appcgi.sac.entry.v1.getEntryList`
- `appcgi.sac.entry.v1.getUserDesktop`
- `taskState.list`
- `util.getSI`

## 命令行参数

示例程序支持以下命令行参数：

- `--user`: 用户名（必填）
- `--password`: 密码（必填）
- `-e, --endpoint`: 服务器地址（可选，默认为 your-custom-endpoint.com:5666）
  - 支持协议前缀：`wss://host:port` 或 `ws://host:port`
- `--use-ssl`: 使用 SSL/WSS 连接（可选，默认不使用）
- `--skip-ssl-verify`: 跳过 SSL 证书验证（可选，默认为 True）

## 运行示例

可以使用 `uv` 工具来运行 `examples` 目录下的示例程序：

```bash
# 基本语法
uv run examples/<示例文件名>.py --user <用户名> --password <密码> [-e <服务器地址>] [--code <验证码>] [--trust-device]

# 示例：运行user.py示例
uv run examples/user.py --user myuser --password mypassword -e my-server.com:5666
```

### 新增查询示例

以下命令沿用统一的认证、SSL 和两步验证参数：

```bash
uv run examples/backup_manager.py --user myuser --password mypassword -e my-server.com:5666 --direction 0
uv run examples/download_center.py --user myuser --password mypassword -e my-server.com:5666 --state-filter 65535 --init-flag true
uv run examples/ip_blocker.py --user myuser --password mypassword -e my-server.com:5666
uv run examples/license_manager.py --user myuser --password mypassword -e my-server.com:5666 --page 1 --page-size 200
uv run examples/live_update.py --user myuser --password mypassword -e my-server.com:5666
uv run examples/mount_manager.py --user myuser --password mypassword -e my-server.com:5666
uv run examples/network_server.py --user myuser --password mypassword -e my-server.com:5666 --page 1 --page-size 200
uv run examples/security.py --user myuser --password mypassword -e my-server.com:5666
uv run examples/system_restore.py --user myuser --password mypassword -e my-server.com:5666
```

专用参数：

| 参数 | 使用示例 | 说明 |
| --- | --- | --- |
| `--direction` | `backup_manager.py` | 备份方向：`0` 为上传，`1` 为下载，默认 `0` |
| `--state-filter` | `download_center.py` | 下载任务状态位掩码，默认 `65535` |
| `--init-flag` | `download_center.py` | 是否初始化任务查询，取值 `true` 或 `false`，默认 `true` |
| `--page` | `license_manager.py`、`network_server.py` | 页码，默认 `1` |
| `--page-size` | `license_manager.py`、`network_server.py` | 每页数量，默认 `200` |

### 示例程序说明

下表列出了 `examples` 目录中各个示例程序的功能说明：

示例中的用户名密码登录已统一支持两步验证。账号需要验证码时，程序会提示输入；也可以通过 `--code 123456` 直接传入验证码。

| 文件名 | 功能说明 |
| ------ | -------- |
| `not_connected.py` | 演示如何捕获和处理NotConnectedError异常来判断是否需要重连 |
| `https_required_error.py` | 演示如何识别 fnOS 强制 HTTPS 重定向并提示调用方改用 WSS |
| `reconnect.py` | 演示如何使用FnosClient的自动重连功能 |
| `resource_monitor.py` | 演示 CPU、GPU、内存、磁盘、网络、NPU、进程、服务进程和风扇查询 |
| `resource_monitor_general.py` | 演示如何获取通用资源监控信息（支持指定监控项列表） |
| `sac.py` | 演示 UPS、邮件通知配置和邮件服务商查询 |
| `store.py` | 演示存储、缓存设备、可移动设备、休眠和唤醒配置查询 |
| `system_info.py` | 演示主机、版本、硬件、运行时间和保留分区查询 |
| `user.py` | 演示用户、用户组、令牌、登录设备、2FA 和用户偏好查询 |
| `twofa_login.py` | 演示如何处理两步验证登录流程 |
| `network.py` | 演示网卡、网关、多网关、性能模式和 SSH 状态查询 |
| `file.py` | 演示文件操作及应用目录、收藏、最近文件、共享和回收站查询 |
| `docker_manager.py` | 演示 Compose、容器、镜像、下载任务、网络和镜像仓库查询 |
| `docker_manager_operations.py` | 执行一个指定的 Docker 容器或镜像操作，并在终端展示响应 |
| `event_logger.py` | 演示EventLogger模块的功能（获取事件日志） |
| `share.py` | 演示 SMB/NFS/FTP/WebDAV/DLNA 配置及分享链接查询 |
| `notify.py` | 演示Notify模块的功能（获取未读通知数） |
| `iscsi_manager.py` | 演示IscsiManager模块的功能（获取iSCSI配置、Initiator、LUN、用户组、Target） |
| `backup_manager.py` | 演示备份任务查询 |
| `download_center.py` | 演示下载目录、统计和任务查询 |
| `ip_blocker.py` | 演示 IP 允许列表、拒绝列表和自动阻止规则查询 |
| `license_manager.py` | 演示软件许可列表查询 |
| `mount_manager.py` | 演示挂载列表和挂载设置查询 |
| `network_server.py` | 演示证书、连接状态和 DDNS 查询 |
| `security.py` | 演示防火墙和进程流量查询 |
| `system_restore.py` | 演示系统恢复信息查询 |
| `live_update.py` | 演示在线更新状态查询 |

### Docker 容器与镜像操作示例

新增的 11 个 Docker 操作接口依据 [PR #7](https://github.com/Timandes/pyfnos/pull/7) 的请求字段实现，已取得全部 11 个接口的真机成功请求/响应样本，并通过 mock-server 集成验证。接口原样返回现有请求层收到的首个响应；镜像拉取等长任务的首包可能只是进度或任务受理信息。

`pull_image()` 支持 `nginx`、`nginx:1.27`、`registry:5000/ns/app` 和 `registry:5000/ns/app:1.0`。默认标签为 `latest`，仓库端口会保留；当前仅支持名称和标签，`@digest` 格式会抛出 `ValueError`。查询默认超时 10 秒，容器变更和删除默认 30 秒，镜像拉取默认 120 秒；均可通过方法的 `timeout` 参数覆盖。两个删除方法仅在 `force=True` 时发送 `force` 字段。

操作示例每次执行一个明确指定的操作，沿用其他示例的连接、认证、两步验证、SSL 和关闭流程，直接在终端展示服务端响应：

```bash
# 查看容器详情
uv run examples/docker_manager_operations.py \
  --user myuser --password mypassword -e wss://my-server.com:5667 \
  inspect-container CONTAINER_ID

# 拉取带仓库端口的镜像
uv run examples/docker_manager_operations.py \
  --user myuser --password mypassword -e wss://my-server.com:5667 \
  pull-image registry:5000/ns/app:1.0 --timeout 120

# 指定一个要删除的容器；按需增加 --force
uv run examples/docker_manager_operations.py \
  --user myuser --password mypassword -e wss://my-server.com:5667 \
  remove-container CONTAINER_ID
```

| operation | Python 方法 | target |
| --- | --- | --- |
| `inspect-container` | `inspect_container` | 容器 ID |
| `container-processes` | `get_container_processes` | 容器 ID |
| `container-stats` | `get_container_stats` | 容器 ID |
| `start-container` | `start_container` | 容器 ID |
| `stop-container` | `stop_container` | 容器 ID |
| `restart-container` | `restart_container` | 容器 ID |
| `kill-container` | `kill_container` | 容器 ID |
| `remove-container` | `remove_container` | 容器 ID |
| `pull-image` | `pull_image` | 镜像名称或 name:tag |
| `inspect-image` | `inspect_image` | 镜像 ID 或引用 |
| `remove-image` | `remove_image` | 镜像 ID 或引用 |

`--force` 仅适用于两个删除操作。脚本执行所选的实际操作，启停和删除验证请使用专门的测试容器或镜像。

示例执行结束后关闭连接，业务失败响应和连接异常返回退出码 1。`get_container_stats()` 的当前真机样本仅返回成功信封，没有统计字段；方法按服务端实际响应原样返回。

### Docker 操作的 mock-server 测试

`tests/test_dockermgr_operations_integration.py` 使用真实 `FnosClient` 的 WebSocket 连接逐项调用 11 个操作，将实际请求和完整响应与 mock-server 的已采集 fixtures 比较，仅替换每次生成的 `reqid`。覆盖对象、字符串、列表，以及 `containerStats` 不带 `rsp` 的成功信封。

CI 固定使用 [fnos-mock-server 提交 aa9f3c2](https://github.com/Timandes/fnos-mock-server/commit/aa9f3c2359b258239e1ff2db3f313475a47bc580)。在该仓库根目录启动服务：

```bash
FNOS_MOCK_TWOFA_USERS=twofauser uv run --python 3.11 python -m server.main --host 127.0.0.1 --port 5666
```

然后在 pyfnos 仓库或 worktree 根目录运行：

```bash
uv run pytest tests/test_dockermgr_operations_integration.py tests/test_query_fixture_parity.py -m integration -v
uv run pytest
```

fixtures 默认从相邻的 `fnos-mock-server` 仓库查找，支持项目内 worktree。仓库位于其他位置时，可设置 `FNOS_MOCK_SERVER_ROOT` 指向其根目录。请求一致性检查覆盖原有 82 个只读查询案例和新增 11 个 Docker 操作案例，共 93 个案例、82 个端点。`force=True` 等尚无对应真机 fixture 的额外参数变体由单元测试验证。

### SSL/WSS 连接示例

如果服务器使用 HTTPS/WSS 协议，可以通过以下方式连接：

```bash
# 方式1：使用 wss:// 前缀
uv run examples/user.py --user myuser --password mypassword -e wss://my-server.com:5667

# 方式2：使用 --use-ssl 参数
uv run examples/user.py --user myuser --password mypassword -e my-server.com:5667 --use-ssl

# 禁用证书验证跳过（验证服务器证书）
uv run examples/user.py --user myuser --password mypassword -e wss://my-server.com:5667 --skip-ssl-verify false
```

当 fnOS 开启“强制 HTTPS”而调用方仍连接 HTTP/WS 端点时，SDK 会抛出 `HTTPSRequiredError`，但不会自动重试：

```python
from fnos import HTTPSRequiredError

try:
    await client.connect("my-server.com:5666")
except HTTPSRequiredError as error:
    print(f"请改用 WSS，服务端重定向到：{error.redirect_uri}")
```

调用方可以根据自身配置改用 `wss://` endpoint，或再次调用 `connect(..., use_ssl=True)`。

不同于上述认证示例，本诊断脚本只接受 endpoint；它只检测并展示异常，不会自动重试：

```bash
uv run python examples/https_required_error.py -e nas-10.timandes.net:5666
```
