# fnOS OAuth 同步 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Updated:** 2026-12-06，已完成全部任务、独立审查及修复，完整回归 488 passed；wheel 验证通过，分支保持独立，未发布或进行真机授权。

**Goal:** 将 TypeScript SDK main 0.5.0 的 OAuth 能力移植到 pyfnos，通过 Authlib 与 fnOS 兼容类完成授权，由独立 Client 完成 HTTP 业务通信。

**Architecture:** `FnosOAuthAdapter` 通过 Authlib 的公开请求认证扩展和响应兼容 hooks 处理 fnOS 协议差异。公共抽象基类为 `FnosRequestClient(ABC)`，WebSocket `FnosClient` 与 OAuth HTTP `FnosOAuthClient` 分别显式继承。OAuth Client 使用 HTTPX2 与 Authlib Bearer 认证，负责 CGI 请求、刷新协调和会话保存；21 个业务类依赖公共基类，继续复用已有方法和 payload。

**Tech Stack:** Python >=3.11、Authlib >=1.9.1,<2.0、HTTPX2 >=2.15.1,<3.0、pytest、pytest-asyncio、uv。

**Spec:** `docs/superpowers/specs/2026-10-21-sync-ts-oauth-design.md`

## Global Constraints

- 工作树：`/Users/timandes/Projects/fnos/pyfnos/.worktrees/fnos-oauth`，分支：`feature/fnos-oauth`；原目录保持 `main`，不在其他工作树修改文件。
- 来源固定为 TypeScript `b7b51eae513700f7ecbbb9dad16ab3c2bd39c966`；不纳入 `feature/oauth-foundation` 的未实现设计。
- 依赖选择 `Authlib>=1.9.1,<2.0` 和 `httpx2>=2.15.1,<3.0`，保留 Python `>=3.11`。
- 保留 pyfnos 的 `0.13.0` 版本，变更记录放入 `Unreleased`，不发布版本。
- Python 公共名称遵循项目已有的 snake_case 风格，类型命名保持与源 SDK 一致。
- 公共 Client 使用 `abc.ABC` 与 `@abstractmethod`，唯一抽象方法为异步 `request_payload_with_response(self, req: str, payload: dict, timeout: float = 10.0) -> Any`。
- `FnosClient(FnosRequestClient)` 和 `FnosOAuthClient(FnosRequestClient)` 均显式继承并实现请求方法；保留 `FnosClient` 的 WebSocket 名称和现有公开调用方式。
- 基类不保存传输状态，不引入公共构造参数或抽象生命周期方法；业务模块不添加 `isinstance()` 强制检查，不以虚拟子类注册替代继承。
- 所有 timeout 和公开 expires_at 均使用秒；临期阈值 60 秒，pending 有效期 300 秒，默认网络超时 10 秒。
- 不修改第三方源码，不覆盖 Authlib 私有网络方法；Authlib 实际参与 PKCE、授权 URL、换码、刷新和 Bearer 认证。
- HTTPS 默认验证，HTTP 必须显式允许；所有 OAuth 与业务请求禁止自动跟随重定向。
- 默认内存会话，不隐式读取 CLI 凭据；刷新结果必须先保存成功再投入使用。
- 本次不增加 `/ogh/ac/h/*`、multipart、上传、多包聚合、持久 session store、跨进程刷新锁、设备安全访问码或 Connect relay 支持。
- commit 使用英文 Conventional Commits，禁止 `Co-Authored-By`。

## Review Focus

1. 非 ASCII device 字段转换为 UTF-8 JSON 后，Content-Length 必须按字节计算；由 Task 1 的中文设备名测试固定。
2. HTTP 200 携带业务错误码、错误 token 类型或非有限过期时间时必须拒绝，异常不得泄露凭据；由 Task 1 的信封与错误测试固定。
3. 多个旧 token 请求同时收到 401，其中一个等待方取消时，不能重复刷新或取消其他请求；由 Task 2 的并发与取消测试固定。
4. refresh token 已轮换而保存回调失败时，后续请求必须停止，不能再次使用旧 token；由 Task 2 的保存失败测试固定。
5. CGI 返回 headers 后缓慢读取 body、请求被重定向以及上下文退出时，都必须遵守超时与资源关闭约定；由 Task 2 的响应体/重定向/生命周期测试及 Task 3 的示例测试固定。

---

## 文件与接口边界

- 新建 `fnos/oauth_adapter.py`：Authlib 兼容、数据类型与默认参数。
- 新建 `fnos/oauth_client.py`：业务 HTTP、鉴权刷新协调和资源生命周期。
- 新建 `fnos/request_client.py`：单方法抽象基类 `FnosRequestClient(ABC)`。
- 修改 `fnos/client.py`：让现有 WebSocket `FnosClient` 显式继承公共基类，实现方法及调用方式保持兼容。
- 修改 `fnos/__init__.py`：新增 OAuth 类型与常量导出，保留版本号。
- 修改 21 个业务模块的客户端类型注解：`backup_manager.py`、`docker_manager.py`、`download_center.py`、`event_logger.py`、`file.py`、`ip_blocker.py`、`iscsi_manager.py`、`license_manager.py`、`live_update.py`、`mount_manager.py`、`network.py`、`network_server.py`、`notify.py`、`resource_monitor.py`、`sac.py`、`security.py`、`share.py`、`store.py`、`system_info.py`、`system_restore.py`、`user.py`，均位于 `fnos/`。
- 新建 `tests/test_request_client.py`、`tests/test_oauth_adapter.py`、`tests/test_oauth_client.py`、`tests/test_oauth_compatibility.py`、`tests/test_oauth_example.py`；修改 `tests/query_contract.py`，使 `RecordingClient` 显式继承公共基类；继续使用已有 `tests/query_cases.py` 和示例帮助测试。
- 新建 `examples/oauth.py`，修改 `README.md`、`CHANGELOG.md`、`pyproject.toml`、`uv.lock`。

## 执行环境

所有后续命令均在上面的独立工作树执行。`uv sync` 只创建/更新本工作树的 `.venv`，不复用原目录解释器安装新依赖。当前基线为 255 项非集成测试通过。

Git 元数据、依赖下载和本地监听可能需要工具提权；使用具体操作的权限请求，不更换工作树位置，不回到主目录实施。

### Task 1: 用 Authlib 实现 fnOS OAuth 兼容层

**Files:** 新建 `fnos/oauth_adapter.py`、`tests/test_oauth_adapter.py`；修改 `pyproject.toml`、`uv.lock`。

**Interfaces:**

- Consumes: Authlib `AsyncOAuth2Client` 的 `create_authorization_url()`、`fetch_token()`、`refresh_token()`、`register_client_auth_method()` 和 `register_compliance_hook()`；HTTPX2 `MockTransport`。
- Produces: 冻结 dataclass `FnosOAuthSession(access_token: str, refresh_token: str, expires_at: int)`、`FnosPendingAuthorization(url: str, code_verifier: str, expires_at: float)`，敏感字段 `repr=False`。
- Produces: `FnosOAuthAdapter(endpoint: str, *, device_id: str | None = None, device_name: str = "pyfnos", device_model: str = "CLI", device_os: str | None = None, client_id: str = FNOS_OAUTH_CLIENT_ID, scopes = FNOS_OAUTH_SCOPES, allow_insecure_http: bool = False, transport = None)`；公开相应配置属性，`endpoint` 属性为规范化且不带尾随斜杠的 origin 字符串。
- Produces: `async create_authorization_request() -> FnosPendingAuthorization`、`async exchange_code(code: str, pending: FnosPendingAuthorization) -> FnosOAuthSession`、`async refresh(session: FnosOAuthSession) -> FnosOAuthSession`、`async close() -> None` 和异步上下文管理。
- Produces: `FNOS_OAUTH_CLIENT_ID = "YJNMPJUGA9"` 和 spec 中顺序一致的 11 项 `FNOS_OAUTH_SCOPES` tuple。

- [x] **Step 1: 配置并解析依赖。** 添加上述精确版本范围，执行 `uv lock`，再执行 `uv sync --dev --frozen`。Expected: 解析成功且安装到本工作树 `.venv`；如所选版本无法解析，核对官方发布与本地 registry，不静默换用其他库或虚构锁条目。

- [x] **Step 2: 先写授权 URL 与换码测试。** 使用 `httpx2.MockTransport`，从公开 Adapter 入口运行真实 Authlib，先覆盖以下断言：

```python
pending = await adapter.create_authorization_request()
query = parse_qs(urlsplit(pending.url).query)
assert query["client_id"] == ["YJNMPJUGA9"]
assert query["code_challenge_method"] == ["S256"]
assert query["code_challenge"] == [
    base64.urlsafe_b64encode(hashlib.sha256(pending.code_verifier.encode()).digest())
    .rstrip(b"=").decode()
]
assert set(query) == {
    "client_id", "scope", "code_challenge", "code_challenge_method",
    "device_id", "device_name", "device_model",
}
assert "%20" in pending.url and "+" not in pending.url
assert before + 300 <= pending.expires_at <= after + 300
```

`before`、`after` 为调用前后的 `time.time()`。URL 测试使用显式 `device_id="test-device"`；exchange 测试 mock 返回 `{"code": 0, "data": {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600}}`，验证目标路径、JSON 的 7 个精确字段与 session 内容。用公共方法 spy 证明 Authlib URL/换码入口确实被调用，不模拟掉其实际行为。

- [x] **Step 3: 执行 RED。** Run: `uv run pytest tests/test_oauth_adapter.py -q`。Expected: 因尚未存在 `fnos.oauth_adapter` 或公共 API 而失败；不能把缺少第三方依赖当作预期 RED。

- [x] **Step 4: 实现基本授权兼容。** 使用 Authlib 生成 verifier/PKCE/标准 URL，再规范 URL 字段；请求认证扩展将标准 token 参数改为 fnOS JSON 的 UTF-8 bytes，以保证第三方按字节设置 Content-Length；响应 hook 解开信封再交回 Authlib。实现 dataclass、默认参数、endpoint 限制与资源关闭，不手写替代 OAuth 流程。

- [x] **Step 5: 执行基本 GREEN。** Run: `uv run pytest tests/test_oauth_adapter.py -q`。Expected: 当前测试全部通过。

- [x] **Step 6: 逐组增加失败用例并完成适配。** 每组先观察 RED，再实现使其 GREEN：

| 测试 | 必须固定的行为 |
| --- | --- |
| `test_refresh_uses_authlib_and_fnos_json` | 调用真实 Authlib refresh，JSON 恰好为 client_id/device_id/refresh_token，未轮换时保留旧 refresh token |
| `test_unicode_device_json_content_length` | 中文 device_name 经 UTF-8 编码后长度正确，服务器可解码 JSON |
| `test_token_expiry_normalization` | 支持秒、毫秒 expires_at 与 expires_in；拒绝 bool、NaN、Infinity、字符串或已过期结果 |
| `test_invalid_token_envelope_is_redacted` | 参数化非 2xx、非 JSON、null/list 信封、非零 code、空/非字符串 token；错误字符串不含 mock 凭据或正文 |
| `test_expired_pending_and_blank_code_do_not_send` | 过期或空白 code 在网络调用前拒绝 |
| `test_endpoint_restrictions` | HTTPS origin 可用；HTTP 默认拒绝且只在显式允许后可用；拒绝账号密码、路径、query、fragment 和其他 scheme |
| `test_oauth_redirects_are_not_followed` | token 302 不产生第二次请求 |
| `test_oauth_timeout_and_cancellation` | 10 秒默认网络超时有限；取消传播；不泄露敏感内容 |
| `test_adapter_context_closes_transport` | 正常退出和异常退出都关闭自身 transport，session/pending repr 不含敏感值 |

- [x] **Step 7: 验证并提交。** Run: `uv run pytest tests/test_oauth_adapter.py -q`，Expected: 全部通过。Run: `git diff --check`，Expected: exit 0。提交 `feat: add Authlib fnOS OAuth adapter`，仅暂存本任务的 4 个文件。

### Task 2: 实现公共 ABC、两个派生类与 HTTP 刷新协调

**Files:** 新建 `fnos/oauth_client.py`、`fnos/request_client.py`、`tests/test_request_client.py`、`tests/test_oauth_client.py`；修改 `fnos/client.py`。

**Interfaces:**

- Consumes: Task 1 的 `FnosOAuthAdapter`、`FnosOAuthSession` 和 `async adapter.refresh(session)`；使用 `adapter.endpoint` 作为规范后的 origin 字符串。
- Produces: `FnosRequestClient(ABC)`，以 `@abstractmethod` 声明唯一抽象方法 `async request_payload_with_response(self, req: str, payload: dict, timeout: float = 10.0) -> Any`；基类模块仅依赖标准库。
- Produces: 现有 WebSocket 类改为 `FnosClient(FnosRequestClient)`，保留现有初始化、连接、认证和请求方法，不重新编写 WebSocket 通信逻辑。
- Produces: `FnosOAuthClient(FnosRequestClient)`，构造签名为 `FnosOAuthClient(adapter: FnosOAuthAdapter, session: FnosOAuthSession, *, save_session: Callable[[FnosOAuthSession], Awaitable[None]] | None = None, transport = None)`；提供只读 `session` 属性、具体异步请求方法、`async close() -> None` 和异步上下文管理。

- [x] **Step 1: 写 ABC 约束与最小 HTTP 契约测试。** 在 `tests/test_request_client.py` 中固定公共基类与派生类约束：

```python
with pytest.raises(TypeError):
    FnosRequestClient()

class IncompleteClient(FnosRequestClient):
    pass

with pytest.raises(TypeError):
    IncompleteClient()

class CompleteClient(FnosRequestClient):
    async def request_payload_with_response(self, req, payload, timeout=10.0):
        return {"result": "succ"}

assert await CompleteClient().request_payload_with_response("user.info", {}) == {"result": "succ"}
assert issubclass(FnosClient, FnosRequestClient)
assert issubclass(FnosOAuthClient, FnosRequestClient)
assert not inspect.isabstract(FnosClient)
assert not inspect.isabstract(FnosOAuthClient)
```

另断言两个 Client 的 `__bases__` 均包含 `FnosRequestClient`，避免虚拟子类注册冒充显式继承；实际构造两个具体 Client 并在 finally 中关闭，确认不会触发抽象类实例化错误。上述测试放在异步测试函数中，导入 `pytest`、`inspect` 及三个 Client 类型；OAuth 构造使用有效 session 和 MockTransport。

在 `tests/test_oauth_client.py` 中使用有效期大于 60 秒的 session 和真实 Authlib `OAuth2Auth`；MockTransport 捕获请求。固定如下断言：

```python
assert request.method == "POST"
assert str(request.url) == "https://nas.example:5667/ogh/ac/w"
assert request.headers["authorization"] == "Bearer access"
body = json.loads(request.content)
assert body["req"] == "user.info"
assert re.fullmatch(r"\d{13}[a-f0-9]{12}", body["reqid"])
assert result == {"result": "succ"}
assert payload == original_payload
```

Mock 返回 `[{"result": "succ"}]`。测试 payload 自带错误 req/reqid 时仍由 Client 覆盖，且不修改原对象。

- [x] **Step 2: 执行 RED。** Run: `uv run pytest tests/test_request_client.py tests/test_oauth_client.py -q`。Expected: 缺少公共 ABC/新 Client，或现有 WebSocket Client 未继承基类导致失败。

- [x] **Step 3: 实现公共基类、显式继承与单次业务请求。** 在 `fnos/request_client.py` 使用 `ABC`、`abstractmethod` 和 `Any` 定义公共基类；不导入具体 Client。让 `fnos/client.py` 的 `FnosClient` 和新 `FnosOAuthClient` 均显式继承并实现请求方法，WebSocket 方法只补齐返回注解而不改变行为。HTTPX2 Client 独立持有资源，按会话快照构造 Authlib Bearer auth，禁止重定向。生成 reqid，验证输入，在 `asyncio.timeout(timeout)` 下完成 HTTP 及 body 读取，按 spec 解包并保留业务失败信封。HTTP/协议异常给出操作与状态，异常字符串不含正文；取消不包装。

- [x] **Step 4: 执行基本 GREEN。** Run: `uv run pytest tests/test_request_client.py tests/test_oauth_client.py -q`。Expected: ABC 实例化约束、两个具体派生类及基本请求测试全部通过。

- [x] **Step 5: 按组 RED→GREEN 完成刷新与边界行为。** 用 `asyncio.Event` 控制并发次序，不用固定 sleep 判断竞态：

| 测试 | 必须固定的行为 |
| --- | --- |
| `test_expiring_token_refreshes_before_send` | expires_at <= now+60 时先刷新；新会话保存成功后才发 CGI |
| `test_refresh_is_shared_between_concurrent_requests` | 多个临期请求只发一次刷新，均使用新 access token |
| `test_401_refreshes_once_and_reuses_reqid` | 旧 token 401 后刷新再重试，reqid 不变；第二次 401 直接报错 |
| `test_simultaneous_401_reuses_new_session` | 并发旧 token 的迟到 401 使用已刷新的 token，不再次刷新 |
| `test_cancelling_one_waiter_preserves_shared_refresh` | 一个等待方取消不取消共享刷新；其余等待方成功；读取 task 结果避免未处理异常 |
| `test_session_is_published_only_after_save` | save_session 未完成时 session 仍为旧值且没有新 token 请求 |
| `test_failed_session_save_blocks_future_requests` | 保存失败后所有后续请求直接失败；不再刷新、发送旧 token 或发布新会话 |
| `test_request_validation_and_response_shapes` | 参数化空 req、非 dict、非有限/非正/bool timeout；单元素数组解包，空/多元素数组及业务 fail 信封原样保留 |
| `test_response_body_is_within_timeout` | Mock AsyncByteStream 延迟 body，整体 timeout 生效，不只约束响应头 |
| `test_http_errors_and_redirects_are_redacted` | 非 2xx、非法 JSON、302 都给出明确错误且无正文泄露；重定向不被跟随 |
| `test_client_context_closes_only_its_transport` | 退出时关闭自身资源且 adapter 仍可用；请求取消不破坏后续请求 |

刷新使用可复用任务与 `asyncio.shield()`，任务清理只清除对应任务，不能因等待方取消误建第二次刷新。保存失败置永久失败状态，所有业务请求入口都检查；普通刷新失败清理任务并传播，保存回调成功前不发布新会话。

- [x] **Step 6: 验证并提交。** Run: `uv run pytest tests/test_request_client.py tests/test_oauth_adapter.py tests/test_oauth_client.py -q`，Expected: 全部通过。再执行 `uv run pytest -m 'not integration' -q`，Expected: 现有 WebSocket 与业务契约测试继续通过，ABC 引入不改变既有行为。Run: `git diff --check`，Expected: exit 0。提交 `feat: add abstract request client and OAuth HTTP client`，仅暂存本任务文件。

### Task 3: 对接业务模块、示例、导出与完整验收

**Files:** 修改文件边界中列出的 21 个业务模块、`fnos/__init__.py`、`tests/query_contract.py`、`README.md`、`CHANGELOG.md`；新建 `tests/test_oauth_compatibility.py`、`tests/test_oauth_example.py`、`examples/oauth.py`。

**Interfaces:**

- Consumes: Tasks 1/2 的 Adapter、两个 Client 派生类、会话类型、常量和 `FnosRequestClient` 抽象基类；既有 `tests.query_cases.ALL_QUERY_CASES` 的 82 个请求案例。
- Produces: 包级导出 `FnosOAuthAdapter`、`FnosOAuthClient`、`FnosOAuthSession`、`FnosPendingAuthorization`、`FnosRequestClient`、`FNOS_OAUTH_CLIENT_ID`、`FNOS_OAUTH_SCOPES`，保留现有 `FnosClient` 导出；业务模块接受公共基类，`RecordingClient` 也显式继承；可运行 OAuth 示例和对应文档。

- [x] **Step 1: 写公开入口与业务兼容测试。** 通过 `from fnos import ...` 导入新 API，并确认导出的两个 Client 均继承同一个 `FnosRequestClient`。参数化 82 个既有案例，构造真实 OAuth Client/MockTransport，通过 `case.owner(client)` 与 `getattr(owner, case.method)(*case.args, **case.kwargs, timeout=2.5)` 调用；断言 selector、payload、Bearer、reqid、单元素解包和一次请求，捕获 HTTP timeout 为 2.5 秒。增加 `RecordingClient` 的继承与请求结果断言，确保测试替身遵守相同抽象契约。

- [x] **Step 2: 执行 RED。** Run: `uv run pytest tests/test_oauth_compatibility.py -q`。Expected: 因缺少包级导出失败。

- [x] **Step 3: 完成导出与类型适配。** 21 个业务模块仅将 FnosClient 引用/构造参数注解替换为 `FnosRequestClient`，相应 docstring 更新；既有方法名称、签名、默认 payload 不变。将 `tests/query_contract.py` 的测试替身改为 `RecordingClient(FnosRequestClient)`，保留其记录和返回行为。两个生产 Client 已在 Task 2 显式继承公共基类，这里不再次重构继承体系，也不添加业务构造时的运行时类型检查。新增包导出并将包说明更新为支持两种传输，保留 `0.13.0`。

- [x] **Step 4: 执行兼容 GREEN。** Run: `uv run pytest tests/test_oauth_compatibility.py -q`。Expected: 82 个案例通过，公开导出可用。

- [x] **Step 5: 写示例行为测试并执行 RED。** `tests/test_oauth_example.py` 使用已定义好的 fake Adapter/Client 与 monkeypatch input，断言：`--help` 不联网；默认 HTTPS 与显式 HTTP 参数正确传给 Adapter；授权后只调用 `User.getInfo()`；code/token/verifier 不出现在成功和错误输出；认证或业务失败时仍关闭两种资源并返回非零退出码。Run: `uv run pytest tests/test_oauth_example.py -q`。Expected: 缺少示例导致失败。

- [x] **Step 6: 实现示例并更新说明。** 新建 `examples/oauth.py`，支持 positional endpoint、`--device-id`、`--allow-insecure-http`、`--help`。`async main()` 返回退出码，入口 `raise SystemExit(asyncio.run(main()))`；授权码通过终端 input 获取，使用异步上下文管理关闭资源。成功输出 oauth/api 状态和响应字段名，失败只输出受控错误。README 给出 HTTPS/HTTP 命令、内存会话、save_session 回调、稳定设备 ID、权限边界，以及 `FnosRequestClient` 抽象基类和两个显式派生类的关系；CHANGELOG 写入 Unreleased。

- [x] **Step 7: 验证示例与离线回归。** Run: `uv run pytest -m 'not integration' -q`。Expected: 全部通过，包含已有 255 项与新增测试。Run: `uv run python examples/oauth.py --help`，Expected: exit 0，显示 endpoint 和上述选项，不连接服务。

- [x] **Step 8: 验证 wheel。** Run: `uv build --wheel`。Expected: 成功生成版本 `0.13.0` 的 wheel。用 zipfile 检查三个新增生产模块与 METADATA 的两项依赖；再用本工作树 Python 的 `-I` 模式、显式将 wheel 路径插入 sys.path 首位导入包，断言 `fnos.__file__` 来自 wheel、公开 OAuth API 均存在、版本仍为 `0.13.0`。

- [x] **Step 9: 验证既有 mock 集成。** 先检查 `127.0.0.1:5666` 是否已有服务器；已有服务先核实其身份，不终止其他任务的进程。需要启动时，只启动本地 fnos-mock-server，并设置 `FNOS_MOCK_TWOFA_USERS=twofauser`，记录并仅清理本次 PID。mock 项目位于 `/Users/timandes/Projects/fnos/fnos-mock-server`。兄弟项目 HEAD 的 fixture 已增加，不能用其总数替代原 82 案例基线；从 CI 固定提交提取请求快照到本任务的临时目录，并在 pytest 配置阶段覆盖相对路径常量，不修改测试文件、主目录或兄弟项目：

```bash
mkdir -p .superpowers/sdd/2026-10-21-sync-ts-oauth/mock-fixtures
git -C /Users/timandes/Projects/fnos/fnos-mock-server archive d9592a05a8e07082b954921acfae3a9a915f3c01 requests | tar -x -C .superpowers/sdd/2026-10-21-sync-ts-oauth/mock-fixtures
uv run python - <<'PY'
from pathlib import Path
import pytest
class PinnedFixtures:
    def pytest_configure(self, config):
        import tests.test_query_fixture_parity as parity
        parity.MOCK_REQUESTS = Path('.superpowers/sdd/2026-10-21-sync-ts-oauth/mock-fixtures/requests').resolve()
raise SystemExit(pytest.main(['-q'], plugins=[PinnedFixtures()]))
PY
```

Expected: 完整回归通过；OAuth 网络测试使用 MockTransport，不把既有 WebSocket mock 的通过解释为 OAuth 真机验证。若 mock 不可用，报告实际原因并保留已验证的离线结果，不改测试为跳过或声称全部通过。

- [x] **Step 10: 验证并提交。** Run: `git diff --check`，Expected: exit 0。提交 `feat: expose OAuth clients across business APIs`，仅暂存本任务文件。

## 最终审查与交付

依照选定执行技能进行一次整个分支的独立审查，重点检查 Review Focus、敏感信息、第三方扩展点是否真实生效，以及实际 payload 是否与 TypeScript 基线一致。需修复的问题通过失败测试复现后修复，再运行相关测试和完整离线回归。

交付说明提供本分支、实际变更、测试结果、mock 与真机验证范围；主目录保持 main。完成实现不自动合并、推送、发布或删除工作树。

计划已自检：三项任务按 Adapter → 公共 ABC/两个派生类 → 公共集成顺序依赖，接口一致；Review Focus 均有归属测试；spec 中的 ABC 运行时约束、授权、业务、生命周期、文档、打包与回归要求均映射到具体步骤。

## 实施与审查记录

- Task 1：`d881167`，真实 Authlib PKCE、JSON 换码和刷新兼容，初次完整回归 343 passed。
- Task 2：`ace0d6f`，ABC、两个显式派生类和 HTTP 刷新协调，完整回归 374 passed。
- Task 3：`6c4a592`，业务集成、公开导出和 OAuth 示例，完整回归 464 passed，wheel 验证通过。
- 独立审查：复核库扩展点、ABC、凭据与并发处理；发现 token_type 未校验、字符串 scopes 被拆分、空 query/fragment 影响实际路径。三项均通过新增失败测试复现后修复，最终完整回归 488 passed，wheel 已重新构建并验证。
- 原样保留：真实 NAS 验证以及跨进程刷新、上传、多包响应的范围边界；不将 mock 结果宣称为真机结果。
- 执行环境：uv 的默认缓存受沙箱限制时使用工作树内临时缓存；运行已安装环境的 Python 执行测试，生产行为不受影响。
