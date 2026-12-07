# 功能模块接入约定

每个功能有一个独立的 Python 包，位于 `TimeTip-Application/app/modules/<模块名>/`，包名使用小写字母、数字和下划线，和运行时 SQLite 文件名一致。

1. 建立 `presentation/`、`business/` 和 `data/`。数据层通过 `StorageSchema` 声明模块使用的设置键、集合键和资源目录。业务层定义规则和对外接口。表现层构建页面。
2. 在模块根目录的 `__init__.py` 中导出 `MODULE`，即一个 `ModuleSpec`。配置 ID、标题、工厂路径、排序和数据声明。工厂返回 `FeatureModule`。入口自动发现随程序发布的模块包，表现层工厂按需加载。
3. 通过 `context.store` 访问本模块数据库，通过 `context.theme` 和宿主提供的 Qt 控件沿用全局主题。模块有概览卡片、快捷操作或设置项时，可使用 `dashboard_specs`、`overview_actions` 或 `settings_widgets` 提供贡献。
4. 用 `start`、`tick`、`shown` 和 `hidden` 处理生命周期。用 `flush` 保存待写入数据，用 `can_stop` 检查是否可停用，用 `stop` 释放资源。通过 `context.connect` 和 `context.timer` 注册的资源随模块停用清理。
5. 需要跨模块联动时，在主程序业务层实现路由，由相关模块提供明确的输入或输出接口。日历接收外部事件、看番提供放送事件的实现可作参考。

模块包的存在决定启动时是否发现它。设置中的启停控制已经接入的功能。开发和测试时可以给 `TimeTipWindow` 或入口 `main` 传入显式的 `feature_specs`，其中空元组只启动主程序。PyInstaller 配置会收集发布目录内的模块包。

验证时检查全量启动、空模块启动、模块单独启动、关键联动，以及旧数据迁移和备份恢复。项目根目录可以运行 `python -m unittest discover -s tests -v`。
