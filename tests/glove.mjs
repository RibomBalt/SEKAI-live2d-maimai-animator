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

// The audit must read the actual hand meshes. A plausible control track
// with an offset or invisible finger cannot stand in for painted contact.
import { buttonAudit } from "../live2d_maimai/frontend/contact.js";

function keyCheck(mode = "middle", opacity = 1, palmY = -1) {
  const binding = { vertex: 0, middle_vertex: 1 };
  const config = {
    arms: [binding, binding],
    button_contact: mode,
    cabinet: { body_scale: 10, body_origin_y: 400 },
  };
  const hand_states = {
    R: [
      [1, 1, "tap"],
      [1.2, 1.8, "tap"],
    ],
    L: [[1, 1.4, "touch"]],
  };
  const rig = {
    hands: [0, 1],
    armLayers: [{ padSpan: 30 }, { padSpan: 30 }],
    projected: [
      [5, palmY, 5, 2],
      [0, 0, 0, 3],
    ],
    model: { drawables: { opacities: [opacity, 1] } },
  };
  return buttonAudit({ data: { config, hand_states }, rig });
}

for (const [mode, y] of [
  ["middle", 380],
  ["palm", 410],
]) {
  const probe = keyCheck(mode);
  probe.measure(1, [1010, y]);
  assert.equal(probe.report().passed, false);
  probe.measure(1.1, [0, 0]);
  probe.measure(1.3, [1010, y]);
  assert.equal(probe.report().passed, true);
  probe.measure(1.7, [1010, y + 5]);
  assert.equal(probe.report().passed, false);
  assert.equal(probe.report().maximum_px, 5);
}
const hiddenKey = keyCheck("middle", 0);
hiddenKey.measure(1, [1010, 380]);
hiddenKey.measure(1.3, [1010, 380]);
assert.equal(hiddenKey.report().passed, false);
assert.equal(hiddenKey.report().hidden, 2);

// A glove shrunk toward the correct fingertip can pass the marker check.
const shortGlove = keyCheck("middle", 1, 0.5);
shortGlove.measure(1, [1010, 380]);
shortGlove.measure(1.3, [1010, 380]);
const audit = shortGlove.report();
assert.equal(audit.maximum_px, 0);
assert.equal(audit.hands[0].palm_to_finger.minimum_px, 15);
assert.equal(audit.hands[0].palm_to_finger.neutral_px, 30);
assert.equal(audit.hands[1].palm_to_finger.samples, 2);
assert.equal(audit.passed, false);
