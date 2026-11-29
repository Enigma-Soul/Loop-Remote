# Loop-Remote iOS 联调

## 下载未签名构建

在 [Unsigned iOS build](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/ios-ci.yml) 的成功运行中下载 `loop-ios-unsigned`，解压得到 `Loop-unsigned.ipa`。CI 使用 iPhone 真机目标，保留应用及嵌入组件供后续签名。安装前需要用自己的签名环境签署应用及各扩展，并确保所用签名支持它们所需的能力。

## 独立组件

服务端和 OPPO 客户端各自提供运行说明。

- [Loop Server](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-server)
- [Loop Watch](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-watch)
