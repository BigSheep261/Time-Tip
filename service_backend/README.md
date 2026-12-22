# Time-Tip 服务端

核心服务使用 Flask、Waitress 和本地 SQLite。管理后台和桌面用户独立登录。普通用户令牌不能调用管理接口，管理员令牌也不能访问个人图库。

## 部署

Windows 安装包的构建、首次登录和服务管理见[打包说明](build/README.md)。升级时先备份数据，再运行新安装包。启动时会自动为现有数据库补建用户、会话、图库和共享表，保留安装包和下载记录。

桌面端要求 HTTPS。核心服务默认在 8787 端口提供 HTTP，请在同机使用已有的 TLS 反向代理，向客户端提供带可信证书的域名。下面的 Caddy 配置只公开账号与表情包接口。请将示例域名替换为指向服务器的域名，确保代理允许上传 256 MiB ZIP 加表单开销。

```caddyfile
cloud.example.com {
    @desktop path /api/client/auth /api/client/emojis/*
    reverse_proxy @desktop 127.0.0.1:8787
}
```

在客户端「设置」中填写 `https://cloud.example.com`，地址不含 API 路径。代理需要保留 `X-Auth-Token`、`If-None-Match` 和响应中的 `ETag`。将核心和管理后台的明文端口限制在受信网络内。若管理后台与更新服务也使用代理，需另行保留相应的路由。公网开放注册前应对注册和上传入口配置限流、监控可用磁盘，并避免在访问日志中记录完整分享码。

## 服务器本地存储

默认数据目录是安装目录下的 `ProgramData`，可在 `service_core/.env` 中用 `DATA_DIR` 指定绝对路径。

| 数据 | 默认位置 | 说明 |
| --- | --- | --- |
| 账号与会话 | `database/service.sqlite3` | 用户 ID、用户名、scrypt 加盐密码哈希、创建时间、会话令牌摘要和过期时间 |
| 同步与共享 | 同一 SQLite 数据库 | 每个用户的当前版本与快照编号，以及分享码摘要、创建人、所选分类、快照编号和有效期 |
| 图片和清单 | `users/<用户ID>/emojis/<快照编号>/` | 每个分类使用独立的分类 ID 文件夹，`manifest.json` 保存分类名、图片记录及顺序 |

可通过 `DB_PATH` 单独指定 SQLite 文件。请只授权服务运行账号和运维人员访问数据目录，不要把它映射成静态网站。备份或迁移时，先停止服务，再一起复制 SQLite 文件和 `users` 目录。升级与卸载均保留这些数据。

## 桌面客户端接口

除注册登录外，请求都要在 `X-Auth-Token` 中传入普通用户令牌。令牌有效期为 3 天，缺失或过期返回 401。

| 方法 | 路径 | 行为 |
| --- | --- | --- |
| POST | `/api/client/auth` | JSON 传入 `action`、`username` 和 `password`。操作为 `register` 或 `login`。注册成功即登录，返回 `userId`、`token`、`expiresIn`。重名返回 409 |
| GET | `/api/client/emojis/sync` | 下载个人 ZIP，版本由 `ETag` 返回。携带匹配的 `If-None-Match` 时返回 304，尚无图库返回 404 |
| PUT | `/api/client/emojis/sync` | 使用 multipart/form-data 上传 `file` 与 `baseVersion`。首次版本为 0。成功返回新 `version`，冲突返回 409 和 `currentVersion` |
| POST | `/api/client/emojis/shares` | JSON 传入当前 `version`、非空 `categoryIds` 和正整数秒数 `expiresIn`，返回 `code` 和 `expiresIn` |
| GET | `/api/client/emojis/shares/{code}` | 登录用户下载所选分类的只读 ZIP，领取不修改接收者的云端库 |
| DELETE | `/api/client/emojis/shares/{code}` | 仅创建者可撤销，成功返回 `{"ok":true}`。其他用户返回 403。无效、已撤销或已过期的码返回 404 |

ZIP 使用客户端的 `timetip-emojis` 第 1 版格式。压缩包上限为 256 MiB，解压总量上限为 512 MiB，最多 20,000 张图片，每张不超过 64 MiB 和 3,200 万像素。服务端会检查清单、图片内容和版本，上传失败时保留先前的图库。

分享码绑定创建时的快照。上传新版后，仍有有效共享引用的旧快照会保留，下载时只打包已选分类。撤销最后一个引用该旧快照的共享后，服务端会清理它。过期码立即失效，过期记录和无引用的旧快照在后续已登录用户访问表情包接口时清理。

## 测试

在 `service_backend` 目录下使用 Python 3.12，在独立虚拟环境运行以下命令。测试使用临时 SQLite 数据库与图片目录。

```powershell
python -m pip install -r service_core/requirements.txt
python -B -m unittest discover -s tests -v
```
