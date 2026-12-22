# Time-Tip 服务端打包

在 Windows x64 上构建。网页构建需要 Node.js 20.19 或更新的 20.x 版本，或 Node.js 22.12 及以上，以及 pnpm。完整构建还需要 Windows x64 Python 3.12、NSIS 和 .NET Framework 4.x 自带的 x64 C# 编译器。

从仓库根目录运行以下命令。也可以在资源管理器中双击对应的 `.bat`。

```bat
service_backend\build\build_web.bat
service_backend\build\build_installer.bat
```

- `build_web.bat` 使用 `pnpm-lock.yaml` 构建 Vue 页面，输出到 `service_backend\dist\backend_web`。已有网页依赖时，可传入 `-SkipDependencies`。
- `build_installer.bat` 重新构建网页，在临时虚拟环境中打包 Python 核心，编译 Windows 服务程序，然后生成 `service_backend\dist\Time-Tip-Service-Setup.exe`。可用 `-PythonExe`、`-PnpmExe` 和 `-NsisExe` 指定工具路径。

在目标 Windows x64 机器上双击 `Time-Tip-Service-Setup.exe`，并允许管理员权限。安装器默认安装到 `C:\Time-Tip-BackEnd`，包含核心、Python 运行时和网页文件。安装完成后，自动启动的 `TimeTipService` 同时启动核心和网页，目标机器无需预装 Python、Node.js 或 pnpm。

默认网页端口为 `8788`，核心端口为 `8787`。首次安装的登录信息保存在安装目录的 `ProgramData\config\initial-login.txt`。升级和卸载保留现有 `.env` 文件以及 `ProgramData` 中的数据库和客户端安装包。

普通用户账号、表情包和共享记录也保存在 `ProgramData`。上线前请配置 HTTPS 入口，详见[客户端接口与数据存储](../README.md)。
