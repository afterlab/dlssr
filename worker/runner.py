"""Entry point inside headless Blender.

    blender-5.3 -b scene.blend --python /path/to/worker/runner.py -- --job job.json
    blender-5.3 -b scene.blend --python /path/to/worker/runner.py -- \
        --frames 1-120 --subframes 48 --out /renders/shot_####.exr
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from worker import cli  # noqa: E402

sys.exit(cli.main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []))
