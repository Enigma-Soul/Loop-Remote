# Loop Watch

国行 OPPO ColorOS Watch 的血糖监看客户端。它通过 HTTPS 从 Loop Server 读取最新血糖，显示采集时间、读数年龄和连接状态。前台每 30 秒刷新，15 分钟及以上的读数标为过期，断网时保留本次运行中最后一条读数。

## 下载与安装

打开 [OPPO Watch CI](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/watch-ci.yml?query=branch%3Aloop-watch) 最近一次成功运行。在 Artifacts 中下载 `loop-watch-debug`，解压得到 `app-debug.apk`。开启手表的调试功能并连接 ADB 后运行：

```powershell
adb install -r .\app-debug.apk
```

安装能力和独立网络受手表型号、固件及运营商配置影响，需要在目标设备上验证。

## 连接服务器

打开应用的「连接设置」，填写可从手表访问的 HTTPS 基址和具有 `read` 权限的设备令牌。调试构建允许使用已安装到手表的测试 CA。台架联调时可另填 `sim-watch` 令牌，用于接收与回送测试探针。服务端的设置说明在 [loop-server 分支](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-server)。

## 本地构建

使用 JDK 17、Android SDK Platform 35、Build Tools 34.0.0 及 Gradle 8.14.2。

```powershell
cd Loop-Watch
gradle --no-daemon :app:assembleDebug
```

输出位于 `Loop-Watch/app/build/outputs/apk/debug/app-debug.apk`。CI 在手表代码或构建流程变更时自动构建并上传调试 APK。
