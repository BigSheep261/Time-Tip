"""Build one independently distributable ZIP per Time-Tip module."""
from argparse import ArgumentParser
from dataclasses import asdict
from importlib import import_module
import json
from pathlib import Path
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZIP_DEFLATED, ZipFile

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from app.time_tip.business.registry import MANIFEST_NAME, PACKAGE_FORMAT


def source_specs():
    for directory in sorted((PROJECT / "app/modules").iterdir()):
        if (directory / "__init__.py").is_file():
            yield directory, import_module(f"app.modules.{directory.name}").MODULE


def package_modules(output: Path):
    output.mkdir(parents=True, exist_ok=True)
    for directory, spec in source_specs():
        prefix = f"app.modules.{spec.id}."
        if spec.id != directory.name or not spec.factory.startswith(prefix):
            raise ValueError(f"模块路径与模块 ID 不一致：{directory.name}")
        manifest = {
            "format": PACKAGE_FORMAT, "id": spec.id, "title": spec.title,
            "factory": spec.factory.removeprefix(prefix), "api_version": spec.api_version,
            "default_enabled": spec.default_enabled, "visible": spec.visible,
            "retain_page": spec.retain_page, "order": spec.order, "dependencies": spec.dependencies,
            "storage": asdict(spec.storage),
        }
        destination = output / f"{spec.id}.zip"
        with NamedTemporaryFile(dir=output, suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
        try:
            with ZipFile(temporary, "w", ZIP_DEFLATED) as archive:
                archive.writestr(MANIFEST_NAME, json.dumps(manifest, ensure_ascii=False, indent=2))
                for path in sorted(directory.rglob("*")):
                    relative = path.relative_to(directory)
                    if path.is_file() and not any(part.startswith(".") or part == "__pycache__"
                                                  for part in relative.parts) and path.suffix != ".pyc":
                        archive.write(path, f"{spec.id}/{relative.as_posix()}")
            temporary.replace(destination)
        finally:
            temporary.unlink(missing_ok=True)
        print(destination)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=PROJECT / "plugin")
    package_modules(parser.parse_args().output)
