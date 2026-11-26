# DLSSR documentation

DLSSR renders final Cycles frames through NVIDIA DLSS Ray Reconstruction in Blender 5.3. These
pages explain how to use it, what it does to your files, and where its limits are.

## Using DLSSR

- [Getting started](getting-started.md): install, set up your GPU, render your first still and
  your first animation.
- [Rendering](rendering.md): stills and animations, quality presets, the Render Result, Stop and
  Resume, and the settings under Advanced.
- [Passes and compositing](passes-and-compositing.md): how View Layer passes, the compositor, File
  Output nodes and multiple view layers work with DLSSR, plus Denoise Passes and the cost of light
  passes.
- [Steady Glass & Noise](steady-glass.md): the optional temporal pass for animations.
- [Render queue](queue.md): render several scenes, frame ranges and cameras in one go.
- [Command line](command-line.md): render without the interface, on a workstation or a farm node.

## Background

- [Performance](performance.md): how fast it is, how close it gets to a long Cycles render, and how
  to reproduce the numbers yourself.
- [How it works](how-it-works.md): what happens between pressing the button and the file on disk.
- [Troubleshooting](troubleshooting.md): error messages, missing files, disk space and Windows notes.
- [Development](development.md): tests, building the zip, CI and releases.
