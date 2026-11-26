# Rendering

Everything starts in **Properties → Render → DLSSR**. The panel is shown whenever the render engine
is Cycles.

## Quality presets

**Quality** sets how many DLSS subframes build each frame. Each subframe is a one-sample Cycles
render, and DLSS accumulates them into a clean image.

| Preset | Subframes | Use it for |
|---|--:|---|
| Draft | 16 | Quick previews and look development |
| Balanced | 48 | The default, and what the [benchmarks](performance.md) use |
| High | 128 | Final frames where you want the most settled image |
| Custom | 1 to 4096 | Any count you choose |

Time per frame grows roughly with the subframe count. The scene's own Cycles sample count and noise
threshold don't affect the DLSS image, because every subframe is a single sample. They still apply
to [light passes](passes-and-compositing.md#light-passes-cost-a-full-render).

More subframes help noise in diffuse and glossy areas. They don't remove the faint grain DLSS
settles on inside refractive glass; [Steady Glass](steady-glass.md) is the tool for that in
animations.

## Stills

**Render Image** renders the current frame of the active scene and view layer.

- The result appears in Render Result, slot "DLSS". No file is written, just as with F12. Use
  **Image → Save As** to keep it.
- Working files go to a `dlssr` folder in Blender's temp folder, unless you set a Work Folder
  under Advanced.
- Every still starts from scratch.

The first subframe prepares the scene (geometry, textures, GPU), as the start of an F12 render
does; the panel says "preparing the scene" meanwhile. On a heavy scene that can take a while.

## Animations

**Render Animation** renders the scene's frame range, honouring **Frame Step**.

- Files go to the output path from Output Properties, in the format set there: image sequences,
  multilayer EXR, or a movie through FFmpeg with sound. An output path is required.
- Your compositor, File Output nodes, the sequencer, colour management, dithering and stamp all run
  as they do for F12.
- DLSS keeps its history from one frame to the next, which is part of why frames come out clean.
  History is reset when the camera object changes (camera markers) and when frames are not
  consecutive.
- If the range starts after the scene's first frame, DLSSR first renders the frame before it, only
  to prime DLSS history, so the first saved frame is as clean as the rest.
- With **Overwrite** off (Output Properties → Output), frames that already exist are skipped. This
  applies to image sequences only.
- Movies need an evenly spaced frame range.

Working files go to a `.dlssr` folder next to your output, unless you set a Work Folder under
Advanced. They make Resume possible; see [Troubleshooting](troubleshooting.md#working-files-take-space)
for when to delete them.

## Seeing the result

Each finished frame is shown in **Render Result**, in a slot called **DLSS**. It has been through
your compositor in this Blender session, so you can keep adjusting compositor nodes afterwards, as
you would after F12. All passes are in the Render Result pass menu.

DLSSR follows **Preferences → Interface → Editors → Temporary Editors → Render In** (Render Display
Type):

- If an Image Editor is open, the result is shown there.
- With **Keep User Interface**, DLSSR never opens a new window. With no Image Editor open, it takes
  over the largest 3D Viewport; press **Esc** to go back.
- Otherwise Blender's usual behaviour applies.

**Show Result** in the panel brings the image back at any time.

> F12 renders into the Render Result slot you are looking at. Switch away from the "DLSS" slot
> before pressing F12 if you want to keep the DLSS image.

## Stop and Resume

**Stop** ends the render at once. Every finished frame is kept.

**Resume** continues where the render stopped. In this session it continues with the scene as it
is now; a Background render resumes from the snapshot taken when it started.

Pressing **Render Image** or **Render Animation** always starts from scratch and discards
unfinished work, so a new render never mixes old and new frames.

A movie can't be appended to. On Resume, finished DLSS frames are reused, but the movie file itself
is encoded again from the first frame.

## While it renders

**Advanced → Render In** picks where the render runs.

**This Session** (default) renders inside your open Blender, like F12, on the scene that is
already loaded: no second copy in memory and no load time. Blender stays responsive between
subframes: you can look around, scrub panels and watch Render Result.

- During the render the scene carries temporary settings (one sample, the DLSS denoiser, passes
  off). They are all put back when it ends or stops.
- **Esc** or **Stop** ends the render. The Undo, Redo, Save, Open, New and Quit shortcuts and F12
  are held back while it runs; using Undo, Save or Open from a menu stops the render first. Auto
  Save pauses until it is done.
- Edits you make while it renders apply to the frames still to come, as they would during an F12
  animation.

**Background** renders in a separate background Blender started from a snapshot of your file. You
can keep working normally and edits don't affect the render, but the file is loaded a second time:
it needs memory for two copies of the scene, plus the time to load it. Use it for lighter scenes
when you want to keep editing.

- Unsaved generated images (painted textures you haven't saved) can't be part of the snapshot.
  DLSSR lists them in the panel when you start. Save them first if the render needs them.

Only one DLSSR render runs at a time.

## Motion blur

DLSS frames are rendered without motion blur. If your shot needs it, enable the **Vector** pass
(View Layer → Passes → Data) and add blur in the compositor with the Vector Blur node.

## Advanced

- **Render In.** **This Session** (the default) or **Background**; see
  [While it renders](#while-it-renders).
- **DLSS Inputs.** **Albedo + Normal** (the default) is the fastest and matched Full in our tests.
  **Full** also gives DLSS specular albedo, roughness, depth and motion vectors.
- **Work Folder.** Where intermediate frames go. Empty means a `.dlssr` folder next to the output
  for animations, and Blender's temp folder for stills.

## What isn't supported

DLSSR checks these before it starts and tells you which one applies:

- Render engines other than Cycles
- Stereoscopy / multiview
- Non-square pixels (Pixel Aspect X and Y must match)
- Outputs smaller than 32 px or larger than 8192 px on a side
- A scene without a camera
