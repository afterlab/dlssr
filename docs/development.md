# Development

DLSSR is a Blender extension written in Python. It has no dependencies beyond what ships with
Blender 5.3.

## Layout

| Path | What it is |
|---|---|
| `__init__.py`, `props.py`, `ui.py`, `ops.py` | The add-on: settings, panels and operators |
| `job.py` | Builds job descriptions, runs jobs in this session (one step per timer tick) or in a background worker |
| `render_result.py` | Shows finished frames in Render Result, slot "DLSS" |
| `worker/` | The renderer: a generator the add-on steps through in this session, or runs straight through in a background Blender |
| `worker/pipeline.py` | One job: the DLSS, passes, denoise, steady and output stages |
| `worker/dlss_sweep.py`, `worker/cycles_dlss.py` | The DLSS subframe renders |
| `worker/passes_sweep.py`, `worker/pass_denoise.py` | The passes render and pass denoising |
| `worker/steady.py` | Steady Glass & Noise |
| `worker/result_engine.py`, `worker/output.py` | Handing frames to Blender's own pipeline |
| `worker/cli.py`, `worker/runner.py` | Command-line front end |
| `tests/` | Headless tests and measurement scripts |
| `scripts/build.py` | Builds and install-tests the extension zip |
| `scripts/make_graphics.py` | Builds the README and docs graphics from benchmark results |
| `docs/`, `assets/` | Documentation and images (not shipped in the zip) |

## Tests

The tests run headless and build their own scenes. They need an RTX card.

```sh
blender -b --factory-startup --python tests/scenes.py -- /tmp/dlssr-scenes
blender -b /tmp/dlssr-scenes/moving.blend --python tests/e2e.py -- /tmp/dlssr-out comp
```

`tests/e2e.py` runs the worker the way the add-on does, on one case at a time:

| Case | What it checks |
|---|---|
| `comp` | PNG frames through a compositor tree (Invert into Group Output), a File Output node (Depth, Normal, a Cryptomatte matte) and View Layer passes |
| `multilayer` | Multilayer EXR output with Depth, Normal, Vector, Cryptomatte and AO |
| `light` | A light pass (Diffuse Direct) and a light group, which render at full cost |
| `movie` | H.264 through Blender's FFmpeg writer |
| `steady` | Steady Glass on a view layer without Vector or Depth; they must not leak into the output |
| `scene2` | A Render Layers node reading a second Cycles scene, alpha-over the main one |
| `still` | A still: no files written, intermediates ready for the Render Result display |

Other scripts in `tests/` are measurement tools: `measure.py` (timing and quality of the DLSS
sweep), `compare.py` (image metrics against a reference), `flicker.py` (temporal flicker of a
region), `tune_steady.py`, `inspect_exr.py`, and `showcase_scene.py` / `showcase.py` for the
[benchmarks](performance.md).

## Building the zip

```sh
python scripts/build.py --blender /path/to/blender
```

With Python 3.11 or newer and only the standard library, this:

1. validates the source with `blender --command extension validate`;
2. builds `dist/dlssr-<version>.zip` with `blender --command extension build`;
3. checks the zip holds the add-on and none of the development files (tests, scripts, docs, assets,
   CI);
4. installs the zip into a throw-away Blender profile, enables it and checks that the panels and
   operators register. This step needs no GPU. Skip it with `--skip-install-test`.

What goes into the zip is set by `paths_exclude_pattern` in `blender_manifest.toml`.

## Graphics

The banner, comparison images, speed chart and the benchmark tables in the README and in
[Performance](performance.md) come from `scripts/make_graphics.py`. It runs on your system Python
(Pillow, numpy, fontTools; OpenEXR for the passes picture) and isn't shipped. See
[Reproducing the numbers](performance.md#reproducing-the-numbers). Don't edit the text between the
`bench:` comment markers by hand; the script replaces it.

## CI and releases

GitHub Actions (`.github/workflows/build.yml`) checks Python syntax, downloads Blender (checking
its SHA-256), and runs `scripts/build.py` on every push to `main`, every pull request and every
`v*` tag. The built zip is kept as a workflow artifact.

To release:

1. Set `version` in `blender_manifest.toml`.
2. Move the `[Unreleased]` notes in `CHANGELOG.md` under the new version and update the links.
3. Commit, then tag and push:

   ```sh
   git tag v1.1.0
   git push origin v1.1.0
   ```

The workflow builds the zip, fails if the tag doesn't match the manifest version, and publishes a
GitHub Release with the zip attached and generated notes.
