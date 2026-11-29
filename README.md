# Loop-Remote for iOS

<img src="Documentation/AppIcon.png" alt="Loop app icon" width="96">

Loop-Remote is a fork of [LoopKit/Loop](https://github.com/LoopKit/Loop) for iPhone and Apple Watch. This repository contains the Loop app and its iOS compatibility changes. The app is built with the upstream LoopWorkspace and its pinned dependencies.

## Build and install

[GitHub Actions](https://github.com/Enigma-Soul/Loop-Remote/actions/workflows/ios-ci.yml) builds an unsigned iPhone IPA. Open a successful run and download `loop-ios-unsigned` from **Artifacts**. For local builds and signing requirements, see the [build guide](Documentation/Loop-Remote.md).

The compatibility build targets iOS 16.3. CI checks the deployment target in the app bundle and its embedded iOS components. Installation requires matching signing profiles and App Group permissions.

## Related projects

| Branch | Contents |
| --- | --- |
| [`loop-watch`](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-watch) | OPPO Watch client and Android APK builds |
| [`loop-server`](https://github.com/Enigma-Soul/Loop-Remote/tree/loop-server) | HTTPS service and Nightscout bridge |

For upstream feature documentation, device compatibility and official build options, see [LoopDocs](https://loopkit.github.io/loopdocs/).
