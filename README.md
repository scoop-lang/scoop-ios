# scoop-ios

用 Scoop 编写的 macOS 子命令。它从 `native-app` Cone 生成 Xcode 工程，维护共享 scheme 和 Swift 场景代理，可以构建、安装和启动 iPhone 或 iPad 应用。工程模板随可执行文件一起编译。

## 从源码运行

使用 Scoop 0.2.0-alpha.1，在本仓库根目录执行以下命令。Scoop 根据 [Cone.toml](Cone.toml) 的构建依赖自动准备 `scoop.cli` 生成器。新项目会把该可执行文件的绝对路径写入本机配置。

```sh
scoop build . --release -o target/scoop-ios
ios="$PWD/target/scoop-ios"
"$ios" new ../counter --group dev.example
cd ../counter
"$ios" generate
open ios/App.xcodeproj
```

创建工程不需要 iOS SDK。构建应用需要 Apple Silicon Mac、完整 Xcode 和 iOS 目标组件。使用 `scoopup component add ios` 安装设备和模拟器资源。首次构建时，包管理器按清单下载 UI 等依赖。安装 iOS Simulator runtime 后，在 Xcode 选择共享 scheme `App` 和模拟器，按 ⌘R。应用显示数字 **0** 和 **Increment** 按钮，点击按钮会使计数加一。

## 安装为子命令

使用未自带 `ios` 的工具链时，在本仓库运行 `scoop install --path .`，然后用 `scoop ios --help` 查看命令。安装位置为 `$SCOOP_HOME/commands/scoop-ios`，默认在 `~/.scoop/commands/`。运行 `scoop uninstall scoop:scoop-ios` 可卸载。

下文使用安装后的命令名。从源码运行时，将 `scoop ios` 换成上面的 `"$ios"`。

## 命令

```sh
scoop ios new counter --group dev.example
cd counter
scoop ios generate
scoop ios build --release --derived-data "Build Output"
scoop ios build --sdk device --release --no-sign
scoop ios run --simulator "$SIMULATOR_UDID"
scoop ios run --device "$DEVICE_UDID" --release
```

- `new` 只创建不存在的目录。可用 `--name` 指定 Cone 名，用 `--bundle-id` 覆盖默认的 `<group>.<name>`。
- `generate`、`build` 和 `run` 接受一个成员目录或 `Cone.toml` 路径。省略时从当前目录选择。工作区应选中唯一的 `native-app`。用 `--project-dir` 指定相对成员目录的宿主路径，默认是 `ios`。
- `build` 默认使用 Debug 和 `--sdk simulator`，成功后最后一行输出实际 `.app` 路径。`--no-sign` 适用于免签构建。真机运行需要开发签名与配对设备。
- `run` 必须指定 `--simulator` 或 `--device` 之一。可从 `xcrun simctl list devices available` 或 Xcode 的设备窗口获取标识。工具会在安装前启动指定模拟器。
- 两个构建入口都会先同步工程。最低系统版本依次取 `--ios-deployment-target`、环境变量 `IPHONEOS_DEPLOYMENT_TARGET`、工程设置。新项目默认使用 iOS 17.4，已有项目保留 `ios/App.xcconfig` 中的设置。宿主和 Scoop framework 共用该版本。

## 工程文件

| 文件 | 维护方式 |
| --- | --- |
| `Cone.toml`、`src/app.scoop`、`src/ios.scoop` | 编辑依赖、计数器、主题和 UIKit 窗口回调。 |
| `ios/Host/`、`ios/Bridge/AppApi.h` | 编辑 Swift 宿主、资源和应用的 C 函数表。 |
| `ios/Info.plist`、`ios/App.xcconfig` | 编辑场景清单、版本、Bundle ID、签名和部署下限。 |
| `ios/Local.xcconfig` | 本机工具路径与个人签名设置，已加入生成项目的 Git 忽略列表。 |
| `ios/Generated/ScoopSceneHost.swift`、`project.pbxproj`、共享 `App.xcscheme` | 由 `generate` 更新，可提交。遇到缺少 Scoop 构建目标的同名工程时停止。 |

应用自己的场景代理继承 `ScoopSceneHost<CounterSceneEvents>`。参考 [AppDelegate](templates/AppDelegate.swift) 和 [SceneDelegate](templates/SceneDelegate.swift)。在应用成员的清单中选择要转发的事件，再运行 `scoop ios generate`。默认两项均关闭。

```toml
[tool.ios]
host-features = ["open-url", "notification-response"]
```

| 功能 | 传给 `src/ios.scoop` 的事件 |
| --- | --- |
| `open-url` | 事件 4，按 URL 逐个传递 `UIOpenURLContext`。先在 Info.plist 注册 URL scheme。 |
| `notification-response` | 事件 5，因通知响应建立场景时传递 `UNNotificationResponse`。运行中的通知动作由应用的通知中心代理处理。 |

场景连接事件 1 先于启动负载。场景和负载指针仅在主线程回调期间借用。需异步使用时先复制所需值或持有原生对象。应用或其依赖可通过 `[[native.swift]]` 接入 SwiftPM 静态库，通过 `[[native.libraries]]` 声明需要的系统 framework。

## Xcode 如何调用 Scoop

`new` 将当前驱动和子命令路径记录在 `ios/Local.xcconfig`。换机器、移动二进制文件或更新工具链后，可在该文件调整 `SCOOP_IOS_EXECUTABLE`、`SCOOP_TOOLCHAIN_ROOT`、`SCOOP_EXECUTABLE` 和 `SCOOP_SYSROOT`。如有需要可设置 `LLVM_SYS_221_PREFIX` 和 `DEVELOPMENT_TEAM`。命令行优先采用显式的 `SCOOP_EXECUTABLE`，其次采用驱动传来的 `SCOOP_DRIVER`。

Xcode 的 Build Scoop 目标调用内部命令 `xcode-framework`。它按 SDK 和配置执行普通的 `scoop build`，在产品目录组装 `ScoopApp.framework`。二进制文件、两个头文件和版本等输入未变化且文件齐全时复用已有 framework。更新时先在临时目录内完成组装，移除副本上的临时签名后整体替换，由 Xcode 嵌入和签名。

## 验证

```sh
scoop fmt . --check
scoop check . --release
scoop check . --tests --release
scoop test . --release
scoop build . --release -o target/scoop-ios
python3 tests/cli.py
scoop pm package . --check
```

Cone 测试使用真实 PM，framework 测试需要 Xcode 的模拟器 SDK 和 macOS 签名工具。Python 测试用本地子进程记录 Xcode 和设备工具的参数，检查启动顺序与失败退出，不接触实际设备。

## CI 与发布

推送到 `main` 或提交 PR 时，[CI](.github/workflows/ci.yml) 在 Linux 上检查包信息并生成源码候选包。macOS 作业检查格式、编译并运行测试，验证源码包，再用新编译的 `scoop-ios` 创建计数器工程并构建免签模拟器应用。如果只改了 README、工作流或 actionlint 配置，且基准提交已通过主分支 CI，就复用已有的模拟器验证。手动运行 CI 仍会执行完整检查。

[Release](.github/workflows/release.yml) 在 Linux 上校验标签与 `Cone.toml` 的组、包名及版本，使用本次生成的 `registry-candidate` 发布到 Scoop Registry。手动预演只使用 Linux。正式发布时，只有标签指向的提交已通过主分支 CI 才会跳过 Xcode 验证。

1. 在 [Actions 的 Release 页面](https://github.com/scoop-lang/scoop-ios/actions/workflows/release.yml) 选择分支并手动输入 `scoop/scoop-ios/v0.2.0` 这样的标签。手动运行只在模拟 S3 中预演上传和重试，不写入 R2。
2. 确认 [Actions 变量](https://github.com/scoop-lang/scoop-ios/settings/variables/actions) 中的 `R2_ENDPOINT_URL`、`R2_BUCKET_NAME` 指向 Registry，并在 [Actions secrets](https://github.com/scoop-lang/scoop-ios/settings/secrets/actions) 中填写 `R2_ACCESS_KEY_ID` 和 `R2_SECRET_ACCESS_KEY`。空值或 `REPLACE_ME` 会阻止发布。
3. 仅在准备正式发布时，给验证过的提交打上与清单匹配的标签并推送。推送标签会触发实际上传，更新包索引和搜索目录。

```sh
git tag scoop/scoop-ios/v0.2.0
git push origin refs/tags/scoop/scoop-ios/v0.2.0
```
