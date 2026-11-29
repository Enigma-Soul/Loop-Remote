# Loop-Remote iOS 联调

## 下载未签名构建

在 [Unsigned iOS build](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/ios-ci.yml) 的成功运行中下载 `loop-ios-unsigned`，解压得到 `Loop-unsigned.ipa`。CI 使用 iPhone 真机目标，保留应用及嵌入组件供后续签名。安装前需要用自己的签名环境签署应用及各扩展，并确保所用签名支持它们所需的能力。

## 发送测试探针

使用 iOS 16.3 的设备时，从 [Standalone iOS Probe](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/probe-ios-ci.yml) 下载独立探针 IPA。为 `com.enigmasoul.loopremote.probe` 签名并安装后，打开「远程探针」即可进入台架界面。独立客户端的最低版本默认是 iOS 16.3，构建不依赖 Loop 的共享数据库或 App Group。

1. 启动 `loop-server` 的 HTTPS 台架服务。配置分别带有 `sim-control` 和 `sim-watch` 角色的设备令牌。
2. 在手表输入 HTTPS 基址和 `sim-watch` 令牌，并将应用保持在前台。iPhone 与手表可以通过各自的网络访问同一台服务器。
3. 在独立探针客户端或 Loop 的「设置 → 远程台架测试」，输入同一 HTTPS 基址、`sim-control` 令牌，以及手表令牌对应的设备 ID。发送测试探针后，页面每 3 秒查询状态。局域网联调时允许应用访问本地网络，并确保设备信任测试证书。

服务器接收、手表接收和模拟泵确认是独立状态。若提交响应丢失，可以用相同探针 ID 查询或重试。返回此页面后，可输入已有探针 ID 查询。探针只包含测试标识及目标设备 ID。

## 独立组件

服务端和 OPPO 客户端各自提供运行说明。

- [Loop Server](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-server)
- [Loop Watch](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-watch)
