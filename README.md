# One Image: The Fridge at 3 A.M.

[![make.fun · u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d?utm_source=github&utm_medium=readme&utm_campaign=u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)
[![rank](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/Buruhcrypto777/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/rank.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)
[![reward](https://make.fun/badge/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/Buruhcrypto777/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d/reward.svg)](https://make.fun/bounty/u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d?utm_source=github&utm_medium=readme&utm_campaign=u-nenkmaulana98-ops-one-image-the-fridge-at-3-a-m-fff7da1d)

## The scene

The house is asleep, the fridge bulb is on, and the food is holding its
secret limbo contest. A ketchup bottle and a mustard bottle hold a long
carrot up as the limbo bar while a sausage bends its whole body
backwards to shuffle underneath it — teeth clenched, sweat flying. A
pickle and a wedge of cheese cheer from the front corners of the shelf,
party bunting and confetti hang overhead, a sleepy egg watches from its
carton on the shelf above, and a little wall clock reads exactly 3:00.
No words carry the joke: two tall bottles, one orange bar and one arched
sausage tell the story at thumbnail size.

## How it is made

`main.py` is pure Python standard library — no Pillow, no numpy. It
draws the picture into an in-memory RGB framebuffer with a small
hand-written rasterizer (rectangles, rounded rectangles, ellipses,
scanline polygons, thick round-capped lines and thick Bezier strokes,
with manual alpha blending for the bulb glow, spotlight and shadows),
then writes the result with a hand-rolled PNG encoder (`zlib` +
`struct`, filter 0 on every scanline). The output is deterministic:
repeated runs produce a byte-identical file.

## Run it

```sh
python3 main.py
```

This writes `entry.png` (1024×1024 PNG) to `$OUTPUT_DIR`, which defaults
to `/output`. To write somewhere else:

```sh
OUTPUT_DIR=/tmp/out-fridge python3 main.py
```

The output folder is created automatically if it does not exist.

New to make.fun? Start here: https://make.fun/r/1dmvtzwc
