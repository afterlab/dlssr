"""Command-line / job-file front end for the worker."""

import argparse
import json
import os
import traceback

import bpy

from .progress import emit


def parse_frames(spec, scene):
    if not spec:
        return list(range(scene.frame_start, scene.frame_end + 1, scene.frame_step))
    frames = []
    for part in spec.split(","):
        part = part.strip()
        if "-" in part[1:]:
            a, b = part.split("-", 1) if not part.startswith("-") else part[1:].split("-", 1)
            frames.extend(range(int(a), int(b) + 1))
        else:
            frames.append(int(part))
    return frames


def frame_path(template, frame):
    """Blender-style #### padding; appends the frame number when there is no #."""
    if "#" in template:
        start = template.index("#")
        end = start
        while end < len(template) and template[end] == "#":
            end += 1
        return template[:start] + str(frame).zfill(end - start) + template[end:]
    root, ext = os.path.splitext(template)
    return f"{root}{frame:04d}{ext}"


def build_parser():
    p = argparse.ArgumentParser(prog="dlss-render")
    p.add_argument("--job", help="JSON job file (written by the add-on)")
    p.add_argument("--scene")
    p.add_argument("--view-layer")
    p.add_argument("--frames", help="e.g. 1-120 or 1,5,9-12 (default: scene range)")
    p.add_argument("--subframes", type=int, default=48)
    p.add_argument("--guides", choices=["full", "basic"], default="basic")
    p.add_argument("--out", help="output path, as Output Properties > Output (default: the scene's)")
    p.add_argument("--device-type", default="OPTIX")
    p.add_argument("--pass-samples", type=int, default=16)
    p.add_argument("--steady", action="store_true")
    p.add_argument("--no-denoise-passes", action="store_true",
                   help="leave AO and light passes as rendered (default: denoise them)")
    p.add_argument("--work", help="work folder for intermediates")
    return p


def main(argv):
    args = build_parser().parse_args(argv)
    try:
        if args.job:
            with open(args.job) as f:
                spec = json.load(f)
        else:
            spec = spec_from_args(args)
        from . import pipeline
        return pipeline.run(spec)
    except Exception as exc:  # surface everything to the GUI, then fail the process
        emit("error", msg=str(exc), trace=traceback.format_exc())
        return 1


def _abs(path):
    from .paths import native_abs
    return native_abs(path, os.path.dirname(bpy.data.filepath), bpy.app.binary_path)


def spec_from_args(args):
    scene = bpy.data.scenes[args.scene] if args.scene else bpy.context.scene
    r = scene.render
    out = args.out or r.filepath
    return {
        "kind": "animation", "label": scene.name, "scene": scene.name,
        "view_layer": args.view_layer or scene.view_layers[0].name, "camera": None,
        "frames": parse_frames(args.frames, scene), "frame_step": scene.frame_step,
        "subframes": args.subframes, "guides": args.guides, "output": _abs(out),
        "pass_samples": args.pass_samples, "ao_samples": 32, "denoise_passes": not args.no_denoise_passes,
        "steady": args.steady, "steady_strength": 1.0, "overwrite": r.use_overwrite,
        "work_root": _abs(args.work) if args.work else os.path.join(os.path.dirname(_abs(out)), ".dlssr"),
        "device_type": args.device_type, "device_ids": None,
    }
