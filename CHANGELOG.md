# Changelog

本文档记录 pyfnos 的所有重要更改。

格式基于 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.0.0/)，
并且遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [Unreleased]

### Added
- 新增 `FnosOAuthAdapter`，通过 Authlib 和 fnOS 兼容钩子处理 PKCE、授权码换取 token 及刷新
- 新增 `FnosOAuthClient`，使用 HTTPX2 和 Authlib Bearer 认证调用 `/ogh/ac/w`，支持临期刷新、并发刷新合并、401 单次重试、响应解包及保存刷新会话后再使用新凭据
- 新增 `FnosRequestClient` ABC，WebSocket `FnosClient` 和 OAuth HTTP Client 显式继承统一的异步业务请求接口，21 个业务类兼容两种传输
- 新增 `examples/oauth.py`，演示浏览器授权、终端换码和 `user.info` 查询；新增 93 个既有请求案例的 OAuth 兼容验证

## [0.14.0] - 2026-12-06

### Added
- 新增 Docker 容器详情、进程、单容器统计、启停、重启、强制终止、删除，以及镜像拉取、详情、删除，共 11 个 `DockerManager` 接口；感谢 [@ilwk](https://github.com/ilwk) 在 [PR #7](https://github.com/Timandes/pyfnos/pull/7) 中贡献原始实现与请求格式，已取得真机请求/响应样本并通过 mock-server 集成验证
- 新增 `examples/docker_manager_operations.py` 容器与镜像操作示例，支持逐项执行新增的 11 个接口并在终端展示响应
- 新增 11 个 Docker 操作的 mock-server 集成测试，逐字段核对实际请求与完整响应；全部请求 fixtures 一致性覆盖扩展至 93 个案例、82 个端点，CI 固定使用包含新 fixtures 的 mock-server 提交
- 新增 `HTTPSRequiredError`，用于识别 fnOS 强制 HTTPS 导致的 WS→HTTPS 重定向并提示调用方改用 WSS
- 新增 `examples/https_required_error.py` 强制 HTTPS 诊断示例
- 新增 71 个基于 fnos-mock-server 请求/响应 fixtures 验证的只读查询接口
- 新增 `BackupManager`、`DownloadCenter`、`IPBlocker`、`LicenseManager`、`MountManager`、`NetworkServer`、`Security`、`SystemRestore` 和 `LiveUpdate`
- 扩展 Docker、网络、资源监控、文件、存储、用户、共享、SAC 和系统信息查询能力
- 新增 9 个领域示例程序，并扩展 9 个现有示例程序
- 新增 82 个请求案例的单元契约验证和 71 个端点的 mock-server 集成覆盖
- 新增 `tools/list_disk_temperatures.py` 磁盘温度诊断工具：通过 `Store.list_disks()` 枚举磁盘，优先使用 `ResourceMonitor.disk()` 温度，并在温度缺失或为 0 时回退 SMART 和 NVMe SMART

### Changed
- 磁盘温度诊断工具支持 WSS、两步验证和信任设备参数，并按连接、登录、磁盘枚举阶段展示错误详情；`--debug` 可输出已脱敏的 traceback

### Fixed
- 磁盘温度查询的单盘失败不再中断其他磁盘的采集，温度回退失败时保留具体原因
- 磁盘温度诊断输出对密码、验证码、token 和 secret 等敏感信息进行脱敏

## [0.13.0] - 2026-06-20

### Added
- `FnosClient.login()` 支持识别登录阶段的两步验证挑战
  - 已绑定两步验证时返回 `twofaRequired=True`
  - 强制启用但尚未绑定时返回 `twofaSetupRequired=True`
- 新增 `FnosClient.submit_twofa_code(code, trust_device=False, timeout=10.0)`，用于提交6位验证码完成登录
- 新增 `examples/twofa_login.py`，演示两步验证登录流程
- `examples` 目录下的用户名密码登录示例统一支持两步验证验证码提交
- 新增基于 `fnos-mock-server` 的两步验证登录集成测试

### Changed
- 最终登录成功判断不再依赖 `longToken` 字段，兼容只返回 `token` 和 `secret` 的响应
- README 增加两步验证登录说明和示例入口

## [0.12.0] - 2026-04-04

### Added
- 新增 `IscsiManager` 类，支持管理 iSCSI 配置和资源
  - `get_config()`: 获取 iSCSI 配置信息
  - `list_initiators()`: 获取 Initiator 列表
  - `list_luns()`: 获取 LUN 列表
  - `list_lun_usergroups(lun_name, wwn)`: 获取 LUN 用户组列表
  - `list_targets()`: 获取 Target 列表
- `FnosClient.connect()` 新增 SSL/WSS 连接支持
  - `use_ssl` 参数：是否使用 WSS 协议连接（默认 False）
  - `skip_ssl_verify` 参数：是否跳过 SSL 证书验证（默认 True，便于自签名证书场景）
  - 支持 endpoint 带协议前缀（`wss://` 或 `ws://`），前缀优先于 `use_ssl` 参数

## [0.11.0] - 2026-02-15

### Added
- 新增 `DockerManager` 类，支持管理 Docker 容器和项目
  - `list_composes()`: 获取 Docker Compose 项目列表
  - `list_containers(all=True)`: 获取容器列表
  - `stats()`: 获取容器统计信息
  - `get_system_settings()`: 获取 Docker 系统设置
- 新增 `EventLogger` 类，支持获取事件日志
  - `common_list()`: 获取事件日志列表
- 新增 `Share` 类，支持获取共享配置信息
  - `smb_opt()`: 获取 SMB 共享配置信息
- 新增 `Notify` 类，支持获取通知信息
  - `unread_total()`: 获取未读通知总数
- 扩展 `File` 类，新增方法
  - `get_acl(files)`: 获取文件的 ACL（访问控制列表）信息
- 扩展 `Store` 类，新增方法
  - `get_user_storage(space_info, stor_info, quota_info)`: 获取用户存储信息

## [0.10.1] - 2026-01-31

### Fixed
- 修复了消息处理逻辑中的问题，确保 getHostName 响应优先传递给 pending_requests 中对应的 future，避免响应被错误消费导致请求超时
