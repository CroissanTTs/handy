"""Run two trusted local Windows trees on the same synthetic packets.

Start with python -B tests/pc_receiver_compare.py --baseline <local path> --smoke.
Each worker runs Python code from the specified tree. Only use reviewed sources.
"""

import argparse
import base64
import json
import os
from pathlib import Path
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--candidate", default=Path(__file__).resolve().parents[1], type=Path)
    parser.add_argument("--order", choices=["ABBA", "BAAB"], default="ABBA")
    parser.add_argument(
        "--scenes",
        nargs="+",
        choices=["scroll", "fine", "space", "video"],
        default=["scroll", "fine", "space", "video"],
    )
    parser.add_argument("--refresh", nargs="+", type=int, choices=[0, 30, 60], default=[60])
    parser.add_argument("--phase-ms", type=int, choices=[3, 8, 13], default=8)
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--down-kbps", type=int, choices=[1000, 2500, 5000, 10000], default=10000)
    options = parser.parse_args()
    roots = {"A": options.baseline.resolve(), "B": options.candidate.resolve()}
    for root in roots.values():
        if not all(
            (root / "windows" / name).is_file()
            for name in ("__init__.py", "pc_desktop.py", "pc_picture.py", "pc_viewer.py")
        ):
            parser.error("Expected two complete roots containing the windows package")
    reference = {}
    work = Path(__file__).resolve().parent
    payload = None
    if "video" in options.scenes:
        sys.path.insert(0, str(roots["A"]))
        if __package__:
            from .pc_receiver_fixture import video
        else:
            from pc_receiver_fixture import video
        scene = video(options.smoke, options.phase_ms)
        payload = "\n".join(base64.b64encode(r.chunks[0]).decode("ascii") for r in scene.frames)
    for i, label in enumerate(options.order, 1):
        env = os.environ.copy()
        env["PYTHONPATH"] = os.pathsep.join([str(roots[label]), env.get("PYTHONPATH", "")])
        cmd = [
            sys.executable,
            "-B",
            str(work / "pc_receiver_replay.py"),
            "--label",
            label,
            "--expected-root",
            str(roots[label]),
            "--refresh",
            *map(str, options.refresh),
            "--phase-ms",
            str(options.phase_ms),
            "--down-kbps",
            str(options.down_kbps),
            "--scenes",
            *options.scenes,
        ]
        if options.smoke:
            cmd += ["--smoke"]
        if payload:
            cmd += ["--shared-video"]
        output = subprocess.check_output(cmd, cwd=work, env=env, input=payload, text=True)
        result = [json.loads(line) for line in output.splitlines()]
        if [(r["scene"], r["refresh"]) for r in result] != [
            (scene, limit) for scene in options.scenes for limit in options.refresh
        ]:
            raise ValueError("Missing scene or unexpected result")
        for r in result:
            if r["label"] != label or not r["final_photo_matches_decoder"]:
                raise ValueError("Worker did not verify its last photo")
            key = r["scene"]
            if reference.setdefault(key, r["corpus"]) != r["corpus"]:
                raise ValueError(f"{key} replay bytes changed. Do not compare these runs")
            print(json.dumps(dict(position=i, **r)), flush=True)


if __name__ == "__main__":
    main()
