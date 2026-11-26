# Command line

The same renderer that the add-on starts in the background can be run by hand, without the
interface: on a workstation, over SSH, or on a render node. It renders one scene and view layer as
an animation and writes through Blender's own output pipeline, exactly like **Render Animation**.

## Running it

Point Blender's `--python` at `worker/runner.py` inside DLSSR, and put DLSSR's options after
`--`:

```sh
# Linux
blender -b shot.blend --python ~/.config/blender/5.3/extensions/user_default/dlssr/worker/runner.py -- \
    --frames 1-120 --subframes 48 --steady
```

```bat
:: Windows
blender.exe -b shot.blend --python "%APPDATA%\Blender Foundation\Blender\5.3\extensions\user_default\dlssr\worker\runner.py" -- --frames 1-120 --subframes 48 --steady
```

Those are the default places Blender installs extensions to. A clone of this repository works just
as well: `--python /path/to/dlssr/worker/runner.py`. The extension doesn't need to be enabled.

Device settings come from the options below, not from your preferences. Everything else (passes,
compositor, output format, colour management) comes from the .blend file.

## Options

| Option | Default | What it does |
|---|---|---|
| `--scene NAME` | the file's active scene | Scene to render |
| `--view-layer NAME` | the scene's first view layer | View layer to use when Render Single Layer is on. Otherwise every enabled view layer renders. |
| `--frames SPEC` | the scene's range and step | Frames to render, for example `1-120` or `1,5,9-12` |
| `--subframes N` | 48 | DLSS subframes per frame (Draft 16, Balanced 48, High 128) |
| `--guides basic\|full` | basic | DLSS inputs: `basic` is albedo and normal, `full` adds specular albedo, roughness, depth and motion vectors |
| `--out PATH` | the scene's output path | Output path, as in Output Properties. `#` sets the frame number padding; without it, a four-digit frame number is added. |
| `--device-type OPTIX\|CUDA` | OPTIX | Cycles backend. Every device of that type is used. |
| `--pass-samples N` | 16 | Samples for the passes render (AO uses at least 32) |
| `--steady` | off | Turn on [Steady Glass & Noise](steady-glass.md) |
| `--no-denoise-passes` | denoise on | Leave AO and light passes as rendered |
| `--work DIR` | `.dlssr` next to the output | Folder for intermediate frames |
| `--job FILE` | | Run a JSON job file, as the add-on does. The format is internal and can change between versions. |

The scene's **Overwrite** setting is honoured: with it off, frames that already exist are skipped.
`{camera}` is not replaced on the command line; use the queue in the add-on for per-camera paths,
or pass a different `--out` per run.

## Progress and exit code

Progress is printed to standard output as single lines that start with `DLSSR `, followed by JSON:

```
DLSSR {"event":"stage","name":"dlss","msg":"DLSS: 120 frame(s), 48 subframes each", ...}
DLSSR {"event":"frame","stage":"dlss","frame":1,"index":1,"count":120,"eta":..., ...}
DLSSR {"event":"done","final":"/renders/shot_0120.exr", ...}
```

Every event has `t`, the seconds since the worker started; `frame` events carry `eta`, the
estimated seconds left in the current stage.

Events are `start`, `stage`, `subframe`, `frame`, `log`, `warning`, `error` and `done`.
Blender's own output is mixed in, so filter on the `DLSSR ` prefix.

The process exits with 0 on success and 1 on any error. The error is also printed as an `error`
event with the message and the Python traceback.

## Resuming on the command line

Intermediate frames are kept in the work folder. A command-line run always starts clean, like a new
render in the add-on. To pick up where a run stopped, render only the missing frames with
`--frames`, or turn **Overwrite** off in the file so finished frames are skipped.
