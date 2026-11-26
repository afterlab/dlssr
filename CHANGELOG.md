# Changelog

All notable changes to DLSSR are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Denoise Passes (on by default): Ambient Occlusion and light passes go through Blender's Denoise
  node (OpenImageDenoise), guided by Cycles' denoising albedo and normal. Data passes and AOVs
  are never changed. `--no-denoise-passes` turns it off on the command line.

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

[Unreleased]: https://github.com/afterlab/dlssr/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/afterlab/dlssr/releases/tag/v1.0.0
