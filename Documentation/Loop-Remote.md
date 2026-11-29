# Loop-Remote 台架联调

这一版用于监看血糖和验证模拟探针。模拟探针只包含标识、目标手表和过期时间。项目使用可信的 HTTPS 服务端证书，证书的 SAN 必须覆盖客户端实际输入的主机名或 IP。

## 启动本地服务

在仓库根目录用 `uv sync --locked` 安装依赖。为两项服务各创建一份凭据文件和 SQLite 数据库，放在版本控制之外。凭据文件以设备 ID 为键，每台设备使用独立随机令牌。可用 `uv run python -c "import secrets; print(secrets.token_urlsafe(32))"` 生成令牌。

| 服务 | 角色 | 用途 |
| --- | --- | --- |
| Loop | `upload` | iOS 发送读数 |
| Loop | `read` | iOS 或手表读取状态 |
| Loop | `sim-control` | 创建台架探针并检查回执 |
| Loop | `sim-watch` | 手表读取探针并提交回执 |
| Bridge | `import` | 导入统一格式的读数 |
| Bridge | `flush` | 手动尝试投递积压记录 |

凭据文件条目使用 `"watch-test": {"token": "替换为随机令牌", "roles": ["read"]}` 的格式，整个文件为 JSON 对象。删除条目即可撤销令牌。台架账号使用独立令牌，手表探针的目标 ID 取 `sim-watch` 令牌对应的设备 ID。

```powershell
uv run python main.py loop --cert dev.pem --key dev-key.pem --credentials loop-credentials.json --db loop.sqlite
```

实机联调时用 `--host` 绑定到测试主机在设备可访问的地址。证书和私钥由测试环境提供。iOS 使用受设备信任的 CA，手表调试构建可使用手动安装在该设备的测试 CA。

## iOS 与手表

- 在 macOS 和 Xcode 上构建 Loop，通过受管理应用配置下发字符串键 `LoopRemoteURL`、`LoopRemoteUploadToken`。URL 填 HTTPS 基址，令牌使用 `upload` 角色。启用后，Loop 在已有的血糖同步触发点上传读数。整批确认后保存同步游标，服务器按设备和读数 ID 去重。
- 在 `Loop-Watch` 中使用 Android SDK 35、JDK 17 和 Gradle 8.9 或兼容版本运行 `gradle :app:assembleDebug`。安装至目标国行手表后，在连接设置输入服务端基址和读取令牌。台架测试时另填模拟令牌。手表前台每 30 秒更新，采集时间超过 15 分钟标记为过期。
- 向 `POST /v1/sim/probes` 提交 `probe_id`、`watch_id` 及可选的 `ttl_seconds`。手表轮询后提交回执。用相同消息重试创建请求可查询原过期时间和回执时间，时间值均为 Unix 秒。

## 硅基动感健康桥接

设置 `NIGHTSCOUT_URL` 为独立监看实例的 HTTPS 基址，设置 `NIGHTSCOUT_TOKEN` 为可查询和创建血糖记录的访问令牌。自管测试 CA 可通过 `NIGHTSCOUT_CA_FILE` 配置。

```powershell
uv run python main.py bridge --port 8444 --cert dev.pem --key dev-key.pem --credentials bridge-credentials.json --db bridge.sqlite
```

使用 `import` 令牌向 `POST /v1/import` 提交 JSON。字段包含稳定的 `event_id`、`source`、带时区的 `measured_at`、`value` 和 `unit`。单位为 `mg/dL` 或 `mmol/L`，可选 `direction` 使用 Nightscout 枚举。桥接服务在接收后持久化排队，自动处理并在发送失败后重试。需要立即重试时，可使用 `flush` 令牌调用 `POST /v1/flush`。

新版 App 的源端接入需要用授权测试账号的脱敏样本确认字段。台架验收时另外记录关掉手机连接后手表能否独立联网，以及采集端是否仍持续产生上游记录。

## 本地检查

```powershell
uv run ruff check main.py libs Tests
uv run python -m unittest discover -s Tests -v
```
