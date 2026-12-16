"""The standard library modules the release exe bundles, for build_release.ps1 and build_release.sh.

Usage: python build_stdlist.py "<names to skip>"   (prints one module name per line)

The kit's scripts run inside the exe but are not part of it, so PyInstaller cannot see what they import. Naming only
the top-level modules (html, email, xml ...) brought in each package's __init__ and none of its submodules: World
Monitor 2.76.0 imports html.parser and stopped starting (2026-12-15, Discord Yumainai, rilinyth). So every submodule
of every package is named too, found on disk without importing it. Test packages are left out.
"""
import importlib.util
import os
import pkgutil
import sys

SKIP_PARTS = {"test", "tests", "idle_test"}


def walk(paths, prefix, out):
    for info in pkgutil.iter_modules(paths):
        name = prefix + info.name
        if SKIP_PARTS.intersection(name.split(".")):
            continue
        out.add(name)
        if info.ispkg:
            walk([os.path.join(p, info.name) for p in paths], name + ".", out)


def main(argv):
    skip = set((argv[1] if len(argv) > 1 else "").split())
    out = set()
    for name in sys.stdlib_module_names:
        if name.startswith("_") or name in skip:
            continue
        out.add(name)
        try:
            spec = importlib.util.find_spec(name)
        except (ImportError, ValueError):
            continue
        if spec is not None and spec.submodule_search_locations:
            walk(list(spec.submodule_search_locations), name + ".", out)
    print("\n".join(sorted(n for n in out if not any(p.startswith("_") and p != "__main__" for p in n.split(".")[1:]))))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
