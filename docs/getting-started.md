# Getting started

This page takes you from download to your first finished render.

## What you need

- Blender 5.3 or newer, on Linux or Windows (x64).
- An NVIDIA RTX graphics card with driver 620 or newer.
- A scene that renders with Cycles.

DLSSR runs on the stock Blender from blender.org. You don't need a custom build.

## Install the extension

1. Download `dlssr-<version>.zip` from the
   [Releases page](https://github.com/afterlab/dlssr/releases). Don't unpack it.
2. In Blender, open **Edit → Preferences → Get Extensions**.
3. Open the menu at the top right of that tab and choose **Install from Disk**, then pick the zip.
   You can also drag the zip straight onto the Blender window.

DLSSR is enabled as soon as it is installed. To update, install the newer zip the same way. To
remove it, find DLSSR in the extensions list and uninstall it there.

## Set up your GPU

DLSS runs on the GPU that Cycles renders with, so Cycles has to be set up for your RTX card.

1. Open **Edit → Preferences → System**.
2. Under **Cycles Render Devices**, choose **OptiX** (or CUDA) and tick your RTX card.

DLSSR uses exactly the devices you tick there. If none of them supports DLSS, it tells you so before
it starts (see [Troubleshooting](troubleshooting.md#dlss-is-not-available)).

## Your first still

1. Set **Properties → Render → Render Engine** to **Cycles**.
2. Open the **DLSSR** panel further down the Render properties.
3. Leave **Quality** on **Balanced** and press **Render Image**.

A progress bar appears in the panel and a small ring in the status bar. The render runs inside
your Blender, like F12, and the interface stays live while it works. Press **Esc** or **Stop** to
end it.

When it finishes, the image opens in **Render Result**, in a slot called **DLSS**. Like an F12
still, nothing is written to disk. Use **Image → Save As** to keep it.

## Your first animation

1. In **Output Properties**, set the frame range, an output path and a file format, as you would
   for an F12 animation.
2. In the DLSSR panel, press **Render Animation**.

Frames are written to your output path, in your format, through your compositor. The panel shows
the current stage, the frame, and the time left. **Output Folder** opens the folder the files go to.

## Where to go next

- [Rendering](rendering.md) explains the quality presets, Stop and Resume, and how results are
  shown.
- [Passes and compositing](passes-and-compositing.md) covers render passes and the compositor.
- If something goes wrong, see [Troubleshooting](troubleshooting.md).
