"""Background worker for DLSS Render.

Everything in this package runs inside a headless Blender (`blender -b snapshot.blend --python
worker/runner.py -- ...`). It never runs inside the user's interactive Blender, so the
Cycles DLSS enum override and every render-setting change stay confined to a throwaway process.
"""
