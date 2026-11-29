# Loop Watch

国行 OPPO ColorOS Watch 的台架联调客户端。应用在前台每 30 秒通过 HTTPS 检查测试探针。登记送达后，内置模拟器只记录合成探针标识，并将模拟回执回送到服务端。重启应用后，当前连接上尚未提交的回执会继续重试。

## 下载与安装

打开 [OPPO Watch CI](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/watch-ci.yml?query=branch%3Aloop-watch) 最近一次成功运行。在 Artifacts 中下载 `loop-watch-debug`，解压得到 `app-debug.apk`。开启手表的调试功能并连接 ADB 后运行：

```powershell
adb install -r .\app-debug.apk
```

安装能力和独立网络受手表型号、固件及运营商配置影响，需要在目标设备上验证。

## 连接服务器

打开应用的「连接设置」，填写可从手表访问的 HTTPS 基址和具有 `sim-watch` 权限的台架令牌。调试构建允许使用已安装到手表的测试 CA。服务端的设置说明在 [loop-server 分支](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-server)。

## OrangeLink 蓝牙连通性

使用独立台架上的 OrangeLink，在手表上打开「测试 OrangeLink 蓝牙」，授权蓝牙权限并输入设备实际广播的名称。手表按该名称扫描，连接成功后约 5 秒释放连接。也可点击「断开蓝牙测试」立即停止。

该测试只建立 BLE 连接。HTTPS 探针仍由手表应用内的模拟器处理，两项结果分别显示。

## 本地构建

使用 JDK 17、Android SDK Platform 35、Build Tools 34.0.0 及 Gradle 8.14.2。

```powershell
cd Loop-Watch
gradle --no-daemon :app:assembleDebug
```

输出位于 `Loop-Watch/app/build/outputs/apk/debug/app-debug.apk`。CI 在手表代码或构建流程变更时自动构建并上传调试 APK。
