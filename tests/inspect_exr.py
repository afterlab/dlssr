import os
import sys, numpy as np, OpenImageIO as oiio
for p in sys.argv[sys.argv.index('--')+1:]:
    inp = oiio.ImageInput.open(p); i = 0
    while inp.seek_subimage(i, 0):
        s = inp.spec(); px = inp.read_image(i, 0, 0, s.nchannels, 'float')
        print('L', os.path.basename(p), s.getattribute('name'), s.nchannels, str(s.format), 'min=%.3f max=%.3f mean=%.4f' % (float(px.min()), float(px.max()), float(px.mean())))
        i += 1
    inp.close()
