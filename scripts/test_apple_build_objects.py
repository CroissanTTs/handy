"""Incremental SwiftPM builds may leave old objects behind after a rename."""
import json

import pytest

from scripts.apple_build_objects import core_objects


def fixture(tmp_path):
    products = tmp_path / "a path with spaces"
    build = products / "OfficeDisplayCore.build"
    build.mkdir(parents=True)
    derived = build / "DerivedSources"
    derived.mkdir()
    sources = [tmp_path / "本机.swift", derived / "resource_bundle_accessor.swift"]
    mapping = {"": {"swift-dependencies": str(build / "master.swiftdeps")}}
    files = []
    for source in sources:
        source.touch()
        obj = build / (source.name + ".o")
        obj.touch()
        files.append(obj)
        mapping[str(source)] = {"object": str(obj)}
    (build / "removed.swift.o").touch()
    (build / "output-file-map.json").write_text(json.dumps(mapping))
    return products, files


def test_only_current_sources_including_generated_assets(tmp_path):
    products, files = fixture(tmp_path)
    assert core_objects(products) == sorted(files)


@pytest.mark.parametrize("stale", ["missing", "redirected", "empty"])
def test_incomplete_or_redirected_build_stops_before_linking(tmp_path, stale):
    products, files = fixture(tmp_path)
    if stale == "empty":
        (files[0].parent / "output-file-map.json").write_text("{}")
    else:
        files[0].unlink()
        if stale == "redirected":
            target = tmp_path / "different.o"
            target.touch()
            files[0].symlink_to(target)
    with pytest.raises(ValueError):
        core_objects(products)
