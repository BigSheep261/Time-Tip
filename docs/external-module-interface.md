# Time-Tip 外部模块接口规范

本文适用于支持 `plugin/*.zip` 的 Time-Tip Windows 版，模块清单格式为 `1`，宿主接口版本为 `1`。它可以随功能需求单独交给开发者或 AI。交付物应包括模块源码、可直接加载的 ZIP 和基于打包主程序的验收步骤。开发、打包和验收均可在独立目录完成。

## 1. ZIP 包与清单

一个 ZIP 对应一个模块。ZIP 根目录直接包含一个 UTF-8 编码的 `module.json` 和一个与模块 ID 同名的 Python 包。各层的 `__init__.py` 可以为空。以 `quick_notes.zip` 为例，包内结构如下。

```text
module.json
quick_notes/
├── __init__.py
├── presentation/
│   ├── __init__.py
│   └── page.py
├── business/
│   ├── __init__.py
│   └── notes.py
└── data/
    ├── __init__.py
    └── repository.py
```

模块 ID 在同一套 Time-Tip 里必须唯一，且匹配 `[a-z][a-z0-9_]*`。`dashboard`、`settings` 和 `time_tip` 由宿主保留。可用新名称避开现有模块 ID 和 Windows 保留文件名。ZIP 文件名可以更改，**模块身份、启停配置和数据库文件名都取自清单 ID**。升级同一模块时沿用原 ID。

### module.json

```json
{
  "format": 1,
  "id": "quick_notes",
  "title": "快速记录",
  "factory": "presentation.page:QuickNotes",
  "api_version": 1,
  "default_enabled": false,
  "visible": true,
  "order": 100,
  "retain_page": false,
  "dependencies": [],
  "storage": {
    "settings": ["schema_version"],
    "collections": ["notes"],
    "assets": []
  }
}
```

| 字段 | 类型与要求 |
| --- | --- |
| `format` | 必填整数，当前为 `1`。 |
| `id` | 必填字符串，与 ZIP 内顶层 Python 包目录同名。 |
| `title` | 必填字符串，在设置和导航中显示。 |
| `factory` | 必填字符串，格式为 `包内相对模块路径:类或工厂函数名`。上例对应 `quick_notes/presentation/page.py` 中的 `QuickNotes`。 |
| `api_version` | 必填整数，当前为 `1`。 |
| `default_enabled` | 可选布尔值，默认 `true`。仅在该 ID 没有已保存的启停偏好时使用。 |
| `visible` | 可选布尔值，默认 `true`。`false` 会隐藏导航入口，模块仍列在「设置 → 功能模块」。 |
| `order` | 可选整数，默认 `100`。控制导航和设置中模块的排列顺序。 |
| `retain_page` | 可选布尔值，默认 `false`。普通模块使用默认值，停用后页面释放，重新启用时重建。 |
| `dependencies` | 可选字符串数组，默认 `[]`。仅用于明确需要其他模块先启用的硬依赖。日历联动使用可选事件接口。 |
| `storage` | 可选对象。`settings`、`collections` 和 `assets` 各为无重复的字符串数组，省略时为空。 |

主程序在启动时读取清单，在启用模块时调用工厂。外置 ZIP 的注册信息由 `module.json` 提供，包的 `__init__.py` 可以只作为包标记。Python 内部导入优先使用相对导入，运行时模块所在的完整命名空间是 `app.modules.<id>`。外置模块使用宿主的 Python 和 PyQt6。额外纯 Python 依赖可以封装到自己的包中，使用本机扩展或额外 Qt 子模块时需要确认目标宿主已提供对应运行库。

## 2. 宿主接口

工厂接收一个 `context`，返回 `FeatureModule` 的实例。定义类时继承 `FeatureModule`。自定义构造函数时调用 `super().__init__(context)`。用 `create_page()` 创建并返回一个 `QWidget`，窗口和 Qt 事件循环由宿主管理。

```python
from app.time_tip.presentation.module_runtime import FeatureModule
```

| 模块方法 | 用途 |
| --- | --- |
| `create_page() -> QWidget` | 必须实现。创建本模块页面和页面控件。 |
| `start()` | 每次成功启用时调用。在这里读初始数据、注册回调和启动后台活动。 |
| `can_stop() -> bool` | 查询模块能否安全停用。省略时返回 `True`。有未完成且无法安全停用的工作时可以返回 `False`。 |
| `stop()` | 停用时调用。保存模块持有的待写入数据，停止自己创建的线程或外部任务。 |
| `flush() -> bool` | 宿主在关闭或备份等流程中请求保存。保存失败可返回 `False`。 |
| `reload_data()` | 宿主恢复备份后调用。从本模块的存储重新读取状态并刷新界面。 |
| `tick(now)`、`shown()`、`hidden()` | 可选处理启用期间的定时刷新、页面进入和离开。`now` 是本地 `datetime`。 |

常用的 `context` 接口如下。

| 接口 | 含义 |
| --- | --- |
| `context.module_id`、`context.store` | 本模块的 ID 与数据访问对象。 |
| `context.navigate()`、`context.notify(text)` | 导航到本模块页面，或通过宿主发送通知。 |
| `context.theme` | 读取当前宿主主题。使用标准 PyQt6 控件可以沿用宿主样式。 |
| `context.connect(signal, callback)`、`context.timer(milliseconds, callback, single_shot=False)` | 由宿主管理的信号连接和计时器，停用时自动清理。启用了 `retain_page` 时，在每次 `start()` 重新注册这些连接。 |
| `context.subscribe("theme.changed", callback)` | 监听主题变更，回调接收主题 ID。可在 `start()` 注册。 |

模块如需向设置页或概览添加控件，可分别实现 `settings_widgets()` 或 `overview_actions()`，返回本模块持有的一组 `QWidget`。概览卡片可以从 `dashboard_specs()` 返回 `(key, title, (width, height), tone)` 四元组的序列。卡片键使用模块 ID 前缀，例如 `quick_notes:count`。可使用 `(1, 1)`、`(2, 1)`、`(2, 2)`、`(4, 1)`、`(4, 2)`，通用样式可填 `"plain"`。实现 `render_tile(key, tile, now)` 更新 `tile.value_label` 等显示字段，实现 `open_tile(key)` 响应卡片导航。卡片项变化后调用 `context.refresh_overview()`。

### 可选的日历联动

调用 `context.calendar_source(provider)` 注册事件提供方，或用 `context.calendar_receiver(receiver)` 注册接收方。双方在 `start()` 注册。提供方的回调无参数，返回可迭代的 `CalendarEvent`。接收方回调接收当前的 `tuple[CalendarEvent, ...]`，以整个列表更新展示。提供方数据变化后调用 `context.calendar_changed()`。宿主负责转发，并在模块停用时清理注册。模块仅使用公开接口和自己的数据。

```python
from datetime import date

from app.time_tip.business.calendar_links import CalendarEvent


def provide_events():
    return [CalendarEvent(
        day=date.today(),
        title="计划事项",
        kind="快速记录",
        detail="详情",
        tooltip="仅在日历中展示",
    )]
```

`day` 使用 `datetime.date`。`title` 和 `kind` 是非空字符串。`detail`、`tooltip` 可省略，默认为空字符串。其他跨模块功能需要按宿主已经提供的接口接入。

## 3. 数据保存路径

**模块通过 `context.store` 读写自己的数据库。** 宿主在首次启用时按模块 ID 建库。Windows 打包版的默认数据根目录是 `TimeTip.exe` 同级的 `data`，支持使用 `TIMETIP_DATA_DIR` 配置。模块代码通过 `context.store` 获取数据与资源路径，无需拼接系统或安装路径。

| 内容 | 清单声明与用法 | 默认位置 |
| --- | --- | --- |
| 设置或单个值 | 在 `storage.settings` 声明键。文本使用 `get(key, default)` 和 `set(key, value)`。布尔值、数值与对象可使用 `read_json(key, default)` 和 `write_json(key, value)`。 | `data/database/<id>.sqlite3` 的本模块设置。 |
| 多条记录 | 在 `storage.collections` 声明键，用 `read_json(key, [])` 读取，用 `write_json(key, records)` 写入可 JSON 序列化的列表。列表也是宿主备份恢复支持的格式。 | 同一个 SQLite 文件的本模块集合。 |
| 用户上传或生成的文件 | 在 `storage.assets` 声明专属目录，例如 `quick_notes_assets`。通过 `context.store.asset_root("quick_notes_assets")` 获得已创建的 `pathlib.Path`。数据库中保存相对此目录的文件路径。 | `data/quick_notes_assets/`。 |
| 随 ZIP 发布的静态图片和模板 | 放入模块包自己的 `assets/` 目录，通过 `importlib.resources.files("app.modules.<id>")` 读取。图片字节可交给 `QPixmap.loadFromData()`。 | 模块 ZIP 内。 |

`settings` 和 `collections` 的键只能选一处声明。`_migration.split.v1` 是宿主保留键。读取或写入未声明的键会报错。`assets` 目录名使用和模块 ID 相同的命名格式，并建议加模块 ID 前缀。SQLite 存储访问放在 Qt 主线程，后台任务可用信号把结果交回主线程保存。

停用、移除和同 ID 重新安装模块会继续使用已有数据。升级改动记录格式时，保留兼容读取或在模块数据层迁移。宿主备份包含模块数据库记录。自定义附件目录当前不会自动随整包备份导出。有附件备份需求的模块可提供自己的导入和导出功能。

## 4. 完整示例与独立打包

在任意目录按第 1 节创建源码文件，本节补齐三个 Python 文件。示例使用一个在设置中手动启用的「快速记录」模块。

### quick_notes/business/notes.py

```python
from uuid import uuid4


def make_note(text):
    text = text.strip()
    if not text:
        return None
    return {"id": uuid4().hex, "text": text}
```

### quick_notes/data/repository.py

```python
class NotesRepository:
    def __init__(self, store):
        self.store = store

    def initialize(self):
        if not self.store.get("schema_version"):
            self.store.set("schema_version", "1")

    def list_notes(self):
        records = self.store.read_json("notes", [])
        if not isinstance(records, list):
            return []
        return [item for item in records
                if isinstance(item, dict) and isinstance(item.get("text"), str)]

    def add_note(self, note):
        self.store.write_json("notes", [*self.list_notes(), note])
```

### quick_notes/presentation/page.py

```python
from PyQt6.QtWidgets import QLineEdit, QListWidget, QPushButton, QVBoxLayout, QWidget

from app.time_tip.presentation.module_runtime import FeatureModule

from ..business.notes import make_note
from ..data.repository import NotesRepository


class QuickNotes(FeatureModule):
    def create_page(self):
        self.repository = NotesRepository(self.context.store)
        page = QWidget()
        layout = QVBoxLayout(page)

        self.editor = QLineEdit(placeholderText="输入记录")
        add_button = QPushButton("保存记录")
        self.notes = QListWidget()
        layout.addWidget(self.editor)
        layout.addWidget(add_button)
        layout.addWidget(self.notes)
        self.context.connect(add_button.clicked, self.add_current_note)
        return page

    def start(self):
        self.repository.initialize()
        self.reload_data()

    def reload_data(self):
        self.notes.clear()
        self.notes.addItems([item["text"] for item in self.repository.list_notes()])

    def add_current_note(self, checked=False):
        note = make_note(self.editor.text())
        if note is None:
            return
        self.repository.add_note(note)
        self.editor.clear()
        self.reload_data()
```

### package_plugin.py

把打包脚本与 `module.json`、`quick_notes/` 放在同一目录。脚本只用 Python 标准库。

```python
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


root = Path(__file__).resolve().parent
manifest = root / "module.json"
module_id = json.loads(manifest.read_text(encoding="utf-8"))["id"]
package = root / module_id
destination = root / f"{module_id}.zip"
temporary = destination.with_suffix(".zip.tmp")

if not (package / "__init__.py").is_file():
    raise SystemExit("模块包缺少 __init__.py")

try:
    with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
        archive.write(manifest, "module.json")
        for source in sorted(package.rglob("*")):
            relative = source.relative_to(root)
            if source.is_file() and "__pycache__" not in relative.parts and source.suffix != ".pyc":
                archive.write(source, relative.as_posix())
    temporary.replace(destination)
finally:
    temporary.unlink(missing_ok=True)

print(destination)
```

运行 `python package_plugin.py` 后即可交付 `quick_notes.zip`。

## 5. 黑盒验收

使用一份支持外置模块的 Time-Tip 安装版或便携版。验收通过程序界面和持久化结果判断，无需导入主项目测试或检查宿主私有对象。

1. 将 `quick_notes.zip` 直接放入 `TimeTip.exe` 同级的 `plugin` 目录，从系统托盘彻底退出 Time-Tip 后重新启动。
2. 在「设置 → 功能模块」找到「快速记录」并勾选。确认侧边栏出现入口，点击能打开页面。
3. 输入并保存一条记录。确认列表立即显示它，并生成 `data/database/quick_notes.sqlite3`。退出后重新启动，确认模块启用状态和记录都能恢复。
4. 在设置中取消勾选，确认入口消失。重新勾选，确认原记录可继续查看。
5. 退出程序，将 ZIP 移出 `plugin` 再重新启动。确认模块从设置列表消失。随后放回同 ID 的 ZIP，重新启动并确认数据仍可读取。

若设置中始终没有出现模块，先核对 ZIP 根目录结构、清单的 `id`、`format`、`api_version` 和重复 ID 提示。若模块已列出但无法开启，按设置页错误检查 `factory` 指向的文件、符号名称及依赖。把本文交给 AI 时，一并提供新模块的功能、数据字段和期望的验收动作即可。
