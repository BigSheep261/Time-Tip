"""Discover installed ZIP modules and load their factories on enable."""
from __future__ import annotations

from dataclasses import dataclass
from importlib import import_module
from importlib.util import module_from_spec
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile
from zipimport import zipimporter

from app import modules as plugin_namespace
from app.time_tip.data.database import MIGRATION_KEY, SCOPE_NAME, StorageSchema
from app.time_tip.presentation.module_runtime import MODULE_API_VERSION, ModuleSpec

MANIFEST_NAME = "module.json"
PACKAGE_FORMAT = 1
RESERVED_IDS = {"dashboard", "settings", "time_tip"}


@dataclass(frozen=True)
class PluginCatalog:
    specs: tuple[ModuleSpec, ...]
    errors: tuple[str, ...]


def runtime_plugin_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "plugin"
    return Path(__file__).resolve().parents[3] / "plugin"


def _names(obj, field):
    value = obj.get(field, [])
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item or item == MIGRATION_KEY for item in value
    ) or len(set(value)) != len(value):
        raise ValueError(f"{field} 应为互不重复的名称列表。")
    return tuple(value)


def _flag(obj, field, default):
    value = obj.get(field, default)
    if type(value) is not bool:
        raise ValueError(f"{field} 应为布尔值。")
    return value


def _factory(path: Path, module_id: str, entry: str, name: str):
    package_name = f"{plugin_namespace.__name__}.{module_id}"

    def create(context):
        importer = zipimporter(str(path))
        spec = importer.find_spec(package_name)
        if spec is None or spec.submodule_search_locations is None:
            raise ImportError("模块 ZIP 缺少入口包。")
        current = sys.modules.get(package_name)
        if current is None:
            package = module_from_spec(spec)
            sys.modules[package_name] = package
            try:
                spec.loader.exec_module(package)
            except Exception:
                sys.modules.pop(package_name, None)
                raise
            setattr(plugin_namespace, module_id, package)
        elif current.__spec__.origin != spec.origin:
            raise ImportError(f"模块 {module_id} 的包路径已改变，请重启 Time-Tip。")
        module = import_module("." + entry, package_name)
        return getattr(module, name)(context)

    return create


def _read_plugin(path: Path) -> ModuleSpec:
    with ZipFile(path) as archive:
        if archive.namelist().count(MANIFEST_NAME) != 1:
            raise ValueError(f"模块 ZIP 需要一个 {MANIFEST_NAME}。")
        raw = json.loads(archive.read(MANIFEST_NAME))
        if not isinstance(raw, dict) or type(raw.get("format")) is not int or raw["format"] != PACKAGE_FORMAT:
            raise ValueError("模块包格式不兼容。")
        module_id, title = raw.get("id"), raw.get("title")
        if not isinstance(module_id, str) or not SCOPE_NAME.fullmatch(module_id) or module_id in RESERVED_IDS:
            raise ValueError("模块 ID 无效或与主程序保留名称冲突。")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("模块标题为空。")
        api = raw.get("api_version")
        if type(api) is not int or api != MODULE_API_VERSION:
            raise ValueError(f"模块接口版本 {api} 与当前主程序不兼容。")
        if type(raw.get("order", 100)) is not int:
            raise ValueError("模块排序应为整数。")
        factory = raw.get("factory", "")
        entry, _, factory_name = factory.partition(":") if isinstance(factory, str) else ("", "", "")
        if not all(part.isidentifier() for part in entry.split(".")) or not factory_name.isidentifier():
            raise ValueError("模块工厂必须为包内路径和名称，例如 presentation.page:Page。")
        archive.getinfo(f"{module_id}/__init__.py")
        entry_path = f"{module_id}/{entry.replace('.', '/')}"
        if not any(candidate in archive.NameToInfo for candidate in
                   (entry_path + ".py", entry_path + "/__init__.py")):
            raise ValueError("模块 ZIP 缺少清单声明的工厂文件。")

    storage = raw.get("storage", {})
    if not isinstance(storage, dict):
        raise ValueError("模块数据声明格式无效。")
    settings = _names(storage, "settings")
    collections = _names(storage, "collections")
    assets = _names(storage, "assets")
    if set(settings).intersection(collections) or any(not SCOPE_NAME.fullmatch(name) for name in assets):
        raise ValueError("模块数据键重复或资源目录名无效。")
    dependencies = _names(raw, "dependencies")
    if any(not SCOPE_NAME.fullmatch(name) for name in dependencies):
        raise ValueError("依赖模块 ID 无效。")

    return ModuleSpec(
        id=module_id, title=title.strip(), factory=_factory(path, module_id, entry, factory_name),
        api_version=api, dependencies=dependencies, storage=StorageSchema(settings, collections, assets),
        default_enabled=_flag(raw, "default_enabled", True), visible=_flag(raw, "visible", True),
        retain_page=_flag(raw, "retain_page", False), order=raw.get("order", 100),
    )


def discover_modules(plugin_dir: Path | None = None) -> PluginCatalog:
    root = Path(plugin_dir) if plugin_dir is not None else runtime_plugin_dir()
    try:
        candidates = sorted(root.iterdir(), key=lambda path: path.name.casefold())
    except FileNotFoundError:
        return PluginCatalog((), ())
    except OSError as error:
        return PluginCatalog((), (f"无法读取模块目录 {root}：{error}",))

    packages = {}
    errors = []
    for path in candidates:
        if path.suffix.lower() != ".zip" or not path.is_file():
            continue
        try:
            spec = _read_plugin(path.resolve())
        except (BadZipFile, KeyError, RuntimeError, ValueError, OSError, NotImplementedError) as error:
            errors.append(f"{path.name}：{error}")
        else:
            packages.setdefault(spec.id, []).append((path.name, spec))

    specs = []
    for module_id, entries in packages.items():
        if len(entries) == 1:
            specs.append(entries[0][1])
        else:
            files = "、".join(name for name, _ in entries)
            errors.append(f"模块 ID {module_id} 重复：{files}")
    return PluginCatalog(tuple(sorted(specs, key=lambda spec: (spec.order, spec.id))), tuple(errors))
