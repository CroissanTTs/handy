"""Use SwiftPM's current output map, including generated resource accessors."""
import json
from pathlib import Path
import sys


def core_objects(products):
    build = (Path(products) / "OfficeDisplayCore.build").resolve(strict=True)
    manifest = json.loads((build / "output-file-map.json").read_text())
    objects = []
    for source, record in manifest.items():
        if not source:  # Module-wide incremental dependencies.
            continue
        obj = Path(record["object"])
        if (obj.name != Path(source).name + ".o" or obj.parent.resolve() != build
                or obj.is_symlink() or not obj.is_file() or "\n" in str(obj)):
            raise ValueError("Missing or unexpected OfficeDisplayCore object")
        objects.append(obj)
    if not objects or len(set(objects)) != len(objects):
        raise ValueError("Incomplete OfficeDisplayCore output map")
    return sorted(objects)


if __name__ == "__main__":
    for path in core_objects(sys.argv[1]):
        print(path)
