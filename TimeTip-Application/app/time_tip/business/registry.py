"""Discover shipped optional packages, or register an explicit subset."""
from importlib import import_module
from pkgutil import iter_modules


def discover_modules():
    package = import_module("app.modules")
    return tuple(
        import_module(f"{package.__name__}.{item.name}").MODULE
        for item in iter_modules(package.__path__)
        if item.ispkg
    )
