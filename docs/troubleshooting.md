# Troubleshooting

When something fails, the DLSSR panel shows the error. For a render in this session, Blender's
console has the full message. For a Background render, the full output of the background Blender
is in `worker.log` in the working folder (see [How it works](how-it-works.md#the-working-folder)).

## The machine runs out of memory

A Background render loads the file a second time, so it needs memory for two copies of the scene.
Set **Advanced → Render In** to **This Session** (the default), which renders on the copy that is
already loaded, like F12.

## DLSS is not available

> No enabled GPU supports DLSS (RTX card and NVIDIA driver 620 or newer)

- Check that your card is an NVIDIA RTX model and that the driver is version 620 or newer.
- Open **Preferences → System → Cycles Render Devices**, choose **OptiX** or **CUDA**, and tick the
  RTX card. If several cards are ticked, at least one of them must support DLSS.
- Check that DLSS works in the viewport: set the viewport denoiser to DLSS in Render Properties →
  Sampling → Viewport. If it doesn't work there, DLSSR can't use it either.

> Set Preferences > System > Cycles Render Devices to OptiX or CUDA and enable your RTX GPU
>
> No OPTIX device is enabled in Preferences > System

DLSSR renders on the devices ticked in Preferences. HIP, oneAPI, Metal and CPU-only setups can't
run DLSS.

> This Blender build has no DLSS support

The Blender build itself was compiled without DLSS. Use an official Blender 5.3 build from
blender.org.

## Nothing is written

> Blender did not write N frame(s), first: ...

DLSSR hands the frames to Blender, and Blender decides what to save. Check what Blender would do
with F12:

- **Compositing is on but the tree has no Group Output.** With Compositing on (Output Properties →
  Post Processing), the saved image comes from the compositor's **Group Output** node. Add one and
  connect your final image to it, or turn Compositing off.
- **The output path points somewhere unexpected.** `//` is relative to the .blend file. An
  unsaved file has no folder, so use an absolute path.
- **Overwrite is off** and the frames already exist, so they were skipped on purpose.
- **File Output nodes** write only during animations. Stills are kept in Render Result.

> Set an output path (Output Properties > Output)

Animations need an output path, either the scene's or the queue job's.

## A pass is missing

> pass 'X' was not rendered

The compositor or output asked for a pass that the passes render didn't produce. Enable it in
View Layer → Passes, and check that the view layer is the one being rendered.

## Working files take space

Intermediate frames are kept so a render can be resumed. They are float EXRs, one or more per frame
(DLSS, passes, denoised passes, Steady Glass), and with several passes they add up quickly at high
resolutions.

- Animations keep them in a `.dlssr` folder next to your output.
- Stills keep them in a `dlssr` folder in Blender's temp folder.
- Set **Advanced → Work Folder** to put them on a bigger or faster disk.

Once you are happy with a render, delete the `.dlssr` folder. It is never needed to open or use
your output. If a render fails with a write error, check the free space on the disk that holds the
working folder, not just the one that holds the output.

## The render failed partway

> Worker failed: ...

The panel shows the last lines of the worker's output; `worker.log` has all of it. Fix the cause and
press **Resume**: finished frames are kept.

## The DLSS image disappeared

F12 renders into the Render Result slot you are looking at. If you pressed F12 while the "DLSS"
slot was showing, it was replaced. Switch slots before pressing F12, or render the still again.

## My 3D Viewport turned into an image

With Render Display Type set to **Keep User Interface** and no Image Editor open, DLSSR shows the
result by taking over the 3D Viewport. Press **Esc** to go back. Open an Image Editor somewhere in
your layout and DLSSR will use that instead.

## Some textures are missing in the render

> Unsaved generated images are not included: ...

The worker renders a saved copy of your file. Painted or generated images that haven't been saved
aren't part of it. Save them (Image → Save) and render again.

## Other messages

| Message | Meaning |
|---|---|
| A DLSS render is already running | Only one render runs at a time. Stop it or wait. |
| DLSS Render needs the Cycles render engine | Switch the render engine to Cycles. |
| Stereoscopy / multiview is not supported | Turn off Stereoscopy in Output Properties. |
| Non-square pixels are not supported | Set Pixel Aspect X and Y to the same value. |
| Output ... is larger than 8192 px per side | Lower the resolution or the percentage. |
| Output must be at least 32 px per side | Raise the resolution or the percentage. |
| Scene '...' has no camera | Add a camera and make it the scene camera. |
| Movie output needs an evenly spaced frame range | Render a plain range, or write an image sequence and encode it afterwards. |
| No view layer is enabled for rendering | Turn on Use for Rendering on at least one view layer. |
| The queue has no enabled jobs | Tick at least one job in the queue. |

## Windows notes

- The background Blender runs without a console window. Its output is in `worker.log`.
- Scene and view layer names are made safe for folder names (and shortened) in the working
  folder, so any name works.
- If you hit errors about paths that are too long, set **Advanced → Work Folder** to a short path
  such as `D:\dlssr-work`.
- On the command line, use `blender.exe` and the extension's path under `%APPDATA%`; see
  [Command line](command-line.md).
