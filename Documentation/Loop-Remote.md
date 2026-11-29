# Loop-Remote iOS 联调

## 下载未签名构建

在 [Unsigned iOS build](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/ios-ci.yml) 的成功运行中下载 `loop-ios-unsigned`，解压得到 `Loop-unsigned.ipa`。CI 使用 iPhone 真机目标，保留应用及嵌入组件供后续签名。安装前需要用自己的签名环境签署应用及各扩展，并确保所用签名支持它们所需的能力。

## 启用遥测上传

用受管理应用配置下发字符串键 `LoopRemoteURL` 和 `LoopRemoteUploadToken`。URL 填服务端的 HTTPS 基址，令牌使用 `upload` 角色。证书由设备信任，证书 SAN 对应实际访问地址。联调局域网服务时，允许 Loop 使用本地网络。

Loop 在现有血糖同步触发点上传读数，整批确认后保存同步游标。服务端按设备和读数 ID 去重。

服务端和 OPPO 客户端各自提供运行说明。

- [Loop Server](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-server)
- [Loop Watch](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-watch)
