// One convex contact surface per glove. Keep the original raster for
// occlusion and collision checks: the space between two hands stays empty.
function cross([x, y], [a, b], [u, v]) {
  return (a - x) * (v - y) - (b - y) * (u - x);
}

function append(chain, point) {
  while (chain.length > 1 && cross(chain.at(-2), chain.at(-1), point) <= 0)
    chain.pop();
  chain.push(point);
}

// WebGL pixels are stored bottom up. The leftmost and rightmost occupied
// cells of each scanline suffice to construct the hull of all pixel cells.
export function envelope(bytes, left, bottom, width, height) {
  const east = [],
    west = [];
  for (let j = 0; j < height; j++) {
    const row = j * width;
    let a = 0,
      b = width - 1;
    while (a < width && bytes[(row + a) * 4 + 3] < 128) a++;
    if (a === width) continue;
    while (b > a && bytes[(row + b) * 4 + 3] < 128) b--;
    const y = bottom - j;
    append(west, [left + a, y]);
    append(west, [left + a, y - 1]);
    east.push([left + b + 1, y - 1], [left + b + 1, y]);
  }
  if (!west.length) return [];
  const hull = west;
  for (let j = east.length - 2; j >= 0; j -= 2) {
    append(hull, east[j]);
    append(hull, east[j + 1]);
  }
  return hull;
}

export function contactGap(hull, point) {
  let nearest = Infinity;
  for (let i = 0; i < hull.length; i++) {
    const a = hull[i],
      b = hull[(i + 1) % hull.length];
    if (cross(a, b, point) >= 0) continue;
    const dx = b[0] - a[0],
      dy = b[1] - a[1];
    const x = point[0] - a[0],
      y = point[1] - a[1];
    const u = Math.max(0, Math.min(1, (x * dx + y * dy) / (dx * dx + dy * dy)));
    nearest = Math.min(nearest, Math.hypot(x - u * dx, y - u * dy));
  }
  return !hull.length ? 25 : nearest === Infinity ? 0 : Math.min(25, nearest);
}

// A tap can coincide with the first instant of a slide. Check every
// interval touching the timestamp, including zero-length contacts.
export function onGlass(track, t) {
  if (!track) return true;
  let lo = 0,
    hi = track.length;
  while (lo < hi) {
    const k = (lo + hi) >> 1;
    if (track[k][1] < t - 1e-7) lo = k + 1;
    else hi = k;
  }
  for (let k = lo; k < track.length && track[k][0] <= t + 1e-7; k++)
    if (track[k][2] === "touch") return true;
  return false;
}

export function intersectionArea(a, b) {
  if (!a.pixels || !b.pixels) return 0;
  const x0 = Math.max(a.x, b.x),
    x1 = Math.min(a.x + a.width, b.x + b.width);
  const lo = Math.max(a.b - a.height, b.b - b.height),
    hi = Math.min(a.b, b.b);
  let area = 0;
  for (let y = lo; y < hi; y++) {
    let i = 4 * ((a.b - 1 - y) * a.width + x0 - a.x) + 3;
    let j = 4 * ((b.b - 1 - y) * b.width + x0 - b.x) + 3;
    for (let x = x0; x < x1; x++, i += 4, j += 4)
      if (a.pixels[i] >= 128 && b.pixels[j] >= 128) area++;
  }
  return area;
}
