import { reviewStops } from "./track.js";
import { backdrops } from "./backdrops.js";
import { loadModel } from "./core.js";
import { renderer, player, nativeView } from "./renderer.js";
import { board, timecode } from "./chart.js";
const $ = (id) => document.getElementById(id);
const audio = $("audio"),
  seek = $("seek"),
  song = $("song"),
  query = new URLSearchParams(location.search);
let mixed = query.get("view") !== "chart";
// Guide timing is available with just maidata and an audio track. The
// independent playback report is only needed for hand-specific diagnostics.
function launchStops(rails) {
  const ms = (s) => (1000 * s).toFixed(1) + " ms";
  const stops = [];
  for (const n of rails) {
    const wait = n.start - n.head,
      late = n.sweep[0][0] - n.start;
    const head = /[!?]/.test(n.token) ? "计时起点" : "星头";
    const timing =
      "等待 " +
      ms(wait) +
      "　滑轨 " +
      ms(n.end - n.start) +
      (late > 1e-6 ? "　错位 +" + ms(late) : "");
    const stop = (t, label) => stops.push([t, n.token + " · " + label, timing]);
    if (wait > 1e-6) {
      stop(n.head, head);
      stop((n.head + n.start) / 2, "等待中");
      stop(n.start, "启动 +" + ms(wait));
    } else stop(n.head, head + " · 立即启动");
    if (late > 1e-6) stop(n.sweep[0][0], "错位起划");
    stop(n.end, "终点");
  }
  return stops;
}

function lowStops(reaches) {
  // Combine simultaneous hits and present the two arms in screen order.
  const pairs = new Map();
  for (const reach of reaches) {
    if (!pairs.has(reach.at)) pairs.set(reach.at, []);
    pairs.get(reach.at).push(reach);
  }
  return Array.from(pairs, ([at, hits]) => {
    hits.sort((a, b) => "RL".indexOf(a.hand) - "RL".indexOf(b.hand));
    const keys = hits
      .map((r) => r.hand + " " + r.key + (r.own_side ? " 键" : " 键 · 跨身"))
      .join(" / ");
    const angles = hits.map(
      (r) =>
        r.hand +
        " " +
        r.upper_deg.toFixed(1) +
        "° / " +
        r.forearm_px.toFixed(1) +
        " px",
    );
    return [at, keys, "大臂偏角 / 小臂投影　" + angles.join("　")];
  }).sort(([a], [b]) => a - b);
}

async function init() {
  const songs = await (await fetch("/songs")).json();
  const selected = query.get("song") || songs[0]?.id;
  const current = songs.find((s) => s.id === selected);
  if (!current) throw Error("找不到谱面，请先生成动作。");
  const variants = new Map();
  for (const s of songs) {
    const key = s.track + "-d" + s.level;
    if (!variants.has(key)) variants.set(key, []);
    variants.get(key).push(s);
  }
  const costume = $("costume");
  for (const group of variants.values()) {
    const match = group.find((s) => s.model === current.model) ?? group[0];
    song.add(new Option(match.title, match.id));
    if (group.includes(current))
      for (const s of group) costume.add(new Option(s.model, s.id));
  }
  song.value = costume.value = current.id;
  costume.disabled = costume.length < 2;
  $("dots").checked = query.get("dots") !== "0";
  const rate = $("rate");
  if ([...rate.options].some((o) => o.value === query.get("rate")))
    audio.playbackRate = +(rate.value = query.get("rate"));
  function navigate(id, sameChart) {
    audio.pause();
    if (sameChart) query.set("t", audio.currentTime);
    else query.delete("t");
    query.set("rate", rate.value);
    query.set("dots", $("dots").checked ? "1" : "0");
    if (!current.textures.length && sameChart) query.set("view", "mix");
    query.set("song", id);
    location.search = query;
  }
  song.onchange = () => navigate(song.value, false);
  costume.onchange = () => navigate(costume.value, true);
  if (!current.textures.length) {
    mixed = false;
    $("mix").disabled = true;
    $("dots").disabled = true;
  }
  const options = [...document.querySelectorAll("[data-layer]")];
  const initial = query.get("layer");
  let layer = current.textures.length
    ? options.some((b) => b.dataset.layer === initial)
      ? initial
      : "model"
    : "chart";
  let editing = false;
  backdrops();
  const url = "/data/" + current.id + "/";
  const data = await (await fetch(url + "chart.json")).json();
  const projection = $("projection"),
    native = query.get("rig") === "native";
  projection.hidden = !data.config.cabinet || !current.textures.length;
  projection.value = native ? "native" : "cabinet";
  projection.onchange = () => {
    query.set("rig", projection.value);
    navigate(current.id, true);
  };
  if (native) {
    data.config = nativeView(data.config);
    // Cabinet-only collision, wrist and hit metrics do not describe
    // the dimensions of an unmodified model.
    current.verified = false;
  }
  if (current.preview)
    data.config.preview = { ...data.config.preview, ...current.preview };
  audio.src = url + "track.mp3";
  let cover;
  if (current.cover) {
    cover = new Image();
    cover.src = url + "bg.png";
    await cover.decode();
    $("back").style.backgroundImage = "url(" + cover.src + ")";
  }
  const drawBoard = await board($("chart"), data, cover);
  // The center guide represents all three lanes of a WiFi here.
  const rails = data.notes
    .filter((n) => n.slide && !n.lane)
    .sort((a, b) => a.head - b.head);
  const reviewable = current.verified || rails.length > 0;
  $("wrists").checked = query.get("wrists") === "1";
  let pose,
    render,
    rig,
    motion,
    brushes = [];
  async function setup() {
    if (rig) return;
    const buffer = await (await fetch(url + "model.moc3")).arrayBuffer();
    motion = await (await fetch(url + "motion.json")).json();
    rig = loadModel(buffer, data.config.arms);
    pose = player(rig, motion, data.config);
    if (data.hand_states) {
      const { measureBrushes } = await import("./contact.js");
      brushes = await measureBrushes(
        { data, rig, pose },
        current.textures.map((name) => url + name),
      );
    }
    render = await renderer(
      $("model"),
      rig,
      current.textures.map((name) => url + name),
      data.config,
    );
  }
  function draw(t) {
    let palms = [];
    if (editing) drawLayers(t, layer);
    else {
      if (mixed) {
        palms = pose(t);
        render();
      }
      drawBoard(
        t,
        palms,
        mixed,
        $("dots").checked,
        false,
        mixed && $("wrists").checked ? rig.joints : null,
      );
    }
    $("elapsed").textContent = timecode(t);
    seek.value = t;
    return palms;
  }
  let setupPromise,
    changes = 0;
  async function change(on, edit = false, target = layer) {
    const request = ++changes;
    if (on) await (setupPromise ??= setup());
    if (request !== changes) return;
    mixed = on;
    editing = edit;
    layer = target;
    $("model").hidden = !on;
    $("chart").hidden = edit && layer === "model";
    $("matte").hidden = $("layers").hidden = !edit;
    $("review").hidden = edit || !reviewable;
    $("dots").closest("label").hidden = edit || !on;
    $("wrists").closest("label").hidden = edit || !on || !rig.joints;
    query.set("view", edit ? "clean" : on ? "mix" : "chart");
    if (edit) query.set("layer", layer);
    $("mix").setAttribute("aria-pressed", !edit && on);
    $("solo").setAttribute("aria-pressed", !edit && !on);
    $("clean").setAttribute("aria-pressed", edit);
    for (const b of options)
      b.setAttribute("aria-pressed", b.dataset.layer === layer);
    $("command").textContent =
      "uv run maimai alpha " +
      current.id +
      " --layer " +
      layer +
      (native ? " --native" : "");
    draw(audio.currentTime);
  }
  seek.max = data.duration;
  $("total").textContent = timecode(data.duration);
  const preview = (target) => change(target !== "chart", true, target);
  if (query.get("view") === "clean") await preview(layer);
  else await change(mixed);
  $("solo").onclick = () => change(false);
  $("mix").onclick = () => change(true);
  $("clean").onclick = () => preview(layer);
  for (const b of options) {
    b.disabled = !current.textures.length && b.dataset.layer !== "chart";
    b.onclick = () => preview(b.dataset.layer);
  }
  for (const id of ["dots", "wrists"]) {
    $(id).onchange = () => {
      if (id === "wrists") query.set("wrists", $(id).checked ? "1" : "0");
      draw(audio.currentTime);
      $(id).blur();
    };
  }
  $("rate").onchange = () => (audio.playbackRate = +$("rate").value);
  $("play").onclick = () => (audio.paused ? audio.play() : audio.pause());
  $("stage").onclick = $("play").onclick;
  $("full").onclick = () =>
    document.fullscreenElement
      ? document.exitFullscreen()
      : $("stage").requestFullscreen();
  function jump(t) {
    const target = Math.max(0, Math.min(t, data.duration));
    audio.currentTime = target;
    // Some decoders round the requested time to a whole microsecond,
    // which can leave a paused star on the wrong side of the handoff.
    draw(target);
  }
  seek.oninput = () => jump(+seek.value);
  if (query.has("t")) jump(Number(query.get("t")) || 0);
  let handle;
  function tick() {
    draw(audio.currentTime);
    handle = requestAnimationFrame(tick);
  }
  audio.onplay = () => {
    $("play").textContent = "Ⅱ";
    tick();
  };
  audio.onpause = () => {
    cancelAnimationFrame(handle);
    $("play").textContent = "▶";
    draw(audio.currentTime);
  };
  window.onkeydown = (e) => {
    if (e.target.matches("select,input")) return;
    if (e.code === "Space") {
      e.preventDefault();
      $("play").click();
    }
    if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
      e.preventDefault();
      audio.pause();
      jump(
        audio.currentTime +
          (e.key === "ArrowLeft" ? -1 : 1) * (e.shiftKey ? 0.001 : 1 / 60),
      );
    }
  };
  if (reviewable) {
    const link = url + "report.json";
    const result = current.verified ? await (await fetch(link)).json() : {};
    $("report").hidden = !current.verified;
    if (current.verified) $("report").href = link;
    const overview = current.verified
      ? "命中 " +
        (result.contacts - result.misses.length) +
        " / " +
        result.contacts +
        "　最大误差 " +
        result.position_px.maximum.toFixed(2) +
        " px　" +
        result.timing_ms.maximum.toFixed(2) +
        " ms"
      : (native
          ? "原生模型 · 半径 " + data.config.radius.toFixed(1) + " px"
          : "谱面") +
        " · " +
        rails.length +
        " 组滑轨";
    const inspect = $("inspect");
    $("metrics").textContent = overview;
    const misses = (result.frame60_misses ?? [])
      .slice()
      .sort((a, b) => a.at - b.at);
    const late = result.retimed ?? [];
    const trills = result.trills ?? [];
    const lows = lowStops(result.low_reaches ?? []);
    const jacks = (result.jacks ?? []).flatMap(({ strikes }) =>
      strikes.map(({ hand, pad, at, px, lift_px }, i) => [
        at,
        i +
          1 +
          "/" +
          strikes.length +
          "  " +
          hand +
          (pad.startsWith("A") ? " 内屏 " : " 外键 ") +
          pad,
        "掌心误差 " +
          px.toFixed(2) +
          " px" +
          (lift_px == null ? "" : "　另一手抬起 " + lift_px.toFixed(1) + " px"),
      ]),
    );
    const sweeps = (result.sweeps ?? []).flatMap(({ start, steps }) =>
      steps.map(({ at, hits }) => {
        const keys = hits.map((m) => m.hand + " " + m.token).join(" / ");
        const ms = (at - start) * 1000;
        return [at, keys + " · " + (ms > 0 ? "+" : "") + ms.toFixed(2) + " ms"];
      }),
    );
    const fans = rails
      .filter((n) => current.verified && n.kind === "wifi")
      .flatMap((n) => {
        const start = n.sweep[0][0];
        return [
          [start, n.token + " · 起划"],
          [(start + n.end) / 2, n.token + " · 展开"],
          [n.end, n.token + " · 收尾"],
        ];
      });
    const launches = launchStops(rails);
    const rests = new Map();
    const retreats = [];
    for (const stop of result.rest?.intervals ?? []) {
      const { hand, between, start, end, withdrawals = [] } = stop;
      const label = hand + " " + between;
      // Both hands often arrive together. A single option avoids duplicate
      // timestamps and lets bracket-key stepping preserve the selected row.
      const stamp = Math.ceil(start * 60) / 60;
      const text = label + " · " + (end - start).toFixed(2) + " s";
      rests.set(
        stamp,
        rests.has(stamp) ? rests.get(stamp) + " / " + text : text,
      );
      for (const { before, crossing, after, spacing_px } of withdrawals) {
        retreats.push(
          [before, label + " · 抬手前"],
          [crossing, label + " · 让位 · 掌距 " + spacing_px.toFixed(0) + " px"],
          [after, label + " · 回框"],
        );
      }
    }
    const byTime = ([a], [b]) => a - b;
    const touchArcs = [];
    for (const stroke of result.touch_strokes ?? []) {
      const rows = new Map();
      for (const hit of stroke.hits) {
        if (!rows.has(hit.time)) rows.set(hit.time, []);
        rows.get(hit.time).push(hit);
      }
      for (const [time, hits] of rows) {
        const gap = Math.max(...hits.map((hit) => hit.gap_px));
        touchArcs.push([
          time,
          stroke.hand + "  " + hits.map((hit) => hit.token).join(" / "),
          (stroke.wide ? "掌面间距 " + gap.toFixed(1) + " px　" : "") +
            "轨迹最大偏差 " +
            stroke.guide_peak_px.toFixed(2) +
            " px",
        ]);
      }
    }
    const rim = (result.rim_sweeps ?? []).map(({ start, lanes }) => {
      const name = lanes.map((l) => l.hand + " " + l.keys).join(" / ");
      const end = Math.max(...lanes.map((l) => l.end));
      const speed = Math.max(...lanes.map((l) => l.speed_change_px.maximum));
      return [
        start,
        name,
        "时长 " +
          ((end - start) * 1000).toFixed(1) +
          " ms　相邻帧步长变化最大 " +
          speed.toFixed(1) +
          " px",
      ];
    });
    const feeds = (result.touch_slides ?? []).flatMap((r) => {
      const detail =
        "划动 " +
        r.stroke_ms.toFixed(1) +
        " ms　平均速度为谱面 " +
        r.speed_factor.toFixed(2) +
        " 倍";
      const label = r.hand + " " + r.token;
      return [
        [r.start, label + " · 触摸", detail],
        [r.stroke_start, label + " · 起划", detail],
        [r.end, r.end_hand + " " + r.token + " · 终点", detail],
      ];
    });
    const { tails, swaps, palms, contacts } = reviewStops(
      data,
      result,
      timecode,
    );
    const exchanges = new Set();
    for (const r of result.slide_timing?.strokes ?? []) {
      if (r.handoff_s != null && !exchanges.has(r.handoff_s)) {
        exchanges.add(r.handoff_s);
        feeds.push([
          r.handoff_s,
          "双弧交点 · 换手",
          "两条滑轨在同一时刻到达同一位置，双手各自沿原侧返回",
        ]);
      }
    }
    feeds.sort(byTime);
    const parked = Array.from(rests).sort(byTime);
    retreats.sort(byTime);
    function group(label, records, choice, anchor) {
      if (!records.length) return;
      const menu = document.createElement("optgroup");
      menu.label = label + " · " + records.length;
      for (const item of records) {
        const [time, text, timing] = choice(item);
        const option = new Option(timecode(time) + "   " + text, time);
        if (timing) option.dataset.timing = timing;
        if (
          [
            "jack",
            "feed",
            "low",
            "touch",
            "rim",
            "swap",
            "tail",
            "palm",
            "brush",
          ].includes(anchor)
        )
          option.dataset.hands = "true";
        menu.append(option);
        if (
          anchor &&
          query.get("inspect") === anchor &&
          Math.abs(time - Number(query.get("t"))) < 0.000002
        )
          option.selected = true;
      }
      inspect.append(menu);
    }
    if (
      [
        misses,
        late,
        trills,
        jacks,
        feeds,
        lows,
        sweeps,
        touchArcs,
        rim,
        tails,
        swaps,
        palms,
        contacts,
        fans,
        parked,
        launches,
      ].some((items) => items.length)
    ) {
      inspect.add(new Option("定位手序", ""));
      group("帧间接触", misses, (m) => [
        m.at,
        m.hand + "  " + m.token + " · " + m.px.toFixed(2) + " px",
      ]);
      group("多点扫键", sweeps, (m) => m, "sweep");
      group("掌面与触摸弧线", touchArcs, (m) => m, "touch");
      group("外圈扫键", rim, (m) => m, "rim");
      group("星头换手", swaps, (m) => m, "swap");
      group("长星留尾与休息", tails, (m) => m, "tail");
      group("双掌分侧接轨", palms, (m) => m, "palm");
      group("提前消轨", contacts, (m) => m, "brush");
      group("内外键纵连", jacks, (m) => m, "jack");
      group("触摸接滑轨", feeds, (m) => m, "feed");
      group("WiFi 双手展开", fans, (m) => m, "wifi");
      group("抬手避让", retreats, (m) => m, "dodge");
      group("回框待机", parked, (m) => m, "rest");
      group("错位起划", late, (m) => [
        m.stroke_start,
        m.hand + "  " + m.token + " · +" + m.delay_ms.toFixed(0) + " ms",
      ]);
      group("快速交互", trills, (m) => [m.start, m.keys + " · " + m.hands]);
      group("星星启动", launches, (m) => m, "launch");
      group("4、5 键姿势", lows, (m) => m, "low");
      function describe() {
        const timing = inspect.selectedOptions[0]?.dataset.timing;
        $("metrics").textContent = timing ?? overview;
        return timing;
      }
      describe();
      inspect.onchange = async () => {
        const timing = describe();
        if (!inspect.value) return;
        audio.pause();
        if (
          !mixed &&
          (!timing || inspect.selectedOptions[0]?.dataset.hands) &&
          current.textures.length
        )
          await change(true);
        jump(Number(inspect.value));
        inspect.blur();
      };
      inspect.hidden = false;
      window.addEventListener("keydown", (event) => {
        if (
          editing ||
          event.target.matches("input, select") ||
          event.altKey ||
          event.ctrlKey ||
          event.metaKey ||
          !["BracketLeft", "BracketRight"].includes(event.code)
        )
          return;
        const index = inspect.selectedIndex;
        if (index < 1) return;
        const next = index + (event.code === "BracketRight" ? 1 : -1);
        if (
          inspect.options[next]?.parentElement !==
          inspect.options[index].parentElement
        )
          return;
        event.preventDefault();
        inspect.selectedIndex = next;
        inspect.dispatchEvent(new Event("change"));
      });
      audio.addEventListener("play", () => {
        inspect.value = "";
        describe();
      });
    }
  }
  $("error").hidden = true;
  function drawLayers(t, layer) {
    if (layer !== "chart") {
      pose(t);
      render();
    }
    // Keep the chart at the exact native overlay coordinates, without the UI.
    if (layer !== "model") drawBoard(t, [], true, false, true);
  }
  window.demo = {
    draw,
    get pose() {
      return pose;
    },
    get rig() {
      return rig;
    },
    get motion() {
      return motion;
    },
    data,
    change,
    drawLayers,
    get brushes() {
      return brushes;
    },
  };
}
init().catch((e) => {
  $("error").textContent = e.message;
  window.failure = e.stack;
  console.error(e);
});
