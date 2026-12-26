import http from "node:http";
import { createHash } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { parseArgs } from "node:util";
const web = fileURLToPath(new URL(".", import.meta.url));
const types = {
  ".html": "text/html; charset=utf-8",
  ".js": "text/javascript",
  ".css": "text/css",
  ".json": "application/json",
  ".mp3": "audio/mpeg",
  ".png": "image/png",
  ".svg": "image/svg+xml",
};
// Live overrides affect this server only. The saved chart, motion and
// its verification report remain unchanged when auditioning a speed.
export function previewOptions(args) {
  const specs = { "note-speed": 12, "note-size": 3 };
  const { values } = parseArgs({
    args,
    options: Object.fromEntries(
      Object.keys(specs).map((key) => [key, { type: "string" }]),
    ),
  });
  const result = {};
  for (const [key, raw] of Object.entries(values)) {
    const value = Number(raw);
    if (!(value >= 0.25 && value <= specs[key]))
      throw RangeError(`--${key} must be between 0.25 and ${specs[key]}`);
    result[key.replace("-", "_")] = value;
  }
  return result;
}
export async function serve(port = 0, preview) {
  const catalog = JSON.parse(fs.readFileSync("tmp/catalog.json", "utf8"));
  const files = new Map();
  const digests = new Map();
  function digest(file) {
    if (!digests.has(file))
      digests.set(
        file,
        createHash("sha256").update(fs.readFileSync(file)).digest("hex"),
      );
    return digests.get(file);
  }
  for (const id of Object.keys(catalog)) {
    const report = path.join("artifacts", "evidence", id, "report.json");
    const motion = catalog[id].files["motion.json"];
    if (fs.existsSync(report) && fs.existsSync(motion)) {
      const data = JSON.parse(fs.readFileSync(report, "utf8"));
      const sources = catalog[id].files;
      if (
        digest(motion) === data.motion_sha256 &&
        digest(sources["chart.json"]) === data.chart_sha256 &&
        digest(sources["model.moc3"]) === data.moc_sha256
      ) {
        files.set("/data/" + id + "/report.json", report);
      }
    }
    for (const [name, file] of Object.entries(catalog[id].files))
      files.set("/data/" + id + "/" + name, file);
  }
  for (const name of fs.readdirSync(web))
    if (/\.(js|html|css)$/.test(name))
      files.set("/" + name, path.join(web, name));
  files.set("/", "" + web + "index.html");
  files.set("/cubism.js", "public/live2dcubismcore.min.js");
  for (const name of fs.readdirSync("maimai-assets/assets"))
    if (name.endsWith(".svg"))
      files.set("/icons/" + name, "maimai-assets/assets/" + name);
  const songs = Object.entries(catalog).map(([id, s]) => {
    const moc = s.files["model.moc3"];
    const model = moc ? path.basename(moc, ".moc3") : "仅谱面";
    const [, track, level] = id.match(/^(.+)-d(\d+)/) ?? [null, id, 0];
    return {
      id,
      model,
      track,
      level: +level,
      preview,
      title: s.title.replace(" · " + model, ""),
      verified: files.has("/data/" + id + "/report.json"),
      cover: !!s.files["bg.png"],
      textures: Object.keys(s.files).filter((name) => name.startsWith("atlas")),
    };
  });
  function rank(model) {
    if (model === "v2_15nene_unit") return 0;
    if (model === "15nene_unit") return 1;
    return model === "仅谱面" ? 3 : 2;
  }
  songs.sort(
    (a, b) =>
      rank(a.model) - rank(b.model) ||
      a.track.localeCompare(b.track) ||
      b.level - a.level,
  );
  const server = http.createServer((req, res) => {
    const url = new URL(req.url, "http://localhost").pathname;
    if (url === "/songs") {
      res.setHeader("Content-Type", "application/json");
      return res.end(JSON.stringify(songs));
    }
    const file = files.get(url);
    if (!file || !fs.existsSync(file)) {
      res.writeHead(404);
      return res.end();
    }
    const size = fs.statSync(file).size;
    const headers = {
      "Content-Type": types[path.extname(file)] || "application/octet-stream",
      "Accept-Ranges": "bytes",
      "Cache-Control": "no-cache",
    };
    const range = req.headers.range?.match(/^bytes=(\d+)-(\d*)$/);
    const start = range ? Number(range[1]) : 0,
      end = range?.[2] ? Math.min(+range[2], size - 1) : size - 1;
    if (start > end) {
      res.writeHead(416);
      return res.end();
    }
    if (range)
      headers["Content-Range"] = "bytes " + start + "-" + end + "/" + size;
    res.writeHead(range ? 206 : 200, {
      ...headers,
      "Content-Length": end - start + 1,
    });
    if (req.method === "HEAD") return res.end();
    const stream = fs.createReadStream(file, { start, end });
    res.on("close", () => stream.destroy());
    stream.pipe(res);
  });
  await new Promise((resolve, reject) =>
    server.once("error", reject).listen(port, "127.0.0.1", resolve),
  );
  return server;
}
if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const server = await serve(
    Number(process.env.PORT || 4173),
    previewOptions(process.argv.slice(2)),
  );
  console.log("http://127.0.0.1:" + server.address().port);
}
