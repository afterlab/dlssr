import os, sys, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bpy
from worker import pipeline, steady
from worker import progress
progress.emit = lambda *a, **k: None
steady.emit = lambda *a, **k: None
out, tag, radius, sigma = sys.argv[sys.argv.index('--') + 1:]
scene = bpy.context.scene
spec = {"kind": "animation", "label": "steady", "scene": scene.name, "view_layer": scene.view_layers[0].name,
        "camera": None, "frames": list(range(1, 13)), "frame_step": 1, "subframes": 16, "guides": "basic",
        "output": os.path.join(out, "steady", "shot_####"), 
        "pass_samples": 8, "ao_samples": 16, "steady": True, "steady_strength": 1.0, "overwrite": True,
        "work_root": os.path.join(out, "steady", ".dlssr"), "device_type": "OPTIX", "device_ids": None}
job = pipeline.Job(spec)
steady.RADIUS, steady.CLIP_SIGMA = int(radius), float(sigma)
d = os.path.join(out, "tune", tag)
job.steady_path = lambda f: os.path.join(d, f"{f:05d}.exr")
steady.run(job, job.frames)
print("TUNED", tag)
