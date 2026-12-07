# 功能模块接入约定

在独立目录开发、打包和验收时，使用 [Time-Tip 外部模块接口规范](external-module-interface.md)。

每个功能有一个独立的 Python 包，位于 `TimeTip-Application/app/modules/<模块名>/`，包名使用小写字母、数字和下划线，和运行时 SQLite 文件名一致。

1. 建立 `presentation/`、`business/` 和 `data/`。数据层通过 `StorageSchema` 声明模块使用的设置键、集合键和资源目录。业务层定义规则和对外接口。表现层构建页面。
2. 在模块根目录的 `__init__.py` 中导出 `MODULE`，即一个 `ModuleSpec`。配置 ID、标题、工厂路径、排序和数据声明。工厂返回 `FeatureModule`。打包脚本将发布信息写入 ZIP 根目录的 `module.json`。
3. 通过 `context.store` 访问本模块数据库，通过 `context.theme` 和宿主提供的 Qt 控件沿用全局主题。模块有概览卡片、快捷操作或设置项时，可使用 `dashboard_specs`、`overview_actions` 或 `settings_widgets` 提供贡献。
4. 用 `start`、`tick`、`shown` 和 `hidden` 处理生命周期。用 `flush` 保存待写入数据，用 `can_stop` 检查是否可停用，用 `stop` 释放资源。通过 `context.connect` 和 `context.timer` 注册的资源随模块停用清理。
5. 需要跨模块联动时，在主程序业务层实现路由，由相关模块提供明确的输入或输出接口。日历接收外部事件、看番提供放送事件的实现可作参考。

运行 `python TimeTip-Application/build/package_plugins.py` 生成每个模块的 ZIP，默认输出到 `TimeTip-Application/plugin`。可通过 `--output` 指定其他发布目录。Windows 构建会把 ZIP 放到便携版的 `plugin` 中，并在首次安装时安装一份。PyInstaller 打包主程序及其运行库，模块 Python 包从各自的 ZIP 加载。

将 ZIP 放入或移出 `plugin` 后重启程序。设置页可以启停所有识别到的模块。清单读取只解析声明，模块代码在启用时导入。坏包、重复 ID 和接口版本不符会显示在设置页。模块资源应封装在自己的 Python 包里，例如通过 `importlib.resources` 读取 ZIP 内的图片。

验证时检查全量启动、空模块启动、模块单独启动、关键联动，以及旧数据迁移和备份恢复。项目根目录可以运行 `python -m unittest discover -s tests -v`。
