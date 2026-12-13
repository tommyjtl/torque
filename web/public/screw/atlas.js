"use strict";
const byId = (id) => document.getElementById(id);
const icons = {
  sliders: "M3 7h7m4 0h7M3 17h11m4 0h3M10 4v6m6 4v6",
  hex: "m12 3 8 4.5v9L12 21l-8-4.5v-9Z",
  slot: "M3 10h18v4H3Z",
  cross: "M9.5 3h5v6.5H21v5h-6.5V21h-5v-6.5H3v-5h6.5Z",
  arrowUp: "M6 18 18 6M6 6h12v12",
  reset: "M4 11a8 8 0 1 1 2 6M4 5v6h6",
  orbit:
    "M3 17c-2-3 2-8 8-11s10-2 10 1-4 8-10 11-8 2-8-1Zm4-9c3 0 8 5 9 9M6 7h3v3",
  plus: "M12 5v14M5 12h14",
  minus: "M5 12h14",
  book: "M3 5q5-2 9 1 4-3 9-1v14q-5-2-9 1-4-3-9-1ZM12 6v14",
  chev: "m6 9 6 6 6-6",
  left: "m13 6-6 6 6 6M7 12h13",
  right: "m11 6 6 6-6 6m6-6H4",
  layers: "m3 8 9-5 9 5-9 5ZM3 12l9 5 9-5M3 16l9 5 9-5",
  play: "m8 4 11 8-11 8Z",
};
function icon(name) {
  return (
    '<svg aria-hidden="true" viewBox="0 0 24 24"><path d="' +
    icons[name] +
    '"/></svg>'
  );
}
document
  .querySelectorAll("[data-i]")
  .forEach((el) => (el.innerHTML = icon(el.dataset.i)));
let key = "machine",
  step = 0,
  viewer = null,
  flatZoom = 1;
const opts = Object.fromEntries(
  Object.entries(families).map(([id, f]) => [
    id,
    {
      drive: f.drive,
      nominal: f.defaultDiameter,
      length: f.defaultLength,
      fine: false,
      threadTerm: "pitch",
      diameter: "major",
    },
  ]),
);
function path(ctx, pts, fill, stroke) {
  ctx.beginPath();
  pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
  if (fill) {
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
  }
  if (stroke) {
    ctx.strokeStyle = stroke;
    ctx.stroke();
  }
}
// Side profiles double as family selectors and the diagram view on devices without WebGL.
function profile(ctx, id, ink, paper) {
  const f = specimen(id, opts[id]),
    wood = id === "wood",
    sheet = id === "sheet";
  const shaft = f.length - (wood ? f.headH : 0),
    R = f.headR,
    H = f.headH,
    r = f.radius,
    P = f.pitch;
  const head = wood
    ? [
        [-H, -R],
        [-H * 0.85, -R],
        [0, -r],
        [0, r],
        [-H * 0.85, R],
        [-H, R],
      ]
    : sheet
      ? [
          [-H, -R * 0.46],
          [-H * 0.82, -R * 0.78],
          [-H * 0.4, -R],
          [0, -R],
          [0, R],
          [-H * 0.4, R],
          [-H * 0.82, R * 0.78],
          [-H, R * 0.46],
        ]
      : [
          [-H, -R * 0.87],
          [-H * 0.89, -R],
          [-0.18, -R],
          [0, -R * 0.95],
          [0, R * 0.95],
          [-0.18, R],
          [-H * 0.89, R],
          [-H, R * 0.87],
        ];
  path(ctx, head, ink);
  const upper = [];
  for (let i = 0; i <= Math.ceil((shaft / P) * 22); i++) {
    const x = (shaft * i) / Math.ceil((shaft / P) * 22),
      t = (x / P) % 1,
      tip =
        id === "machine"
          ? 0.86 + 0.14 * Math.min(1, (shaft - x) / f.point)
          : Math.min(1, (shaft - x) / f.point);
    const rad =
      (x < f.neck
        ? r - 0.12
        : r -
          f.depth +
          f.depth * Math.min(1, (0.5 - Math.abs(t - 0.5)) / 0.34)) * tip;
    upper.push([x, -rad]);
  }
  path(
    ctx,
    [
      ...upper,
      ...upper
        .slice()
        .reverse()
        .map(([x, y]) => [x, -y]),
    ],
    ink,
  );
  if (id === "machine") {
    ctx.lineWidth = 0.15;
    for (let y = -R * 0.77; y < R * 0.8; y += 0.7)
      path(
        ctx,
        [
          [-H * 0.83, y],
          [-H * 0.15, y],
        ],
        null,
        paper,
      );
  }
  return shaft;
}
function contextFor(canvas) {
  const b = canvas.getBoundingClientRect(),
    d = Math.min(devicePixelRatio, 2);
  canvas.width = Math.max(1, Math.round(b.width * d));
  canvas.height = Math.max(1, Math.round(b.height * d));
  const ctx = canvas.getContext("2d");
  ctx.scale(d, d);
  return { ctx, w: b.width, h: b.height };
}
function drawThumb(c, id, selected) {
  const { ctx, w, h } = contextFor(c),
    f = specimen(id, opts[id]);
  ctx.translate(w * 0.5, h * 0.5);
  ctx.rotate(-0.42);
  const s = w / (f.length + f.headH + 1);
  ctx.scale(s, s);
  ctx.translate(-(f.length - f.headH) / 2, 0);
  profile(
    ctx,
    id,
    selected ? "#eff2eb" : "#56636a",
    selected ? "#415159" : "#f1f3ec",
  );
}
function drawDiagram() {
  const { ctx: c, w, h } = contextFor(byId("diagram")),
    f = specimen(key, opts[key]);
  c.scale(w / 86, h / 66);
  c.lineWidth = 1.65;
  c.lineJoin = "round";
  c.lineCap = "round";
  const ink = "#485961",
    accent = "#244bc6",
    fill = "#d9deda";
  const line = (pts, color = ink) => path(c, pts, null, color);
  const dim = (a, b, y) => {
    line(
      [
        [a, y],
        [b, y],
      ],
      accent,
    );
    line(
      [
        [a, y - 3],
        [a, y + 3],
      ],
      accent,
    );
    line(
      [
        [b, y - 3],
        [b, y + 3],
      ],
      accent,
    );
  };
  if (step === 1) {
    c.beginPath();
    c.arc(42, 33, 24, 0, Math.PI * 2);
    c.fillStyle = fill;
    c.fill();
    c.strokeStyle = ink;
    c.stroke();
    const shape =
      opts[key].drive === "Slotted"
        ? [
            [-17, -3],
            [17, -3],
            [17, 3],
            [-17, 3],
          ]
        : opts[key].drive === "Hex socket"
          ? Array.from({ length: 6 }, (_, i) => [
              13 * Math.cos((i * Math.PI) / 3),
              13 * Math.sin((i * Math.PI) / 3),
            ])
          : [
              [-4, -15],
              [4, -15],
              [4, -4],
              [15, -4],
              [15, 4],
              [4, 4],
              [4, 15],
              [-4, 15],
              [-4, 4],
              [-15, 4],
              [-15, -4],
              [-4, -4],
            ];
    path(
      c,
      shape.map(([x, y]) => [42 + x, 33 + y]),
      "#fcfcf9",
      accent,
    );
    return;
  }
  if (step === 3 || step === 4) {
    const top = [],
      bot = [];
    for (let x = 3; x <= 83; x += 0.5) {
      const phase = ((x - 3) / 18) % 1;
      const y = 27 - 12 * Math.min(1, (0.5 - Math.abs(phase - 0.5)) / 0.34);
      top.push([x, y]);
      bot.push([x, 65 - y]);
    }
    path(c, [...top, ...bot.reverse()], fill, ink);
    if (step === 3) {
      if (opts[key].threadTerm === "pitch") dim(30, 48, 8);
      else {
        line(
          [
            [31, 15],
            [38, 4],
            [49, 4],
          ],
          accent,
        );
        line(
          [
            [39, 27],
            [51, 41],
            [60, 41],
          ],
          accent,
        );
      }
    } else {
      const off =
        opts[key].diameter === "major"
          ? 15
          : opts[key].diameter === "minor"
            ? 27
            : 21;
      line(
        [
          [2, off],
          [84, off],
        ],
        accent,
      );
      line(
        [
          [2, 65 - off],
          [84, 65 - off],
        ],
        accent,
      );
    }
    return;
  }
  c.save();
  c.translate(18, 31);
  const scale = 60 / f.length;
  c.scale(scale, scale);
  profile(c, key, ink, "#e4e7e2");
  c.restore();
  if (step === 0 && key === "machine") {
    line(
      [
        [74, 27],
        [79, 19],
        [84, 19],
      ],
      accent,
    );
  }
  if (step === 5)
    dim(
      key === "wood" ? 18 - f.headH * (60 / f.length) : 18,
      key === "wood" ? 78 - f.headH * (60 / f.length) : 78,
      55,
    );
}
function annotation(point, bracket, w, h) {
  const tag = byId("tag"),
    x = point.x,
    y = point.y;
  const right = x < w * 0.58,
    tw = tag.offsetWidth,
    th = tag.offsetHeight;
  const lx = Math.max(
    8,
    Math.min(
      w - tw - 8,
      x + (right ? 1 : -1) * (w < 500 ? 30 : 60) - (right ? 0 : tw),
    ),
  );
  const ly = Math.max(51, Math.min(h - th - 54, y - (w < 500 ? 36 : 61) - th));
  tag.style.transform = "translate(" + lx + "px," + ly + "px)";
  byId("leader").setAttribute(
    "d",
    "M" +
      x +
      " " +
      y +
      "L" +
      (right ? lx - 9 : lx + tw + 9) +
      " " +
      (ly + th * 0.5) +
      "H" +
      (right ? lx : lx + tw),
  );
  byId("pin").setAttribute("cx", x);
  byId("pin").setAttribute("cy", y);
  let d = "";
  if (bracket.length === 2) {
    const [a, b] = bracket,
      dx = b.x - a.x,
      dy = b.y - a.y,
      len = Math.hypot(dx, dy) || 1,
      nx = (-dy / len) * 4,
      ny = (dx / len) * 4;
    d =
      "M" +
      a.x +
      " " +
      a.y +
      "L" +
      b.x +
      " " +
      b.y +
      "M" +
      (a.x - nx) +
      " " +
      (a.y - ny) +
      "l" +
      2 * nx +
      " " +
      2 * ny +
      "M" +
      (b.x - nx) +
      " " +
      (b.y - ny) +
      "l" +
      2 * nx +
      " " +
      2 * ny;
  }
  byId("measure").setAttribute("d", d);
  // A magnified feature can leave the viewport when a learner orbits.
  const show = x >= 5 && x <= w - 5 && y >= 8 && y <= h - 8;
  tag.style.visibility = byId("overlay").style.visibility = show
    ? "visible"
    : "hidden";
}
function zoomState(z) {
  byId("in").disabled = z >= 2.145;
  byId("out").disabled = z <= 0.725;
}
function flat() {
  const c = byId("flat");
  if (c.hidden) return;
  const { ctx, w, h } = contextFor(c),
    f = specimen(key, opts[key]),
    shaft = f.length - (key === "wood" ? f.headH : 0);
  ctx.translate(w * 0.5, h * 0.52);
  ctx.rotate(0.42);
  const s =
    Math.min((w * 0.78) / f.frameLength, ((h * 0.52) / f.frameLength) * 1.85) *
    flatZoom;
  ctx.scale(s, s);
  ctx.translate(-(shaft - f.headH) / 2, 0);
  profile(ctx, key, "#c8d4d4", "#4f626c");
  const matrix = ctx.getTransform(),
    d = c.width / w;
  const pt = (x, y) => ({
    x: (matrix.a * x + matrix.c * y + matrix.e) / d,
    y: (matrix.b * x + matrix.d * y + matrix.f) / d,
  });
  const pos = [
    key === "sheet" ? shaft - 0.3 : key === "wood" ? f.neck * 0.5 : shaft - 0.3,
    -f.headH,
    key === "wood" ? f.neck * 0.5 : shaft,
    shaft * 0.54,
    shaft * 0.5,
    shaft * 0.55,
  ][step];
  const y =
    step === 5
      ? f.headR * 1.3
      : step === 1 || (step === 2 && key !== "wood")
        ? 0
        : -f.radius;
  let marks = [];
  if (step === 3) {
    const gap = f.pitch;
    const peak = (Math.round(pos / gap - 0.5) + 0.5) * gap;
    marks =
      opts[key].threadTerm === "pitch"
        ? [pt(peak, y), pt(peak + gap, y)]
        : opts[key].threadTerm === "crest"
          ? [pt(peak, y), pt(peak + gap / 2, y + f.depth)]
          : [pt(peak + gap / 4, y + f.depth / 2)];
  }
  if (step === 4) {
    const r =
      f.radius -
      f.depth * { major: 0, minor: 1, pitch: 0.5 }[opts[key].diameter];
    marks = [pt(pos, -r), pt(pos, r)];
  }
  if (step === 5) marks = [pt(key === "wood" ? -f.headH : 0, y), pt(shaft, y)];
  annotation(marks[0] || pt(pos, y), marks, w, h);
  zoomState(flatZoom);
}
function fallback() {
  viewer = null;
  byId("model").hidden = true;
  byId("flat").hidden = false;
  byId("hint").textContent = "2D profile";
  byId("reset").title = "Reset zoom";
  byId("reset").setAttribute("aria-label", "Reset zoom");
  flat();
  actionControls();
}
function pitchOptions() {
  const size = dimensions.machine[opts.machine.nominal];
  return [
    [false, "Coarse · " + size.pitch + " mm"],
    [true, "Fine · " + size.fine + " mm"],
  ];
}
function setOption(name, value) {
  opts[key][name] = value;
  render(true);
}
function sizeControls(f) {
  const panel = byId("size-choices"),
    o = opts[key];
  byId("size-summary").textContent =
    diameterName(key, o.nominal) + " · " + o.length + " mm long";
  panel.replaceChildren();
  const sizes = Object.keys(dimensions[key])
    .map(Number)
    .sort((a, b) => a - b);
  choiceCards(
    panel,
    "Thread diameter",
    sizes.map((d) => [d, diameterName(key, d)]),
    o.nominal,
    (v) => setOption("nominal", v),
  );
  choiceCards(
    panel,
    "Nominal length",
    lengths[key].map((l) => [l, l + " mm"]),
    o.length,
    (v) => setOption("length", v),
  );
  if (key === "machine")
    choiceCards(panel, "Thread pitch", pitchOptions(), o.fine, (v) =>
      setOption("fine", v),
    );
  const readings = [
    ["Head diameter", f.headR * 2],
    ["Head height", f.headH],
  ];
  if (key === "machine" && o.drive === "Hex socket")
    readings.push(["Hex key", f.keyWidth]);
  if (key !== "machine") readings.push(["Thread pitch", f.pitch]);
  byId("head-values").innerHTML = readings
    .map(([name, mm]) => `<div><dt>${name}</dt><dd>${mm} mm</dd></div>`)
    .join("");
}
function actionControls() {
  const canTurn =
    !!viewer &&
    key === "machine" &&
    step === 3 &&
    opts[key].threadTerm === "pitch";
  byId("turn").hidden = !canTurn;
  byId("gesture").hidden = canTurn;
  byId("turn").disabled = false;
  byId("turn").lastElementChild.textContent = "Turn once";
  const panel = byId("actions");
  panel.replaceChildren();
  const o = opts[key];
  if (step === 1) {
    const choices =
      key === "machine"
        ? ["Hex socket", "Slotted"]
        : key === "wood"
          ? ["Slotted", "Cross recess"]
          : ["Cross recess", "Slotted"];
    choiceCards(
      panel,
      "Drive",
      choices.map((d) => [d, d]),
      o.drive,
      (v) => setOption("drive", v),
      {
        artwork: (drive) =>
          icon(
            { "Hex socket": "hex", Slotted: "slot", "Cross recess": "cross" }[
              drive
            ],
          ),
      },
    );
  }
  if (step === 3) {
    choiceCards(
      panel,
      "Feature",
      [
        ["pitch", "Pitch"],
        ["crest", "Crest & root"],
        ["flank", "Flank"],
      ],
      o.threadTerm,
      (v) => setOption("threadTerm", v),
    );
    if (
      key === "machine" &&
      o.threadTerm === "pitch" &&
      !byId("size-panel").open
    )
      choiceCards(panel, "Thread pitch", pitchOptions(), o.fine, (v) =>
        setOption("fine", v),
      );
  }
  if (step === 4)
    choiceCards(
      panel,
      "Diameter",
      [
        ["major", "Major"],
        ["minor", "Minor"],
        ["pitch", "Pitch diameter"],
      ],
      o.diameter,
      (v) => setOption("diameter", v),
    );
}
function go(s) {
  step = s;
  byId("topic-cards").hidden = true;
  byId("topic").setAttribute("aria-expanded", "false");
  render();
}
function render(keepView = false) {
  const f = specimen(key, opts[key]),
    o = opts[key],
    row = lessonFor(key, step, o);
  document.querySelectorAll(".family").forEach((b) => {
    const chosen = b.dataset.key === key;
    b.setAttribute("aria-pressed", chosen);
    drawThumb(b.firstChild, b.dataset.key, chosen);
  });
  sizeControls(f);
  for (const [i, button] of Array.from(byId("topic-cards").children).entries())
    button.setAttribute("aria-pressed", String(i === step));
  byId("topic-text").textContent = topics[step];
  byId("count").textContent = "Lesson " + (step + 1) + " of " + topics.length;
  document.querySelector(".progress").innerHTML = topics
    .map((_, i) => '<span class="' + (i <= step ? "done" : "") + '"></span>')
    .join("");
  ["title", "copy", "detail", "note", "tag"].forEach(
    (id, i) => (byId(id).textContent = row[i]),
  );
  byId("spec-name").textContent = f.head + " · " + f.size;
  byId("material").textContent = f.finish + " · " + f.title;
  byId("next").firstElementChild.textContent =
    step === topics.length - 1 ? "Restart tour" : "Next · " + topics[step + 1];
  byId("prev").disabled = step === 0;
  actionControls();
  drawDiagram();
  if (!keepView) flatZoom = 1;
  viewer
    ? viewer.set(key, step, { ...o, pitch: f.pitch }, f, keepView)
    : flat();
}
Object.entries(families).forEach(([id, f]) => {
  const b = document.createElement("button");
  b.className = "family";
  b.dataset.key = id;
  b.innerHTML =
    '<canvas aria-hidden="true"></canvas><span>' + f.name + "</span>";
  b.onclick = () => {
    if (key !== id) {
      key = id;
      render();
    }
  };
  byId("families").append(b);
});
topics.forEach((name, i) => {
  const button = document.createElement("button");
  button.textContent = name;
  button.onclick = () => {
    go(i);
    byId("topic").focus({ preventScroll: true });
  };
  byId("topic-cards").append(button);
});
byId("topic").onclick = () => {
  const nav = byId("topic-cards");
  nav.hidden = !nav.hidden;
  byId("topic").setAttribute("aria-expanded", String(!nav.hidden));
};
byId("size-panel").addEventListener("toggle", actionControls);
byId("next").onclick = () => go((step + 1) % topics.length);
byId("prev").onclick = () => go(Math.max(0, step - 1));
for (const [id, factor] of [
  ["in", 1.2],
  ["out", 1 / 1.2],
])
  byId(id).onclick = () => {
    if (viewer) viewer.zoom(factor);
    else {
      flatZoom = Math.min(2.15, Math.max(0.72, flatZoom * factor));
      flat();
    }
  };
byId("turn").onclick = () => {
  byId("tag").textContent = "Pitch · " + specimen(key, opts[key]).pitch + " mm";
  byId("turn").disabled = true;
  byId("announce").textContent = "Turning one revolution";
  viewer.turn();
};
byId("reset").onclick = () => {
  if (viewer) viewer.reset();
  else {
    flatZoom = 1;
    flat();
  }
};
try {
  viewer = window.createAtlasViewer(byId("model"), {
    annotation,
    select: go,
    zoom: zoomState,
    lost: fallback,
    turned(p) {
      byId("tag").textContent = p + " mm travel";
      byId("detail").textContent = "One full turn";
      const btn = byId("turn");
      if (btn) {
        btn.disabled = false;
        btn.lastElementChild.textContent = "Replay turn";
      }
      byId("note").textContent =
        "One turn advanced the screw " + p + " mm through the fixed nut.";
      byId("announce").textContent = byId("note").textContent;
    },
  });
} catch (err) {
  console.warn("3D viewer unavailable", err);
  fallback();
}
render();
new ResizeObserver(() => {
  document
    .querySelectorAll(".family")
    .forEach((b) =>
      drawThumb(b.firstChild, b.dataset.key, b.dataset.key === key),
    );
  drawDiagram();
  flat();
}).observe(byId("stage"));
if (location.protocol !== "file:" && "serviceWorker" in navigator)
  navigator.serviceWorker
    .register("./sw.js")
    .catch((err) => console.warn("Offline installation unavailable", err));

const referenceLink = document.querySelector(".reference");
let guideVisible = false;
function showRoute() {
  const guide = byId("guide-view"),
    target = byId(location.hash.slice(1));
  const showing = !!target && guide.contains(target);
  byId("model-view").hidden = showing;
  guide.hidden = !showing;
  referenceLink.href = showing ? "#model-view" : "#dimensions";
  referenceLink.querySelector("span").textContent = showing
    ? "Back to model"
    : "Measurement guide";
  referenceLink.querySelector("i").innerHTML = icon(showing ? "left" : "book");
  document.querySelector(".mast-sub").textContent = showing
    ? "Screw Atlas"
    : "Workshop tools";
  document.querySelector(".mast").classList.toggle("guide-open", showing);
  document.title =
    (showing ? "Measurement guide · " : "") + "Screw Atlas · Torque";
  if (showing && target.id !== "dimensions") {
    target.scrollIntoView({ block: "start" });
  } else if (guideVisible !== showing) {
    window.scrollTo(0, 0);
    const heading = showing
      ? byId("page-title")
      : document.querySelector("#model-view h1");
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
  }
  guideVisible = showing;
}
addEventListener("hashchange", showRoute);
showRoute();
