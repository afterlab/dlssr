"""Machine-readable progress lines on stdout: `DLSSR {json}`."""

import json
import sys
import time

PREFIX = "DLSSR "
_t0 = time.monotonic()


def emit(event, **fields):
    fields["event"] = event
    fields["t"] = round(time.monotonic() - _t0, 3)
    # Leading newline: Blender's own render status output does not always end its line.
    sys.stdout.write("\n" + PREFIX + json.dumps(fields, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def log(msg):
    emit("log", msg=msg)
