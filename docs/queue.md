# Render queue

The queue renders several jobs one after another: different scenes, view layers, frame ranges,
output paths or cameras, from one file. Open **DLSSR → Queue**.

## Adding jobs

Press **+** to add a job. It starts with the current scene, the active view layer and the scene's
frame range. Select a job in the list to edit it:

| Setting | What it does |
|---|---|
| Scene | The scene to render. Each scene uses its own render and output settings. |
| View Layer | The view layer to use when Render Single Layer is on. |
| Camera | **Scene Camera** follows the scene camera and its camera markers. **One Camera** renders a camera you pick. **All Cameras** renders the job once per camera in the scene. |
| Scene Range | On: the scene's frame range. Off: the Start and End you set. |
| Output | An output path for this job. Empty: the scene's output path. |
| Quality | **Scene Setting** uses the scene's DLSSR quality, or pick a preset for this job. |

The checkbox next to each job turns it on or off. The arrows reorder jobs. **−** removes the
selected one.

## One file per camera

Put `{camera}` in the output path and it is replaced by the camera's name. With **All Cameras**,
that gives each camera its own files:

```
//renders/{camera}/shot_####.exr
```

Without `{camera}`, cameras rendered to the same path overwrite each other.

With **One Camera** or **All Cameras**, the chosen camera is used for the whole range and camera
markers are ignored.

## Running the queue

Press **Render Queue**. Every enabled job renders as an animation, in list order, where
**Advanced → Render In** says (this session or a background Blender). The progress bar shows the
current job.

- With Render In set to Background, all jobs render from one snapshot of the file, taken when you
  press the button.
- **Stop** stops the whole queue. **Resume** continues with the job that was interrupted and the
  ones after it.
- If a job fails, the queue stops there, and Resume can pick it up after you fix the cause.

Every job needs an output path, either its own or the scene's.
