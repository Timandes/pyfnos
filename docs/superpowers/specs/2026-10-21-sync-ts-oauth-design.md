# 同步 TypeScript SDK 0.5.0 OAuth 能力

日期：2026-10-21

更新日期：2026-12-06

状态：2026-12-06 已按用户确认的 ABC 设计完成实施；完整自动验证和独立代码审查完成，审查发现已修复。未执行真实 NAS 授权验证。

## 目标与基线

用户要求分析 `fnos-ts-client` 的最新修改并同步到 pyfnos，进一步明确：OAuth 授权采用“通用 OAuth 包 + fnOS 兼容类”，HTTP 通信由新的 Client 承担。

公共 Client 使用 `abc.ABC` 定义抽象基类，WebSocket 和 OAuth HTTP Client 分别显式继承它。沿用已有名称：公共基类为 `FnosRequestClient`，WebSocket 派生类为 `FnosClient`，OAuth HTTP 派生类为 `FnosOAuthClient`。

来源固定为 `/Users/timandes/Projects/fnos/fnos-ts-client` 的 `main` 提交 `b7b51eae513700f7ecbbb9dad16ab3c2bd39c966`（0.5.0）；pyfnos 基线为 `11d5b9e9042fce948d5bd87b9da6111013661ce8`。两个项目均有 21 个业务类、111 个业务方法，CGI 端点集合已对齐；需要同步的是 OAuth、HTTP 传输、共享请求接口、示例与说明。

来源项目的 `feature/oauth-foundation` 只有尚未合并的设计，不纳入本次范围。提交 PR 前已将 `main` 的 `d876fbc` 同步到功能分支，保留已发布的 `0.14.0` 版本及其 Docker 操作；OAuth 变更记录放入 `Unreleased`，不发布新版本。

## 方案与职责

选择 Authlib 通用 OAuth 客户端配合 fnOS 兼容适配类，再增加独立的业务 HTTP Client。Authlib 实际负责 PKCE、OAuth 授权请求生成、换码/刷新调用和 Bearer 认证；适配类负责 fnOS 与标准 OAuth 的差异。

不选择将 OAuth 状态加入现有 WebSocket Client：两种传输没有共同的连接和心跳生命周期。也不选择只调用通用包的随机字符串工具、其余流程全部自行实现：这不符合用户要求的通用 OAuth 包与兼容类分工。

组件边界：

- `fnos/oauth_adapter.py`：`FnosOAuthAdapter`、会话与待授权数据类型、默认 client ID 和 scopes，封装 Authlib 的 fnOS 兼容配置。
- `fnos/oauth_client.py`：`FnosOAuthClient(FnosRequestClient)`，实现业务请求、超时、响应解包、刷新合并和会话保存协调。
- `fnos/request_client.py`：`FnosRequestClient(ABC)`，以 `@abstractmethod` 声明业务模块已经使用的异步 `request_payload_with_response()`。
- `fnos/client.py`：现有客户端改为 `FnosClient(FnosRequestClient)`，保留 WebSocket 职责及既有公开调用方式。
- 21 个业务类将客户端类型注解改为 `FnosRequestClient`，既有方法和 payload 保持兼容。

依赖选择 `Authlib>=1.9.1,<2.0` 和 `httpx2>=2.15.1,<3.0`，保留 Python `>=3.11`。Authlib 当前异步集成以 HTTPX2 为后端，使用其正式支持的后端，避免依赖已弃用的 HTTPX 回退。具体解析结果进入 `uv.lock`。

## OAuth 兼容层

`FnosOAuthAdapter` 使用 `authlib.integrations.httpx_client.AsyncOAuth2Client`，通过公开扩展点适配协议，不修改第三方源码，不覆盖其私有网络方法。

1. 使用 Authlib 的 verifier 生成与 PKCE S256 支持，先生成标准授权 URL，再由适配类规范为源 SDK 的 `/signin` 参数集合。保留 `client_id`、`scope`、`code_challenge`、`code_challenge_method` 和 device 字段，移除源 SDK 不使用的 `response_type`、`state`、`redirect_uri`，空格使用 `%20`。
2. 换码调用 Authlib 的 `fetch_token()`；通过 `register_client_auth_method()` 注册 fnOS JSON 请求适配，将标准参数转为 fnOS 接受的字段，不发送标准 `grant_type` 或客户端 secret。
3. 刷新调用 Authlib 的 `refresh_token()`，使用相同的公开请求适配入口。
4. 使用 `access_token_response` 和 `refresh_token_response` compliance hooks 验证 HTTP 状态、解开 fnOS 信封并补齐标准 token 字段，交回 Authlib 解析。缺少 `token_type` 时补默认 Bearer；显式提供时必须大小写不敏感地等于 Bearer。无效响应不把正文、code、verifier 或 token 放入异常消息。
5. 业务请求通过 Authlib 的 `OAuth2Auth` 附加 Bearer 凭据。业务 Client 使用每次请求的会话快照，避免 Authlib 的隐式自动刷新越过保存回调。

固定协议值与来源一致：

- client ID：`YJNMPJUGA9`。
- scopes：`trim.user.all`、`trim.file.read`、`trim.file.write`、`trim.download.all`、`trim.appcenter.all`、`trim.photo.all`、`trim.baidu_netdisk.all`、`trim.system.all`、`trim.log.all`、`trim.storage.all`、`trim.docker.all`。
- 换码：POST `/oauthapi/third-part/token`，JSON 恰好包含 `client_id`、`code`、`code_verifier`、`device_id`、`device_name`、`device_model`、`device_os`。
- 刷新：POST `/oauthapi/refresh`，JSON 恰好包含 `client_id`、`device_id`、`refresh_token`。
- 授权 pending 有效期 300 秒，空白授权码和过期 pending 在发送请求之前拒绝。
- token 信封为 `{code, msg, data}`；只接受成功 HTTP 状态和包含有效 token 的 `data`，若返回非零 `code` 则拒绝。首次换码必须返回 refresh token；刷新响应未提供 refresh token 时保留旧值。
- `expires_at` 兼容 Unix 秒与毫秒，缺少时用 `expires_in` 计算；结果必须是有限且晚于当前时间的秒时间戳。

适配类构造参数包含 `endpoint`，以及可选的 `device_id`、`device_name`、`device_model`、`device_os`、`client_id`、`scopes`、`allow_insecure_http` 和测试 transport。设备 ID 默认随机生成，设备名默认 `pyfnos`、型号默认 `CLI`，操作系统映射与源 SDK 一致。

`scopes` 接受列表或元组等序列，每项为完整、非空且不含空白的 scope 字符串；单个字符串和非法元素在创建授权请求前拒绝。

endpoint 只接受完整 HTTPS origin；不能有账号密码、业务路径、query 或 fragment。HTTP 必须显式设置 `allow_insecure_http=True`。token 与业务请求均禁止自动跟随重定向，TLS 默认验证。

## 公共 API

Python 公共名称遵循项目已有的 snake_case 风格，类型命名保持与源 SDK 一致：

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

class FnosRequestClient(ABC):
    @abstractmethod
    async def request_payload_with_response(
        self, req: str, payload: dict, timeout: float = 10.0
    ) -> Any:
        ...

class FnosClient(FnosRequestClient):
    async def request_payload_with_response(
        self, req: str, payload: dict, timeout: float = 10.0
    ) -> Any:
        ...

@dataclass(frozen=True)
class FnosOAuthSession:
    access_token: str
    refresh_token: str
    expires_at: int  # Unix 秒

@dataclass(frozen=True)
class FnosPendingAuthorization:
    url: str
    code_verifier: str
    expires_at: float  # Unix 秒，创建时起 300 秒

class FnosOAuthAdapter:
    async def create_authorization_request(self) -> FnosPendingAuthorization: ...
    async def exchange_code(self, code: str, pending: FnosPendingAuthorization) -> FnosOAuthSession: ...
    async def refresh(self, session: FnosOAuthSession) -> FnosOAuthSession: ...
    async def close(self) -> None: ...

class FnosOAuthClient(FnosRequestClient):
    def __init__(self, adapter, session, *, save_session=None, transport=None): ...
    @property
    def session(self) -> FnosOAuthSession: ...
    async def request_payload_with_response(self, req: str, payload: dict, timeout: float = 10.0) -> Any: ...
    async def close(self) -> None: ...
```

会话与 pending 的敏感字段不进入默认 repr。OAuth Adapter 和 OAuth Client 均支持异步上下文管理；Client 只关闭自身持有的 HTTP 资源，Adapter 单独管理授权 HTTP 资源。测试 transport 由各自的 HTTP 客户端接收；它是可注入的 HTTPX2 transport，不改变生产协议行为。

`save_session` 为可选异步回调，签名 `async (session: FnosOAuthSession) -> None`。默认只保存内存会话。跨进程恢复时调用方必须同时复用 endpoint、client ID 和 device ID；SDK 不隐式读取已有 CLI 凭据。

公共抽象方法保留 `req: str`、`payload: dict`、`timeout: float = 10.0`，返回类型为 `Any`，允许 JSON 对象或数组。`FnosRequestClient` 本身及未实现抽象方法的派生类均不能实例化；`FnosClient` 与 `FnosOAuthClient` 必须显式继承基类并实现该方法，不通过虚拟子类注册代替继承。

基类只依赖标准库 `abc` 和 `typing`，不保存连接、token 或心跳状态，也不导入两个派生类，以避免循环依赖。`connect()`、登录、心跳、重连和 `close()` 等生命周期方法仍由各自的具体类管理，不加入公共抽象方法。`FnosOAuthAdapter` 保持独立的授权适配类。

ABC 的运行时约束只负责阻止未完成抽象实现的类实例化，不自动检查方法参数或返回值类型。业务模块接受 `FnosRequestClient` 类型，构造时不额外添加 `isinstance()` 强制检查；契约测试中的 `RecordingClient` 也显式继承基类并实现请求方法。

## 业务 HTTP Client 行为

1. 验证非空 req、dict payload、有限正数 timeout；所有超时参数单位为秒。
2. 复制 payload，覆盖 `req` 和 `reqid`，不修改调用方对象；reqid 使用毫秒时间戳与 12 位随机十六进制后缀，长度小于 28。
3. POST `/ogh/ac/w`，JSON 请求，使用 Authlib Bearer 认证；一元素数组解包，空数组和多元素数组保留原样。
4. access token 在 60 秒内过期时先刷新。同一实例的并发刷新复用同一个进行中的任务；单个等待方取消不能取消其他请求共享的刷新。
5. CGI 返回 HTTP 401 时最多刷新并重试一次。若另一个并发请求已经更新了本次发送的 access token，直接使用新 token 重试，避免重复刷新。两次发送复用同一 reqid。
6. 获取刷新结果后先等待 `save_session` 成功，再发布新会话、使用新 token。保存失败后标记该实例需要重新授权，后续请求直接失败，不继续使用或重复刷新旧 token。
7. 非 2xx、非法 JSON、超时和 OAuth 协议错误使用包含操作与 HTTP 状态的异常，不输出响应正文。CGI 业务失败信封原样返回，由既有调用方判断。
8. 默认请求超时 10 秒；timeout 覆盖一次 CGI HTTP 请求及其响应体读取。两次尝试可各使用完整 timeout，授权换码与刷新也设置有限的默认 10 秒网络超时。用户取消应传播，且不被误包装成服务端错误。

## 同步范围与文档

同步包导出、README、`CHANGELOG.md` 的 `Unreleased` 和 `examples/oauth.py`。示例显示授权链接，用户在浏览器授权后通过终端输入一次性 code，换码后调用 `User.getInfo()`，只输出成功摘要与响应字段名，并关闭资源。示例支持 endpoint、`--device-id`、`--allow-insecure-http` 和 `--help`。

README 说明 21 个业务类可接收两种 Client，但网关端点仍取决于 scope、账号权限和 fnOS 版本。来源 SDK 的 `user.info` 真机结果不能当作本次 Python 实现的真机验证。

本次不增加 `/ogh/ac/h/*`、multipart、上传、多包聚合、持久 session store、跨进程刷新锁、设备安全访问码或 Connect relay 支持。这些是来源项目未合入主线的后续工作。

## 验证与验收

- 公共 ABC：验证 `FnosRequestClient` 不能实例化，遗漏请求方法的派生类不能实例化，完整实现可正常实例化和 await 请求；验证 WebSocket 与 OAuth HTTP Client 均为可实例化的显式派生类，WebSocket 原有请求行为保持兼容。
- OAuth Adapter：验证 PKCE challenge 与 verifier 对应、授权 URL 精确字段、JSON 换码和刷新字段、refresh token 不轮换、秒/毫秒过期时间、非法信封/JSON/状态、过期 pending 和 endpoint 限制。
- 库使用契约：通过公开入口验证 Authlib 的授权 URL、`fetch_token()`、`refresh_token()`、兼容 hooks 和 Bearer 认证均参与实际流程，避免通用包退化为未使用的依赖。
- HTTP Client：验证 reqid、payload 不变、单/多元素数组、业务失败信封、临期刷新、并发刷新、401 一次重试、保存顺序/失败、取消、超时与禁止重定向。
- 业务兼容：提交 PR 时复用当前 93 个请求案例（82 个端点），包括原有 82 个查询案例与 main 新增的 11 个 Docker 操作，逐项验证经 OAuth HTTP 发送时的 selector、payload、秒单位 timeout 和响应行为；既有 WebSocket 契约测试继续通过。
- 示例与打包：`--help` 不连接，敏感信息不输出，README 与实际 API 一致，wheel 包含新增模块；版本号保持 `0.14.0`。
- 回归：非集成测试和可用的 mock-server 集成测试；模拟验证与真机验证分别记录。

已确认基线命令 `.venv/bin/python -m pytest -m 'not integration' -q`：255 passed、52 deselected。沙箱内有一个本地临时服务器监听权限错误，获得执行权限后完整重跑通过，未修改测试或生产代码。

初次实施验收（2026-12-06，原 0.13.0 基线）：完整回归 488 passed，wheel 构建与从 wheel 直接导入验证通过，版本仍为 `0.13.0`。本地模拟服务用于 WebSocket 回归，OAuth 使用真实 Authlib/HTTPX2 与 MockTransport 验证；请求 fixture 从本项目 CI 固定的 mock 提交 `d9592a05a8e07082b954921acfae3a9a915f3c01` 提取，避免兄弟项目新增案例改变原 82 案例基线。独立审查后补充 token 类型、scope 配置、空 URL 分隔符的回归用例并修复，均先复现失败再验证通过。

提交 PR 前验收（2026-12-06）：在功能分支同步最新 main（0.14.0）后，保留其全部 Docker 操作，将 OAuth 契约覆盖扩展到 93 个案例。完整回归 589 passed，0.14.0 wheel 构建及直接导入验证通过。当前 CI 固定 mock 提交为 `aa9f3c2359b258239e1ff2db3f313475a47bc580`，测试使用 main 新增的 fixture 路径定位方式，不再需要旧快照覆盖。

## 依据

- TypeScript 来源：`src/oauth_adapter.ts`、`src/oauth_client.ts`、`src/request_client.ts`、OAuth 单元测试、0.5.0 README 与 changelog，固定在上述 main 提交。
- [Authlib OAuth 客户端与兼容钩子](https://docs.authlib.org/en/stable/oauth2/client/http/index.html)。
- [Authlib 异步 OAuth 客户端](https://docs.authlib.org/en/stable/oauth2/client/http/httpx.html)。
- [Authlib 1.8.0 后端迁移与 1.9.1 变更](https://docs.authlib.org/en/stable/upgrades/changelog.html)。
- [HTTPX2 项目与发布信息](https://pypi.org/project/httpx2/)。
- LLMKB：`records/fnos-sdk-trim-cli-comparison-20261018.md` 及其 `reference-0.5.0/oauth.md`，用于核对既有能力及后续范围边界，不将 CLI 的未移植能力计入本次交付。
