// No browser required. The alpha raster is stored bottom-up as in WebGL.
import assert from "node:assert/strict";
import {
  contactGap,
  envelope,
  intersectionArea,
  onGlass,
} from "../live2d_maimai/frontend/glove.js";

function mask(x, b, rows) {
  const width = rows[0].length,
    height = rows.length;
  const pixels = new Uint8Array(4 * width * height);
  for (let j = 0; j < height; j++) {
    for (let i = 0; i < width; i++)
      pixels[4 * (width * j + i) + 3] = rows[j][i] === "#" ? 128 : 127;
  }
  return {
    x,
    b,
    width,
    height,
    pixels,
    hull: envelope(pixels, x, b, width, height),
  };
}

const glove = mask(10, 20, ["#####", "#...#", "#...#"]);
const finger = mask(12, 18, ["#"]);
assert.equal(contactGap(glove.hull, [12.5, 17.5]), 0);
assert.equal(intersectionArea(glove, finger), 0);
assert.equal(intersectionArea(glove, mask(10, 19, ["#.#", "#.#"])), 2);
assert.equal(intersectionArea(glove, mask(14, 21, ["##", "##"])), 1);
assert.equal(contactGap(finger.hull, [12, 17]), 0);
assert.equal(contactGap(finger.hull, [16, 22]), 5);
assert.equal(contactGap(mask(0, 0, ["..."]).hull, [0, 0]), 25);
assert.equal(contactGap(finger.hull, [200, 20]), 25);
const other = mask(81, 20, [".##", "##."]);
assert.ok([glove, other].every(({ hull }) => contactGap(hull, [48, 18]) > 24));
assert.ok(contactGap(other.hull, [81, 20]) > 0.5);
const track = [
  [0, 1, "off"],
  [1, 1, "tap"],
  [1, 2, "touch"],
  [2, 2, "tap"],
  [2, 3, "off"],
  [3, 3, "tap"],
];
for (const t of [1, 1.5, 2]) assert.equal(onGlass(track, t), true);
for (const t of [0.999, 2.01, 3]) assert.equal(onGlass(track, t), false);
