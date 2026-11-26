import os
"""Temporal flicker of a static region: mean per-pixel std over frames (tonemapped).

blender-5.3 -b --factory-startup --python tests/flicker.py -- DIR_A DIR_B ... --region y0:y1,x0:x1
"""
import glob, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from worker import exr

a = sys.argv[sys.argv.index('--') + 1:]
i = a.index('--region'); ys, xs = a[i + 1].split(','); dirs = a[:i]
y0, y1 = map(int, ys.split(':')); x0, x1 = map(int, xs.split(':'))
for d in dirs:
    frames = sorted(glob.glob(d + '/*.exr'))
    st = np.stack([exr.read_rgba(f)[y0:y1, x0:x1, :3] for f in frames])
    st = st / (1 + st)
    print('FLICKER', os.path.basename(d), len(frames), '%.5f' % float(st.std(0).mean()))
