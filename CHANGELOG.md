# Changelog

All notable changes to DLSSR are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.0] - 2026-11-26

### Added

- Render In (Advanced): **This Session** (new default) renders in the open Blender, like F12, on
  the data that is already loaded: no second copy of the file in memory and no load time. The
  interface stays live between subframes; Esc or Stop ends the render, and Undo, saving, opening
  files and Auto Save wait until it is done (doing one of them from a menu stops the render
  first, with every setting put back). **Background** keeps the previous behaviour.
- "Preparing the scene" status while the first render syncs a heavy scene, instead of 0%.
- Docs updated for Render In.

### Fixed

- Settings that change other settings (the output format and its colour depth) were restored in
  the wrong order: 8-bit PNG output could come out as 16-bit.

## [1.1.1] - 2026-11-26

### Fixed

- Windows: rendering failed with "Cannot open file ... for writing" when the output path had no
  drive letter (Blender's default `/tmp/`). Every path is now resolved to a full path up front,
  the same way F12 resolves it (a driveless path goes on the drive Blender runs from).

## [1.1.0] - 2026-11-26

### Added

- Denoise Passes (on by default): Ambient Occlusion and light passes go through Blender's Denoise
  node (OpenImageDenoise), guided by Cycles' denoising albedo and normal. Data passes and AOVs
  are never changed. `--no-denoise-passes` turns it off on the command line.
- Documentation in `docs/`: getting started, rendering, passes and compositing, Steady Glass,
  the queue, the command line, performance, how it works, troubleshooting and development.
- A showcase scene (`docs/showcase/showcase.blend`, built by `tests/showcase_scene.py`) and a
  benchmark script (`tests/showcase.py`) that times Cycles and DLSSR on it, plus
  `scripts/make_graphics.py`, which builds the README graphics and benchmark tables from the
  results.
- The `LICENSE` file (GPL-3.0-or-later), included in the extension zip.

### Fixed

- Steady Glass failed with "Vector pass missing" when Blender wrote the passes file as a
  single-part EXR.

## [1.0.0] - 2026-11-26

### Added

- Final Cycles renders through NVIDIA DLSS Ray Reconstruction on stock Blender 5.3: stills,
  animations and movies. Each frame accumulates a set number of one-sample renders in one
  persistent DLSS instance, with history carried across frames and reset at camera cuts and
  frame gaps.
- Quality presets: Draft (16 subframes), Balanced (48), High (128) and Custom.
- Rendering in a background Blender started from a snapshot of the file, so the interface stays
  usable, with a live progress bar, time remaining, Stop and Resume.
- Passes taken from View Layer → Passes, including AOVs, Cryptomatte (with its manifest) and
  light groups. Data, mask and colour passes come from a short no-bounce render; light passes
  render at the scene's own samples and bounces.
- Output through Blender's own render pipeline: the compositor tree, Composite / Group Output,
  File Output nodes, the sequencer, the scene's output path and format, multilayer EXR, FFmpeg
  movies with audio, colour management, dithering and stamp.
- Render Layers nodes that read another Cycles scene render that scene through DLSS too; every
  enabled view layer is rendered.
- Results shown in Render Result, slot "DLSS", composited in the open session so compositor
  changes apply afterwards. Respects Render Display Type: no new window with "Keep User
  Interface".
- Steady Glass & Noise for animations: motion-aligned, depth-checked blending with neighbouring
  frames to calm glass flicker.
- Render queue with per-job scene, view layer, frame range, output path and camera (scene
  camera, one camera or every camera, with `{camera}` in the output path).
- `{blend_name}` and `//` paths in output and File Output nodes resolve as with F12.
- Command-line rendering via `worker/runner.py`.
- Linux and Windows (x64) support.
- `scripts/build.py` to build the extension zip with Blender's own builder and install-test
  it, and a GitHub Actions workflow that builds every push and publishes releases from `v*`
  tags.

[Unreleased]: https://github.com/afterlab/dlssr/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/afterlab/dlssr/compare/v1.1.1...v1.2.0
[1.1.1]: https://github.com/afterlab/dlssr/compare/v1.1.0...v1.1.1
[1.1.0]: https://github.com/afterlab/dlssr/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/afterlab/dlssr/releases/tag/v1.0.0
