"""Machine-readable progress lines on stdout: `DLSSR {json}`."""

import json
import sys
import time

PREFIX = "DLSSR "
_t0 = time.monotonic()
SINK = None  # set by the add-on when it runs a job in the open session: receives each event dict


def emit(event, **fields):
    fields["event"] = event
    fields["t"] = round(time.monotonic() - _t0, 3)
    if SINK is not None:
        SINK(fields)
        return
    # Leading newline: Blender's own render status output does not always end its line.
    sys.stdout.write("\n" + PREFIX + json.dumps(fields, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def log(msg):
    emit("log", msg=msg)
