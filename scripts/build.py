#!/usr/bin/env python3
"""Build the installable DLSSR extension zip with Blender's own builder, then prove it installs.

    python scripts/build.py --blender /path/to/blender          (or set BLENDER)
    python scripts/build.py --blender blender.exe --skip-install-test

Steps:
  1. `blender --command extension validate` on the source tree
  2. `blender --command extension build` into dist/  ->  dist/dlssr-<version>.zip
  3. check the zip holds the add-on and none of the development files
  4. install the zip into a throw-away Blender profile, enable it and check that the DLSSR panel
     and operators register (no GPU needed)

Works on Linux and Windows with Python 3.11+ (standard library only).
"""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REQUIRED = ["blender_manifest.toml", "__init__.py", "job.py", "ops.py", "props.py", "ui.py",
            "render_result.py", "worker/__init__.py", "worker/runner.py", "worker/pipeline.py",
            "worker/result_engine.py", "README.md"]
FORBIDDEN_PREFIXES = ("tests/", "scripts/", ".github/", ".git/", "dist/", "docs/", "assets/")

SMOKE = r'''
import sys, addon_utils, bpy
mod = "bl_ext.user_default.dlssr"
loaded, enabled = addon_utils.check(mod)
missing = [n for n in ("RENDER_PT_dlssr", "RENDER_PT_dlssr_passes") if not hasattr(bpy.types, n)]
ops = [o for o in ("render", "render_queue", "resume", "cancel", "show_window") if not hasattr(bpy.ops.dlssr, o)]
ok = enabled and not missing and not ops and hasattr(bpy.types.Scene, "dlssr")
print("DLSSR_SMOKE", "OK" if ok else "FAIL", enabled, missing, ops, flush=True)
sys.exit(0 if ok else 1)
'''


def run(cmd, env=None):
    print("+", " ".join(cmd), flush=True)
    proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace")
    print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n", flush=True)
    if proc.returncode != 0:
        sys.exit(f"command failed with exit code {proc.returncode}")
    return proc.stdout


def manifest():
    with open(os.path.join(ROOT, "blender_manifest.toml"), "rb") as fh:
        return tomllib.load(fh)


def check_zip(path):
    with zipfile.ZipFile(path) as zf:
        names = set(zf.namelist())
        bad = zf.testzip()
    if bad:
        sys.exit(f"corrupt entry in zip: {bad}")
    missing = [n for n in REQUIRED if n not in names]
    extra = sorted(n for n in names if n.startswith(FORBIDDEN_PREFIXES) or "__pycache__" in n)
    if missing or extra:
        sys.exit(f"zip contents wrong. missing: {missing} unexpected: {extra}")
    print(f"zip ok: {len(names)} files", flush=True)


def install_test(blender, path):
    profile = tempfile.mkdtemp(prefix="dlssr-profile-")
    try:
        env = dict(os.environ, BLENDER_USER_RESOURCES=profile)
        run([blender, "--factory-startup", "--command", "extension", "install-file",
             "--repo", "user_default", "--enable", path], env=env)
        out = run([blender, "-b", "--python-exit-code", "1", "--python-expr", SMOKE], env=env)
        if "DLSSR_SMOKE OK" not in out:
            sys.exit("install test failed")
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def main():
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--blender", default=os.environ.get("BLENDER", "blender"))
    p.add_argument("--out", default=os.path.join(ROOT, "dist"))
    p.add_argument("--skip-install-test", action="store_true")
    args = p.parse_args()
    blender = shutil.which(args.blender) or args.blender
    if not os.path.exists(blender):
        sys.exit(f"Blender not found: {args.blender} (use --blender or set BLENDER)")

    m = manifest()
    zip_path = os.path.join(args.out, f"{m['id']}-{m['version']}.zip")
    os.makedirs(args.out, exist_ok=True)
    if os.path.exists(zip_path):
        os.remove(zip_path)
    for root, dirs, _files in os.walk(ROOT):  # never ship bytecode
        for d in [d for d in dirs if d == "__pycache__"]:
            shutil.rmtree(os.path.join(root, d), ignore_errors=True)

    run([blender, "--factory-startup", "--command", "extension", "validate", ROOT])
    run([blender, "--factory-startup", "--command", "extension", "build",
         "--source-dir", ROOT, "--output-dir", args.out])
    if not os.path.exists(zip_path):
        sys.exit(f"Blender did not produce {zip_path}")
    check_zip(zip_path)
    if not args.skip_install_test:
        install_test(blender, zip_path)
    print(f"built {zip_path}", flush=True)
    gh_out = os.environ.get("GITHUB_OUTPUT")
    if gh_out:
        with open(gh_out, "a", encoding="utf-8") as fh:
            fh.write(f"zip={zip_path}\nversion={m['version']}\n")


if __name__ == "__main__":
    main()
