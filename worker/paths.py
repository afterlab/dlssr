"""Turn Blender paths into full native paths, resolved the way F12 resolves them.

Blender paths can be relative to the .blend ("//renders/") or, on Windows, have no drive letter
("/tmp/", Blender's default output). F12 puts a driveless path on the drive Blender itself runs
from, but other Blender calls (saving a .blend) resolve it against the current folder instead.
DLSSR creates folders and checks files from Python, so it resolves every path once, up front,
to a full path, and hands only full paths to Blender.
"""

import ntpath
import os
import posixpath


def native_abs(path, blend_dir="", binary_path="", windows=None):
    """Full path for `path`. `blend_dir` resolves "//"; `binary_path` picks the drive on Windows.

    A trailing slash is kept, since Blender output paths use it to mean "this folder".
    """
    windows = (os.name == "nt") if windows is None else windows
    mod = ntpath if windows else posixpath
    if not path:
        return path
    trailing = path.endswith(("/", "\\"))
    p = path
    if p.startswith("//"):
        p = mod.join(blend_dir or os.getcwd(), p[2:])
    if windows:
        drive, rest = ntpath.splitdrive(p)
        if not drive and not p.startswith(("\\\\", "//")):
            # "/tmp/..." or "tmp\\...": no drive. Blender's F12 uses the drive it runs from.
            root = ntpath.splitdrive(binary_path)[0] or "C:"
            if rest.startswith(("/", "\\")):
                p = root + "\\" + rest.lstrip("/\\")
            else:
                p = ntpath.join(os.getcwd(), p)
    elif not posixpath.isabs(p):
        p = posixpath.join(os.getcwd(), p)
    p = mod.normpath(p)
    return p + ("\\" if windows else "/") if trailing and not p.endswith(("/", "\\")) else p
