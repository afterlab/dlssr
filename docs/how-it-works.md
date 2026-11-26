# How it works

You don't need any of this to use DLSSR. It is here for the curious, and for anyone debugging an
unusual setup.

## DLSS in a final render

Cycles in Blender 5.3 offers DLSS Ray Reconstruction as a viewport denoiser only. Two things stand
in the way of using it for F12:

1. The denoiser menu doesn't list DLSS for final renders. That restriction lives only in the Python
   list of menu items; the Cycles core accepts DLSS in a background render. DLSSR's worker adds
   DLSS to that list inside its own process.
2. Cycles treats DLSS as an interactive denoiser. Every render starts from a cleared buffer, and
   DLSS sees one sample with no history. That is useless for a single render.

With **Persistent Data** on, though, the Cycles session and its DLSS denoiser survive from one
render to the next, and DLSS is never told to reset. So DLSSR renders each frame as many
one-sample renders in a row (the subframes). Each gets a fresh sub-pixel jitter and noise seed, and
DLSS accumulates them, just as it does across viewport redraws.

History carries over from frame to frame. To reset it at a cut, DLSSR renders once with denoising
off, which destroys the denoiser, and then carries on. That happens when the camera object
changes, and when frames aren't consecutive.

Final renders tile in the background. A tiled frame goes through a disk round trip and a fresh
denoiser on each render, which would wipe DLSS history, so DLSSR sets one tile that covers the
whole frame. Cycles caps a tile at 8192 px, which is where the size limit comes from.

## The stages

Each job renders every target (each enabled view layer, plus other Cycles scenes that the
compositor reads) through these stages:

1. **DLSS.** The subframe renders, with only the Combined pass and DLSS's guide passes on, to keep
   each of the many renders light. One EXR per frame.
2. **Passes.** One ordinary Cycles render per frame for the view layer's own passes. With only
   first-hit passes, every bounce limit is 0 and **Pass Samples** are used. With any light pass,
   the scene's own samples and bounces are used. Skipped when there are no passes.
3. **Denoise.** AO and light passes go through Blender's Denoise compositor node (OpenImageDenoise)
   in a helper scene. The originals stay in the working folder.
4. **Steady** (optional, animations). The temporal blend described in
   [Steady Glass & Noise](steady-glass.md).
5. **Output** (animations). A small render engine, `DLSSR_RESULT`, declares exactly the passes
   Cycles would for each view layer and fills them from the files above: Combined from DLSS,
   everything else from the passes. Blender then runs an ordinary animation render with it, so the
   compositor, File Output nodes, sequencer, formats, colour management, stamp and FFmpeg encoding
   are Blender's own.

Stills stop after the passes (and denoise) stage. The add-on shows them by running an instant
in-session render with the same `DLSSR_RESULT` engine, which is why the compositor runs live in
your Blender and the result lands in Render Result.

## This session or a background worker

The renderer in `worker/` is written as a generator: each step is one short piece of work (one
subframe render, one passes frame, one output frame). With **Render In: This Session** (default)
the add-on runs one step per timer tick inside your Blender, on the data already loaded, so
Blender handles input and redraws between steps. Closing the generator (Stop, or Undo/Save/Open
from a menu) runs its cleanup, which puts every changed setting back and removes DLSS from the
F12 denoiser list again.

With **Render In: Background**, your Blender never renders. When you press a button, DLSSR:

1. checks the settings (engine, size, camera, devices) and builds a job description;
2. saves a compressed copy of your file, under its own name so `{blend_name}` still resolves, in a
   `snapshot_<time>` folder inside the working folder;
3. starts `blender -b snapshot.blend --python worker/runner.py -- --job job.json`, with no console
   window on Windows;
4. reads the worker's `DLSSR {json}` progress lines on a thread, and moves them into the panel on
   Blender's main thread with a timer;
5. shows each finished frame in Render Result, at most every two seconds while rendering.

Everything the worker prints is also saved to `worker.log` in the working folder.

## The working folder

```
.dlssr/                              next to your output (or your Work Folder)
  snapshot_<time>/<your file>.blend  the snapshot the worker renders
  job_<time>.json                    the job description
  worker.log                         the worker's output
  job_<hash>/
    manifest.json                    the settings these frames were rendered with
    <scene>/<view layer>/
      dlss/00012.exr                 DLSS Combined
      passes/00012.exr               the view layer's passes
      passes_dn/00012.exr            denoised AO and light passes
      steady/00012.exr               Steady Glass result
```

The `job_<hash>` name comes from the scene, view layer, camera, output path and kind of render, so
different shots don't collide. Frames are written to a `.part` file first and renamed when
complete, so an interrupted write never leaves a broken frame behind.

**Resume** reuses frames only if `manifest.json` matches the current settings (subframes, inputs,
pass and AO samples, Steady Glass, Denoise Passes, targets, resolution, transparency). Any other render
clears the folder's frames first. The snapshot is deleted when a render finishes; it is kept while
a render can still be resumed.
