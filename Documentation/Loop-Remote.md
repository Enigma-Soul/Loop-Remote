# Loop-Remote iOS 构建

## CI 下载

打开 [Unsigned iOS build](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/ios-ci.yml) 的成功运行，下载 `loop-ios-unsigned` 并解压 `Loop-unsigned.ipa`。CI 以 iOS 16.3 为部署目标，检查应用和扩展的最低版本，以及小组件对新版 SwiftUI 符号的强引用。

IPA 保留应用及嵌入组件供后续签名。安装前，签名使用的 App ID、描述文件及 App Group 必须和对应目标配置一致。

## 本地构建

用 macOS 和 Xcode 打开 [LoopWorkspace](https://github.com/LoopKit/LoopWorkspace)。依赖版本以本仓库 CI 固定的 LoopWorkspace 提交为准。将此仓库检出到工作区的 `Loop` 子目录，并在构建前应用 CI 所列的兼容性补丁。选择 `LoopWorkspace` scheme 和 iPhone 真机目标。

上游签名流程见 [LoopDocs](https://loopkit.github.io/loopdocs/build/overview/)。
