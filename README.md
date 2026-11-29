# Loop Server

Loop Server 是一个 Python HTTPS 服务，用于接收和回送台架测试探针。它还提供独立运行的 Nightscout 桥接服务，可将标准化读数持久化排队后写入 Nightscout。

## 本地启动

需要 Python 3.11 及以上、`uv`，以及受客户端信任的 TLS 证书和私钥。证书 SAN 需匹配实际访问的主机名或 IP。将凭据、证书及数据库放在版本控制之外。

```powershell
uv sync --locked
uv run python -c "import secrets; print(secrets.token_urlsafe(32))"
uv run python main.py loop --cert dev.pem --key dev-key.pem --credentials loop-credentials.json --db loop.sqlite
```

默认监听 `127.0.0.1:8443`。局域网联调可用 `--host` 绑定测试主机的地址。凭据文件是以设备 ID 为键的 JSON 对象，每台设备使用独立的随机令牌，例如：

```json
{
  "watch-test": {
    "token": "替换为命令生成的随机令牌",
    "roles": ["sim-watch"]
  }
}
```

客户端发送 `Authorization: Bearer <token>`。删除凭据条目即可撤销令牌。

| 接口 | 角色 | 用途 |
| --- | --- | --- |
| `POST /v1/sim/probes` | `sim-control` | 提交 `probe_id`、`watch_id` 和可选的 `ttl_seconds` |
| `GET /v1/sim/probes/{id}` | `sim-control` | 查询单条探针状态 |
| `GET /v1/sim/probes` | `sim-watch` | 获取尚未记录送达、未确认且未过期的探针 |
| `POST /v1/sim/probes/{id}/delivery` | `sim-watch` | 在本机模拟前记录手表送达，首次写入返回 `first_delivery: true` |
| `POST /v1/sim/probes/{id}/receipt` | `sim-watch` | 确认探针回执 |

创建和查询接口均返回 `probe_id`、`watch_id`、`accepted`、`expires`、`delivered`、`received` 和 `state`。时间字段使用 Unix 秒。尚无送达或确认记录时，对应字段为 `null`。送达接口重试会返回原始 `delivered` 时间及 `first_delivery: false`。已有回执也可重复查询。

- `pending` 表示服务器已受理，尚未记录送达。
- `delivered` 表示手表已记录送达，模拟回执仍在等待。
- `confirmed` 表示服务器已收到模拟回执。
- `expired` 表示探针过期前没有记录送达或收到回执。
- `unknown` 表示探针已过期，已记录送达但服务器未收到回执。

首次打开旧版数据库时会自动补充状态字段。旧记录的受理时间使用迁移时已知的时间上界，原始回执保留。

## Nightscout 桥接

用另一份凭据和数据库启动桥接。设置 `NIGHTSCOUT_URL` 为 HTTPS 基址，`NIGHTSCOUT_TOKEN` 为可查询并创建血糖记录的访问令牌。自管测试 CA 可使用 `NIGHTSCOUT_CA_FILE` 指定。

```powershell
uv run python main.py bridge --port 8444 --cert dev.pem --key dev-key.pem --credentials bridge-credentials.json --db bridge.sqlite
```

用 `import` 角色向 `POST /v1/import` 提交 `event_id`、`source`、带时区的 `measured_at`、`value` 和 `unit`，单位可以是 `mg/dL` 或 `mmol/L`。上游提供时可同时提交 Nightscout 枚举格式的 `direction`。桥接会自动重试未投递记录，也可用 `flush` 角色调用 `POST /v1/flush` 立即重试。硅基动感健康的源端字段仍待通过授权测试样本核对。

## 开发检查

```powershell
uv run ruff check main.py libs Tests
uv run ruff format --check main.py libs Tests
uv run python -m unittest discover -s Tests -v
```

[Server CI](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/server-ci.yml?query=branch%3Aloop-server) 使用 Python 3.11 和 3.12 运行格式检查、静态检查和测试。
