# Steady Glass & Noise

DLSS cleans most of a frame very well, but inside refractive glass it settles on a faint, fixed
grain. More subframes don't remove it. In a still you hardly notice; in an animation the grain
changes from frame to frame as the camera and objects move, and the glass seems to shimmer.

Steady Glass & Noise calms that shimmer. Turn it on in the header of **DLSSR → Steady Glass &
Noise**. It applies to animations only.

## What it does

After the DLSS frames are rendered, each frame is blended with up to three frames on either side:

1. The neighbours are warped onto the current frame with Cycles' motion vectors (the Vector pass),
   so moving objects line up.
2. A neighbour pixel is only used where its depth agrees with the current frame, so things passing
   in front of each other don't smear.
3. Each neighbour pixel is clamped to the colour range around that pixel in the current frame
   (variance clipping, as in temporal anti-aliasing), which keeps moving edges from ghosting.

Closer frames weigh more than distant ones. **Strength** scales the weight of every neighbour;
at 0 the frame is left as it was.

When we tuned it on our test scenes, it cut glass flicker by about a third (36%), measured with
`tests/flicker.py`, without visible ghosting on moving objects.

## What it costs

- Steady Glass needs the Vector and Depth passes. If your view layer doesn't have them, DLSSR adds
  them to its passes render and leaves them out of your output, so your files don't change shape.
- The blend runs on the CPU after the DLSS stage and adds some time to every frame.
- Frames at the ends of a range have fewer neighbours, so they are steadied a little less.

## When to use it

- Animations with glass, liquids or other refractive materials.
- Shots where faint residual noise crawls from frame to frame.

It does nothing for a still, and it is not a substitute for motion blur.
