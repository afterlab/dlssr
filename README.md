# DLSSR

**DLSS Ray Reconstruction for final Cycles renders in Blender 5.3.**

Blender 5.3 ships NVIDIA's DLSS denoiser, but only for the viewport. DLSSR brings it to F12:
stills, animations and movies, with your passes, your compositor and your output settings
working exactly as they always do. It runs on stock Blender, so you don't need a custom build.

On a test scene at 1080p, a DLSS frame took about 1.8 seconds, against 29 seconds for a clean
Cycles render. Speed-ups depend on the scene, and single stills gain less (see
[Good to know](#good-to-know)).

## What you get

- **Clean frames in seconds.** Each frame is built from a few dozen one-sample renders that DLSS
  accumulates, just as it does in the viewport.
- **Your workflow, unchanged.** Passes come from View Layer → Passes. Your compositor tree runs,
  File Output nodes write, and the sequencer applies. Files go to your output path in your
  format, including multilayer EXR with Cryptomatte and FFmpeg movies with sound. Nothing needs
  rewiring.
- **Everything a normal render sees.** Particle hair, fur and grass, instances and render-only
  visibility render exactly as they do with F12.
- **Steady Glass & Noise.** An optional pass for animations that calms flicker by blending each
  frame with its motion-aligned neighbours. It cut glass flicker by about a third in tests,
  without ghosting.
- **A render queue.** Line up scenes, cameras and frame ranges and render them in one go.
- **Your Blender stays free.** Rendering happens in a separate background Blender. Watch the
  progress bar, keep working, stop at any time and resume later.

## Requirements

- Blender 5.3 or newer, on Linux or Windows (x64)
- The Cycles render engine
- An NVIDIA RTX graphics card with driver 620 or newer, enabled under Preferences → System
  (OptiX or CUDA)
- Square pixels, and no more than 8192 px per side

## Installing

Download `dlssr-<version>.zip` from the [Releases](https://github.com/afterlab/dlssr/releases)
page and drop it onto Blender, or use Preferences → Get Extensions → Install from Disk.

To build the zip yourself (Python 3.11 or newer):

```
python scripts/build.py --blender /path/to/blender
```

This uses Blender's own extension builder, writes `dist/dlssr-<version>.zip`, and installs it
into a throw-away Blender profile to check it loads.

## Rendering

Open **Properties → Render → DLSSR**.

1. Pick a **Quality**: Draft (16 subframes), Balanced (48) or High (128). Custom lets you set
   the count yourself.
2. Press **Render Image** or **Render Animation**.

Set everything else where you always do. Passes live in View Layer → Passes, the output path
and format in Output Properties, and post-processing in the Compositor. DLSSR's Passes panel
shows what will be rendered for each view layer.

The finished image appears in **Render Result**, in a slot called "DLSS". It has been through
your compositor in this Blender session, so you can keep adjusting nodes afterwards as you would
after F12. If Render Display Type is set to "Keep User Interface", DLSSR opens no new window: it
uses an open Image Editor, or else takes over the 3D Viewport (press Esc to go back).

**Stop** keeps every finished frame, and **Resume** picks up where it left off, using the file as
it was when you started. Starting a new render always begins from scratch, so later edits never
mix with old frames.

### The queue

Add jobs under DLSSR → Queue. Each job can render a different scene, view layer, frame range or
output path. It can use the scene camera, one chosen camera, or every camera in turn. Put
`{camera}` in the output path to give each camera its own files.

### From the command line

The same renderer works without the interface:

```
# Linux
blender -b shot.blend --python worker/runner.py -- --frames 1-120 --subframes 48 --steady

# Windows
blender.exe -b shot.blend --python worker\runner.py -- --frames 1-120 --subframes 48 --steady
```

The other options are `--scene`, `--view-layer`, `--out` (defaults to the scene's output
path), `--pass-samples`, `--device-type` (OPTIX or CUDA) and `--work` (folder for working
files).

## Good to know

- **Light passes cost a full render.** Diffuse, Glossy and Transmission Direct/Indirect, Volume,
  Shadow Catcher and light groups need real light bounces. If a view layer has any of them on,
  its passes are rendered at the scene's own samples and bounces. They come out correct, but
  that layer loses most of the DLSS speed-up. The Passes panel lists them in red. All other
  passes (Depth, Mist, Normal, Position, UV, Vector, indexes, Cryptomatte, colour passes, AO,
  Emission, Environment, AOVs) are cheap.
- **AO and light passes are denoised.** Cycles only denoises the main image, so Ambient
  Occlusion and light passes come out grainy, and a comp that multiplies AO into the picture
  brings that grain back. With **Denoise Passes** on (the default), DLSSR runs them through
  Blender's own Denoise node (OpenImageDenoise), guided by Cycles' albedo and normal. Data passes
  (Depth, Normal, Vector, Position, UV, indexes, Cryptomatte) and AOVs are never changed. Turn it
  off in the Passes panel to get the passes exactly as rendered.
- **Glass can stay a little grainy.** DLSS settles on a fixed pattern in refractive glass, and
  more subframes won't remove it. Steady Glass helps in animations. For a glass-heavy still, an
  ordinary render with OpenImageDenoise may look better.
- **No motion blur.** DLSS frames are rendered without it. Save the Vector pass and add blur in
  the compositor.
- **Stills have a fixed start-up cost.** Saving a snapshot, loading the scene and preparing the
  GPU take a few seconds per render. A quick still can take about as long as F12. Animations
  pay this once per job.
- **Keep your DLSS image when you press F12.** F12 renders into the Render Result slot you're
  looking at, so switch away from the "DLSS" slot first.
- **Working files take space.** Intermediate frames are kept so renders can resume. For an
  animation they live in a `.dlssr` folder next to your output; for a still, in Blender's temp
  folder. Expect tens of megabytes per frame at 2K with several passes, and delete the folder
  once you're happy with the result.
- **Movies resume by re-encoding.** Finished DLSS frames are reused, but the movie file itself is
  written again from the start.

## How it works

Cycles in 5.3 treats DLSS as a viewport denoiser: it resets after every sample, which is useless
for a single F12 render. With Persistent Data on, though, one DLSS instance survives from one
render to the next. DLSSR uses that: it renders each frame as many one-sample renders in a row
and lets DLSS accumulate them, carrying history from frame to frame and resetting at camera
cuts.

Passes come from a second, short render, because most passes only need the first surface a ray
hits. Then a small render engine hands the DLSS image and the passes to Blender as an ordinary
render result. From there it's Blender's own pipeline: compositor, file output, colour
management, stamp and encoding.

## Development

The tests run headless and build their own scenes:

```
blender -b --factory-startup --python tests/scenes.py -- /tmp/dlssr-scenes
blender -b /tmp/dlssr-scenes/moving.blend --python tests/e2e.py -- /tmp/dlssr-out comp
```

`tests/e2e.py` covers `comp`, `multilayer`, `light`, `movie`, `steady`, `scene2` and `still`.

### Releasing

Every push and pull request is built and install-tested on GitHub Actions. To ship a release, set
`version` in `blender_manifest.toml`, then push a matching tag:

```
git tag v1.0.0
git push origin v1.0.0
```

The workflow builds the zip, checks that the tag matches the manifest, and publishes a GitHub
Release with the zip attached.

## License

GPL-3.0-or-later.
