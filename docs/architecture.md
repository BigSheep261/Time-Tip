# Time-Tip 架构

`TimeTip-Application/timetip.py` 启动 Time-Tip 主程序。主程序在 `app/time_tip/`，独立功能的源码在 `app/modules/<模块名>/`，发布时各自生成一个 ZIP。主程序启动时扫描运行目录的 `plugin`，读取包内清单，并按设置中的启用状态导入模块工厂。没有功能模块包时，主窗口提供「概览」和「设置」两个入口。

| 目录 | 主程序职责 | 功能模块职责 |
| --- | --- | --- |
| `presentation/` | 主窗口、导航、显示与启停、全局主题、概览与设置容器 | 本模块页面、控件和交互，按需提供概览卡片和设置项 |
| `business/` | 开机自启、单实例、数据库连接检查、在线更新流程、跨模块协调 | 本模块规则、计算和对外数据接口 |
| `data/` | SQLite 连接规范、独立数据库文件、旧数据迁移、备份和恢复 | 本模块数据定义、读写与资源文件 |
| `time_tip/http/` | 在线更新的 HTTP 请求、URL 约束、超时、下载和 SHA-256 校验 | |

## 模块之间的数据交换

看番提醒通过 `airing_events` 提供符合 `CalendarEvent` 约定的放送记录。日历提醒通过 `receive_calendar_events` 接收事件，按自己的规则显示日期标记和当天事件。主程序业务层的 `CalendarLinks` 收集并转发事件。看番数据变更时重新转发，停用或移除看番模块时清掉它提供的事件。日历自己的提醒记录照常使用日历数据库。

## 本地存储与迁移

每个数据范围使用 `data/database/<模块名>.sqlite3`。主程序用 `time_tip.sqlite3`。模块数据层声明可访问的设置键、集合键与资源目录，连接由主程序数据层提供。图片和下载文件使用各自的资源目录，包括 `data/covers`、`data/emojis` 和 `data/jm_downloads`。

主程序和各模块第一次打开自己的数据库时，从旧版 `data/timetip.sqlite3` 迁移对应的数据。数据库内的标记记录迁移完成状态，防止重启时重复导入。旧库留在原位置。新备份按数据库记录，可导入旧版扁平备份。ZIP 包还携带备份中引用的封面和表情图片。

源代码运行时默认使用当前 Windows 用户的 `AppData/Local/TimeTip/data`，打包版默认使用程序旁的 `data`。可通过 `TIMETIP_DATA_DIR` 指定数据根目录。

打包版从 `TimeTip.exe` 同级的 `plugin` 读取 ZIP，源代码运行时从 `TimeTip-Application/plugin` 读取。模块包文件的名称可更改，包内清单的 ID 决定数据库文件名和设置中的启停状态。

## 相关文档

- [功能模块清单](module-catalog.md)
- [功能模块接入约定](feature-modules.md)
