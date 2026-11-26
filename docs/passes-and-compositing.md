# Passes and compositing

DLSSR doesn't have its own pass settings or output nodes. It renders what your scene asks for and
hands it to Blender's own pipeline. If a setup works with F12, it should work with DLSSR.

## View Layer passes

Passes come from **Properties → View Layer → Passes**, exactly as you set them: data passes, light
passes, Cryptomatte, shader AOVs and light groups.

- The **Combined** image (and **Noisy Image**, if enabled) comes from DLSS.
- Every other pass comes from a second, ordinary Cycles render of the same frame.
- Cryptomatte manifests are carried into the output, so Cryptomatte nodes and EXR readers work.

The **Passes** sub-panel under DLSSR lists what will be rendered for each view layer, which passes
will be denoised, and any light passes (in red, because they are expensive). **Edit View Layer
Passes** jumps to the View Layer tab.

### Pass Samples and AO Samples

Most passes only need the first surface a ray hits, so DLSSR renders them with no light bounces at
**Pass Samples** (default 16).

- Depth, Position and the index passes are exact at 1 sample. More samples smooth their edges.
- When the Ambient Occlusion pass is on, at least **AO Samples** (default 32) are used.

## The compositor

If **Compositing** is on in Output Properties → Post Processing, your compositor node tree runs for
every frame, exactly as it does for F12.

- The image that is saved comes from the tree's **Group Output** node. If the tree has no output,
  Blender has nothing to save; see [Troubleshooting](troubleshooting.md#nothing-is-written).
- Render Layers nodes offer the same sockets as with Cycles.
- For stills, the compositor runs in your Blender session, so you can change nodes after the render
  and see the result update in Render Result.

## File Output nodes

File Output nodes write their files during an animation render, as they do for F12, in the format
set on the node. Multilayer EXR, single images and any number of inputs work.

Paths resolve as with F12:

- `//` means the folder of your .blend file, even though the render runs from a snapshot saved
  elsewhere.
- `{blend_name}` and Blender's other path variables resolve to your file's name.

## Render Layers from another scene

A Render Layers node can read another scene, for example to composite a separate foreground pass.

- If that scene uses Cycles, DLSSR renders it through DLSS too, with its own passes.
- If it uses another engine (such as EEVEE), it renders normally, as with F12.
- Nodes inside node groups are found; muted nodes are ignored.

## Multiple view layers

Every view layer with **Use for Rendering** on is rendered, each through DLSS with its own passes.
With **Render Single Layer** on (View Layer Properties → View Layer), only the active view layer is
rendered.

## Denoise Passes

Cycles only denoises the Combined image, so Ambient Occlusion and light passes come out grainy. A
compositor setup that multiplies AO into the picture brings that grain straight back.

With **Denoise Passes** on (the default, in the Passes sub-panel), DLSSR runs those passes through
Blender's own Denoise node (OpenImageDenoise), guided by Cycles' denoising albedo and normal.

- Denoised: Ambient Occlusion, every light pass and light groups.
- Never touched: data passes (Depth, Normal, Vector, Position, UV, indexes, Cryptomatte) and AOVs.
- The passes as rendered are kept in the working folder; the denoised copies are what your
  compositor and output receive.

Turn it off to get every pass exactly as Cycles rendered it. On the command line, use
`--no-denoise-passes`.

## Light passes cost a full render

Some passes need real light bounces: Diffuse, Glossy and Transmission Direct and Indirect, Volume
Direct and Indirect, Shadow Catcher, and light groups.

If a view layer has any of them on, its passes render uses the scene's own samples and bounce
settings. The passes come out correct, but that view layer loses most of the DLSS speed-up,
because it now costs about as much as a normal Cycles render plus the DLSS render. The Passes
sub-panel lists these passes in red.

Cheap passes, by contrast: Depth, Mist, Normal, Position, UV, Vector, Object and Material Index,
Cryptomatte, Diffuse/Glossy/Transmission Color, Ambient Occlusion, Emission, Environment and AOVs.

If you only need a light pass now and then, keep it on a separate view layer, or turn it off for
the DLSS render and render it with F12 when you need it.

## Output formats

Everything in Output Properties applies: PNG, JPEG, TIFF, OpenEXR, multilayer EXR with all passes,
and FFmpeg movies with sound, with your colour management, dithering and stamp. DLSSR uses
Blender's own writers for all of them.
