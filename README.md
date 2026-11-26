<p align="center">
  <img src="assets/banner.svg" alt="DLSSR: final Cycles renders through NVIDIA DLSS Ray Reconstruction" width="100%">
</p>

<p align="center">
  <a href="https://github.com/afterlab/dlssr/releases/latest"><img src="https://shieldcn.dev/github/release/afterlab/dlssr.svg?variant=default&color=ffffff&labelColor=0a0a0b&labelTextColor=f2f2f2&font=geist-mono&split=true&size=sm" alt="Latest release"></a>
  <a href="https://github.com/afterlab/dlssr/actions/workflows/build.yml"><img src="https://shieldcn.dev/github/ci/afterlab/dlssr.svg?workflow=build.yml&font=geist-mono&split=true&size=sm&variant=default&gradient=0a0a0b,0a0a0b&labelTextColor=f2f2f2&valueColor=f2f2f2" alt="Build"></a>
  <a href="LICENSE"><img src="https://shieldcn.dev/github/license/afterlab/dlssr.svg?variant=default&color=ffffff&labelColor=0a0a0b&labelTextColor=f2f2f2&font=geist-mono&split=true&size=sm" alt="License"></a>
  <img src="https://shieldcn.dev/badge/blender-5.3%2B-ffffff.svg?variant=default&color=ffffff&labelColor=0a0a0b&labelTextColor=f2f2f2&font=geist-mono&split=true&size=sm" alt="Blender 5.3+">
  <img src="https://shieldcn.dev/badge/GPU-NVIDIA%20RTX-ffffff.svg?variant=default&color=ffffff&labelColor=0a0a0b&labelTextColor=f2f2f2&font=geist-mono&split=true&size=sm" alt="NVIDIA RTX">
  <img src="https://shieldcn.dev/badge/platform-Linux%20%7C%20Windows-ffffff.svg?variant=default&color=ffffff&labelColor=0a0a0b&labelTextColor=f2f2f2&font=geist-mono&split=true&size=sm" alt="Linux | Windows">
</p>

<p align="center">
  <a href="docs/README.md">Documentation</a>
  &nbsp;·&nbsp;
  <a href="#install">Install</a>
  &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
  &nbsp;·&nbsp;
  <a href="https://github.com/afterlab/dlssr/releases">Releases</a>
</p>

---

Blender 5.3 ships NVIDIA's DLSS Ray Reconstruction, but only for the viewport. DLSSR brings it to
final renders: stills, animations and movies, on stock Blender. Your passes, compositor, File
Output nodes and output settings work exactly as they do with F12, and the render runs inside your
open Blender on the scene that is already loaded, so it needs no more memory than F12.

<p align="center">
  <img src="docs/images/compare.jpg" alt="The showcase scene split down the middle: Cycles at Blender's default settings on the left, DLSSR on the right">
</p>
<p align="center"><sub>Same scene, frame and GPU. Left: Cycles at Blender's default settings. Right: DLSSR Balanced.
<a href="docs/performance.md">100% crops, the full table and the method</a>.</sub></p>

## Speed and quality

<p align="center">
  <img src="docs/images/speed.svg" alt="Seconds per frame on the showcase scene for Cycles defaults, Cycles at fixed samples and DLSSR, with the speed-up and the error against the Cycles defaults image">
</p>

<!-- bench:summary -->
**Showcase scene** (1920x1080, NVIDIA GeForce RTX 4090): DLSSR Balanced takes **3.00 s** per frame, **16.6x faster** than Cycles at its defaults (49.7 s). Cycles 32 spp with OpenImageDenoise takes about as long (3.34 s) and lands **closer** to the defaults image (RMSE 0.0158 against DLSSR's 0.0337).
<!-- /bench:summary -->

DLSSR is much faster than Cycles at its default quality settings, and it gets there through the
normal render pipeline. It is not free detail, though: DLSS smooths very fine strands such as fur,
and refractive glass keeps a faint grain. A short Cycles render with OpenImageDenoise is a fair
alternative, so compare both on your own shot. [Performance](docs/performance.md) has the full
table, the crops and how to reproduce every number.

## What you get

- **Clean frames in seconds.** Each frame is built from a few dozen one-sample renders that DLSS
  accumulates, as it does in the viewport, with history carried from frame to frame.
- **Your pipeline, unchanged.** Passes from View Layer → Passes, the compositor, File Output nodes,
  the sequencer, every output format, FFmpeg with sound, colour management and stamp.
- **A live Render Result.** The image lands in a Render Result slot called "DLSS", composited in
  your session, so you can keep adjusting compositor nodes afterwards.
- **Clean passes.** Denoise Passes (on by default) runs Ambient Occlusion and light passes through
  OpenImageDenoise. Data passes are never touched.
- **Steady Glass & Noise.** An optional temporal pass that calms glass flicker in animations.
- **A render queue.** Scenes, view layers, frame ranges and cameras, with `{camera}` in the path.
- **Stop and Resume.** Finished frames are kept. A command-line renderer is included too.

## Requirements

- Blender 5.3 or newer, Linux or Windows (x64)
- The Cycles render engine
- An NVIDIA RTX card with driver 620 or newer, enabled in Preferences → System (OptiX or CUDA)
- Square pixels, and between 32 and 8192 px per side

## Install

1. Download `dlssr-<version>.zip` from [Releases](https://github.com/afterlab/dlssr/releases).
2. In Blender, open Edit → Preferences → Get Extensions, open the menu at the top right and choose
   **Install from Disk**. Pick the zip. (Dragging the zip onto Blender works too.)

## Quick start

1. Set the render engine to Cycles and open **Properties → Render → DLSSR**.
2. Pick a **Quality**: Draft, Balanced or High.
3. Press **Render Image** or **Render Animation**. Stills appear in Render Result, slot "DLSS".
   Animations are written to your output path, in your format.

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | Install, set up the GPU, first still and first animation |
| [Rendering](docs/rendering.md) | Stills, animations, quality presets, the Render Result, Stop and Resume |
| [Passes and compositing](docs/passes-and-compositing.md) | View layer passes, compositor, File Output, Denoise Passes, light passes |
| [Steady Glass & Noise](docs/steady-glass.md) | Calming flicker on glass and noise in animations |
| [Render queue](docs/queue.md) | Several scenes, ranges and cameras in one go |
| [Command line](docs/command-line.md) | Rendering without the interface, every flag |
| [Performance](docs/performance.md) | Benchmark method, full results, how to reproduce them |
| [How it works](docs/how-it-works.md) | What happens between the button and the file |
| [Troubleshooting](docs/troubleshooting.md) | Errors, missing files, disk space, Windows notes |
| [Development](docs/development.md) | Tests, building the zip, CI and releases |

## Limitations

- **Glass keeps a little grain.** More subframes won't remove it. Steady Glass helps in animations.
  [More](docs/steady-glass.md)
- **Very fine hair and fur get smoothed.** DLSS softens single strands.
  [More](docs/performance.md#what-the-numbers-mean)
- **No motion blur.** Save the Vector pass and add blur in the compositor.
  [More](docs/rendering.md#motion-blur)
- **Light passes cost a full render.** Diffuse, Glossy, Transmission, Volume, Shadow Catcher and
  light groups render at the scene's own samples. [More](docs/passes-and-compositing.md#light-passes-cost-a-full-render)
- **Undo and saving wait while it renders.** The scene carries temporary render settings during a
  render, so Undo, Save and Open stop it first. Esc stops it. [More](docs/rendering.md#while-it-renders)

## License

DLSSR is free software under the [GNU General Public License v3.0 or later](LICENSE).
NVIDIA and DLSS are trademarks of NVIDIA Corporation. DLSSR is not made or endorsed by NVIDIA or
the Blender Foundation.
