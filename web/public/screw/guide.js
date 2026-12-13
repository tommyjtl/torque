(() => {
  "use strict";
  const guide = document.getElementById("guide-view");
  const $ = (id) => guide.querySelector("#" + id);
  const presets = {
    waveshare: {
      name: "Waveshare screw",
      d: 2,
      length: 6,
      head: 4,
      height: 2,
      approximate: true,
      quantity: 2,
    },
    frame: {
      name: "Frame screw",
      d: 3,
      length: 5,
      head: 5,
      height: 1,
      approximate: false,
    },
  };
  const pitches = {
    2: [0.4, 0.25],
    2.5: [0.45, 0.35],
    3: [0.5, 0.35],
    4: [0.7, 0.5],
    5: [0.8, 0.5],
    6: [1, 0.75],
  };
  const colors = {
    diameter: "#2455c6",
    length: "#196e51",
    head: "#75439c",
    height: "#75439c",
    pitch: "#a54b0c",
  };
  let presetKey = "waveshare";
  let selectedMeasure = "diameter";
  let selectedTerm = "major";
  const escapeText = (value) =>
    String(value).replace(
      /[&<>"']/g,
      (char) =>
        ({
          "&": "&amp;",
          "<": "&lt;",
          ">": "&gt;",
          '"': "&quot;",
          "'": "&#39;",
        })[char],
    );
  const fmt = (value) => Number(value.toFixed(2)).toString();
  function markerDefs(prefix) {
    return `<defs><marker id="${prefix}-arrow" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M8 0 0 4 8 8" fill="none" stroke="context-stroke" stroke-width="1.3"/></marker></defs>`;
  }
  function hDim(prefix, x1, x2, y, from1, from2, label, color) {
    return `<g style="color:${color}"><path class="extension" d="M${x1} ${from1}V${y + 8}M${x2} ${from2}V${y + 8}"/><path class="dimension" d="M${x1 + 3} ${y}H${x2 - 3}" marker-start="url(#${prefix}-arrow)" marker-end="url(#${prefix}-arrow)"/><text class="dim-text" x="${(x1 + x2) / 2}" y="${y - 12}" text-anchor="middle">${escapeText(label)}</text></g>`;
  }
  function vDim(prefix, x, y1, y2, fromX, label, color, side = "right") {
    const tx = side === "left" ? x - 14 : x + 14;
    return `<g style="color:${color}"><path class="extension" d="M${fromX} ${y1}H${x + 7}M${fromX} ${y2}H${x + 7}"/><path class="dimension" d="M${x} ${y1 + 3}V${y2 - 3}" marker-start="url(#${prefix}-arrow)" marker-end="url(#${prefix}-arrow)"/><text class="dim-text" text-anchor="middle" transform="translate(${tx} ${(y1 + y2) / 2}) rotate(-90)">${escapeText(label)}</text></g>`;
  }
  // Side profile is a schematic section, with repeated crest/root geometry.
  function threadPath(x, end, cy, radius, pitchPx) {
    const yTop = cy - radius,
      yBottom = cy + radius;
    const n = Math.max(2, Math.round((end - x) / pitchPx));
    const step = (end - x) / n;
    const depth = step * 0.613434;
    let top = `M${x} ${yTop + depth}`;
    let bottom = "";
    for (let i = 0; i < n; i++) {
      const s = x + i * step;
      top += `L${s + step * (17 / 48)} ${yTop}L${s + step * (23 / 48)} ${yTop}L${s + step * (5 / 6)} ${yTop + depth}L${s + step} ${yTop + depth}`;
    }
    bottom += `L${end} ${yBottom - depth}`;
    for (let i = n - 1; i >= 0; i--) {
      const s = x + i * step;
      bottom += `L${s + step * (5 / 6)} ${yBottom - depth}L${s + step * (23 / 48)} ${yBottom}L${s + step * (17 / 48)} ${yBottom}L${s} ${yBottom - depth}`;
    }
    return `${top}${bottom}Z`;
  }
  function drawMain() {
    const compact = window.matchMedia("(max-width: 760px)").matches;
    const s = presets[presetKey],
      scale = compact ? 34 : 52,
      cy = compact ? 188 : 215,
      under = compact ? 160 : 240;
    const start = under - s.height * scale,
      end = under + s.length * scale;
    const hy = (s.head * scale) / 2,
      r = (s.d * scale) / 2;
    const lengthText = `${s.approximate ? "≈ " : ""}${s.length} mm`;
    const group = (key, markup) =>
      `<g class="dim-group ${key === selectedMeasure ? "" : "is-muted"}">${markup}</g>`;
    $("main-drawing").setAttribute(
      "viewBox",
      compact ? "0 0 500 410" : "0 0 760 420",
    );
    $("main-drawing").innerHTML =
      `<title id="main-svg-title">${escapeText(s.name)} dimensions</title><desc id="main-svg-desc">Thread diameter ${s.d} mm, under-head length ${s.approximate ? "approximately " : ""}${s.length} mm, head diameter ${s.head} mm, head height ${s.height} mm. Pitch is unknown.</desc>${markerDefs("main")}
        <path class="centerline" d="M85 ${cy}H${end + 70}"/>
        <path class="metal" d="${threadPath(under, end, cy, r, 23)}"/>
        <path class="metal" d="M${start + 12} ${cy - hy}H${under}V${cy + hy}H${start + 12}Q${start} ${cy + hy} ${start} ${cy + hy - 12}V${cy - hy + 12}Q${start} ${cy - hy} ${start + 12} ${cy - hy}Z"/>
        ${group("head", vDim("main", compact ? 48 : 84, cy - hy, cy + hy, start, `dₖ = ${s.head} mm`, colors.head, "left"))}
        ${group("height", hDim("main", start, under, cy + hy + 68, cy + hy, cy + hy, `k = ${s.height} mm`, colors.height))}
        ${group("length", hDim("main", under, end, 360, cy + r, cy + r, `L = ${lengthText}`, colors.length))}
        ${group("diameter", vDim("main", end + 64, cy - r, cy + r, end, `d = ${s.d} mm`, colors.diameter))}
        ${group("pitch", `<path d="M${under + 80} ${cy - r}V84H${under + 120}" class="extension" style="color:${colors.pitch}"/><circle cx="${under + 80}" cy="${cy - r}" r="4" fill="${colors.pitch}"/><text x="${under + 128}" y="90" class="dim-text" style="color:${colors.pitch}">P = unknown</text>`)}
        <text x="${start + (under - start) / 2}" y="${cy + 6}" text-anchor="middle" class="svg-text" style="font-size:16px;fill:#52667d">HEAD</text>`;
    $("value-diameter").textContent = `${s.d} mm`;
    $("value-length").textContent = lengthText;
    $("value-head").textContent = `${s.head} mm`;
    $("value-height").textContent = `${s.height} mm`;
    const descriptions = {
      diameter: [
        "Thread diameter · d",
        `Measure across the outer tips of the threads with calipers. A reading near ${s.d} mm suggests M${s.d}. The wider head is measured separately.`,
      ],
      length: [
        "Length under the head · L",
        `Measure from the underside of a raised head to the tip. Your recorded length is ${s.approximate ? "approximately " : ""}${s.length} mm. A flat countersunk head uses a different start point: its top.`,
      ],
      head: [
        "Head diameter · dₖ",
        `Measure the widest distance across the head. Your recorded head diameter is ${s.head} mm. It helps size the recess or space around the head; it does not make this an M${s.head} screw.`,
      ],
      height: [
        "Head height · k",
        `Measure how far the head extends from its underside to its highest point. Your recorded value is ${s.height} mm. The exact underside shape still needs checking.`,
      ],
      pitch: [
        "Thread pitch · P",
        `Measure the spacing from one thread crest to the next, along the screw. Your screw’s pitch is unmeasured. M${s.d} usually has a ${pitches[s.d][0]} mm coarse pitch, but that is a reference value, not a confirmed measurement.`,
      ],
    };
    $("measure-title").textContent = descriptions[selectedMeasure][0];
    $("measure-copy").textContent = descriptions[selectedMeasure][1];
    drawRecord();
  }
  function drawRecord() {
    const s = presets[presetKey];
    const rows = [
      ["Thread diameter", `${s.d} mm · likely M${s.d}`],
      ["Length under head", `${s.approximate ? "≈ " : ""}${s.length} mm`],
      ["Head diameter", `${s.head} mm`],
      ["Head height", `${s.height} mm`],
      ["Thread pitch", "Not measured"],
      ["Head shape / drive", "Not confirmed"],
    ];
    $("record-name").textContent = `${s.name} · likely M${s.d}`;
    $("record-dimensions").innerHTML = rows
      .map(
        (row, i) =>
          `<dt>${row[0]}</dt><dd${i > 3 ? ' class="unknown"' : ""}>${escapeText(row[1])}</dd>`,
      )
      .join("");
    $("plain-description").textContent =
      `${s.quantity ? `${s.quantity} screws: ` : ""}likely M${s.d}, ${s.approximate ? "approximately " : ""}${s.length} mm long under the head, with a ${s.head} mm diameter head and ${s.height} mm head height. Pitch, head shape, and drive are not confirmed.`;
    $("copy-status").textContent = "";
  }
  const termDetails = {
    major: [
      "Major diameter",
      "The largest diameter of the threaded part, measured over the crests. This is the diameter behind a metric name such as M2 or M3. An actual screw can measure slightly below its nominal size.",
      "Major diameter spans the outer crests on opposite sides of the screw, across its axis.",
    ],
    minor: [
      "Minor diameter",
      "The diameter at the bottoms of the grooves, called roots. Think of it as the core left beneath the threads. It is smaller than the major diameter and does not give the M-size.",
      "Minor diameter touches the roots on opposite sides. The threaded core is smaller than the outside diameter.",
    ],
    pitchDiameter: [
      "Pitch diameter",
      "An imaginary cylinder through the threads where the thread ridge and the gap are equally wide in an axial section. It helps determine fit. Ordinary calipers do not directly measure it.",
      "The dashed lines are the sides of an imaginary cylinder. At this level, ridge width and gap width are equal.",
    ],
    pitch: [
      "Thread pitch · P",
      "The distance from one ridge to the next, along the screw. Use a thread-pitch gauge, or measure several gaps and divide by the number of gaps: 11 crests contain 10 gaps. A 0.5 mm pitch repeats every 0.5 mm.",
      "Pitch goes along the screw. For a typical single-start screw, one complete turn also advances it by one pitch.",
    ],
    crest: [
      "Crest & root",
      "The crest is the outer top of a thread ridge. The root is the valley between ridges. They are often flattened or rounded; real screw threads are not infinitely sharp triangles.",
      "Crest = ridge top. Root = groove bottom. Major diameter touches crests; minor diameter touches roots.",
    ],
    flank: [
      "Flank & thread angle",
      "A flank is the sloping side between a crest and a root. The included angle between the flanks of a basic ISO metric thread is 60°. This angle is different from the spiral’s helix angle.",
      "The 60° included angle is shown in an axial section. Thread depth is the radial distance between crest and root.",
    ],
  };
  function drawThread() {
    // Enlarged ISO-like profile, not a dimensioned standard or tolerance model.
    const x = 65,
      end = 510,
      cy = 198,
      radius = 82,
      pitch = (end - x) / 6,
      depth = pitch * 0.613434;
    const yTop = cy - radius,
      yBottom = cy + radius,
      rootTop = yTop + depth,
      rootBottom = yBottom - depth;
    const pitchTop = yTop + pitch * 0.3247595,
      pitchBottom = yBottom - pitch * 0.3247595;
    const crestX = x + pitch * (20 / 48),
      rootX = x + pitch * (11 / 12),
      valleyX = x + pitch * (11 / 12) + pitch * 2;
    const feature = (name, content) =>
      `<g class="thread-feature ${name === selectedTerm ? "active" : ""}">${content}</g>`;
    $("thread-drawing").innerHTML =
      `<title id="thread-svg-title">${termDetails[selectedTerm][0]} on a screw thread</title><desc id="thread-svg-desc">${escapeText(termDetails[selectedTerm][2])} Schematic profile, not to scale.</desc>${markerDefs("thread")}
        <path class="metal" d="${threadPath(x, end, cy, radius, pitch)}"/>
        <path class="centerline" d="M43 ${cy}H550"/><text x="65" y="${cy - 9}" class="svg-text" style="font-size:14px;fill:#56677a">screw axis</text>
        ${feature("major", `<path d="M55 ${yTop}H558M55 ${yBottom}H558" stroke="#2455c6" fill="none" stroke-width="2"/>${vDim("thread", 572, yTop, yBottom, 510, "Major diameter", colors.diameter)}`)}
        ${feature("minor", `<path d="M55 ${rootTop}H605M55 ${rootBottom}H605" stroke="#75439c" fill="none" stroke-width="2"/>${vDim("thread", 622, rootTop, rootBottom, 510, "Minor diameter", colors.head)}`)}
        ${feature("pitchDiameter", `<path d="M55 ${pitchTop}H565M55 ${pitchBottom}H565" stroke="#196e51" fill="none" stroke-width="2" stroke-dasharray="9 5"/>${vDim("thread", 585, pitchTop, pitchBottom, 510, "Pitch diameter", colors.length)}<text x="64" y="345" class="svg-text" style="fill:#196e51;font-size:16px">At this level: ridge width = gap width</text>`)}
        ${feature("pitch", hDim("thread", crestX, crestX + pitch, 64, yTop, yTop, "Pitch P", colors.pitch) + `<circle cx="${crestX}" cy="${yTop}" r="4" fill="${colors.pitch}"/><circle cx="${crestX + pitch}" cy="${yTop}" r="4" fill="${colors.pitch}"/>`)}
        ${feature("crest", `<path d="M${crestX} ${yTop} 145 64h70M${rootX} ${rootTop}l52 172h70" fill="none" stroke="#a54b0c" stroke-width="1.6"/><circle cx="${crestX}" cy="${yTop}" r="4" fill="#a54b0c"/><circle cx="${rootX}" cy="${rootTop}" r="4" fill="#a54b0c"/><text x="220" y="70" class="svg-text" style="fill:#a54b0c">Crest</text><text x="262" y="340" class="svg-text" style="fill:#a54b0c">Root</text>`)}
        ${feature("flank", `<path d="M${valleyX - 7} ${rootTop}l-26-45m33 45 26-45" stroke="#a54b0c" stroke-width="3" fill="none"/><path d="M${valleyX - 19} ${rootTop - 24}Q${valleyX - 3} ${rootTop - 37} ${valleyX + 12} ${rootTop - 24}" fill="none" stroke="#a54b0c" stroke-width="1.5"/><text x="${valleyX - 4}" y="83" class="svg-text" text-anchor="middle" style="fill:#a54b0c">60°</text><path d="M${valleyX + 17} ${rootTop - 22} 372 66h35" fill="none" stroke="#a54b0c" stroke-width="1.5"/><text x="415" y="72" class="svg-text" style="fill:#a54b0c">Flank</text>${vDim("thread", 550, yTop, rootTop, 510, "Depth", colors.pitch)}`)}
        <text x="65" y="380" class="svg-text" style="font-size:14px;fill:var(--muted)">Axial section · schematic, with thread detail enlarged</text>`;
    $("term-title").textContent = termDetails[selectedTerm][0];
    $("term-copy").textContent = termDetails[selectedTerm][1];
    $("thread-caption").textContent = termDetails[selectedTerm][2];
  }
  const headNames = {
    pan: "Pan head",
    button: "Button head",
    cap: "Socket cap head",
    countersunk: "Flat countersunk head",
    hex: "Hex head",
  };
  function headShape(type, under, cy, d, scale) {
    const half = d * scale,
      height =
        (type === "cap"
          ? d
          : type === "countersunk"
            ? d * 0.55
            : type === "hex"
              ? d * 0.65
              : type === "button"
                ? d * 0.48
                : d * 0.65) * scale;
    const r = (d * scale) / 2;
    const start = under - height;
    let path;
    if (type === "countersunk")
      path = `M${start} ${cy - half}H${start + height * 0.13}L${under} ${cy - r}V${cy + r}L${start + height * 0.13} ${cy + half}H${start}Z`;
    else if (type === "button")
      path = `M${under} ${cy - half}Q${start} ${cy - half} ${start} ${cy}Q${start} ${cy + half} ${under} ${cy + half}Z`;
    else if (type === "cap")
      path = `M${start + 3} ${cy - half * 0.82}H${under}V${cy + half * 0.82}H${start + 3}L${start} ${cy + half * 0.82 - 4}V${cy - half * 0.82 + 4}Z`;
    else if (type === "hex")
      path = `M${start + 5} ${cy - half * 0.83}H${under - 4}L${under} ${cy - half * 0.6}V${cy + half * 0.6}L${under - 4} ${cy + half * 0.83}H${start + 5}L${start} ${cy + half * 0.6}V${cy - half * 0.6}Z`;
    else
      path = `M${under} ${cy - half}H${start + height * 0.5}Q${start} ${cy - half} ${start} ${cy - half + height * 0.5}V${cy + half - height * 0.5}Q${start} ${cy + half} ${start + height * 0.5} ${cy + half}H${under}Z`;
    return { markup: `<path class="metal" d="${path}"/>`, start, height, half };
  }
  const variation = { diameter: 3, length: 10, fine: false, head: "pan" };
  function variationControls() {
    const parent = $("guide-choices");
    parent.replaceChildren();
    const set = (property, value) => {
      variation[property] = value;
      variationControls();
      drawVariation();
    };
    const pair = pitches[variation.diameter];
    choiceCards(
      parent,
      "Thread diameter",
      Object.keys(pitches)
        .map(Number)
        .sort((a, b) => a - b)
        .map((d) => [d, "M" + d]),
      variation.diameter,
      (v) => set("diameter", v),
    );
    choiceCards(
      parent,
      "Nominal length",
      [6, 8, 10, 12, 16, 20].map((l) => [l, l + " mm"]),
      variation.length,
      (v) => set("length", v),
    );
    choiceCards(
      parent,
      "Thread pitch",
      [
        [false, "Coarse · " + pair[0] + " mm"],
        [true, "Fine · " + pair[1] + " mm"],
      ],
      variation.fine,
      (v) => set("fine", v),
    );
  }
  function drawVariation() {
    const { diameter: d, length: L, fine, head: type } = variation,
      P = pitches[d][fine ? 1 : 0];
    const scale = 25,
      cy = 145,
      xTop = 95;
    const headHeight =
      (type === "cap"
        ? d
        : type === "countersunk"
          ? d * 0.55
          : type === "hex"
            ? d * 0.65
            : type === "button"
              ? d * 0.48
              : d * 0.65) * scale;
    const under = xTop + headHeight;
    const startDim = type === "countersunk" ? xTop : under;
    const end = startDim + L * scale;
    const h = headShape(type, under, cy, d, scale);
    const threadStart = under;
    const surface = type === "countersunk" ? xTop : under;
    $("variation-drawing").setAttribute(
      "viewBox",
      `0 0 ${Math.max(520, end + 105)} 310`,
    );
    $("variation-drawing").innerHTML =
      `<title id="variation-svg-title">${headNames[type]}, M${d} by ${P} by ${L}</title><desc id="variation-svg-desc">${type === "countersunk" ? "Nominal length includes the flat countersunk head." : "Nominal length is measured under the head."} Illustrative head proportions.</desc>${markerDefs("var")}
        <path d="M${surface} 30V260" fill="none" stroke="#9faebb" stroke-width="1" stroke-dasharray="5 5"/><text x="${surface + 10}" y="42" class="svg-text" style="font-size:15px;fill:var(--muted)">Seating surface</text>
        <path class="centerline" d="M${xTop - 20} ${cy}H${end + 28}"/>
        <path class="metal" d="${threadPath(threadStart, end, cy, (d * scale) / 2, P * scale)}"/>${h.markup}
        ${hDim("var", startDim, end, 275, cy + h.half, cy + (d * scale) / 2, `L = ${L} mm${type === "countersunk" ? " · head included" : ""}`, colors.length)}
        ${vDim("var", end + 40, cy - (d * scale) / 2, cy + (d * scale) / 2, end, `d = ${d} mm`, colors.diameter)}
        <text x="${(under + end) / 2}" y="${cy - (d * scale) / 2 - 30}" text-anchor="middle" class="dim-text" style="color:${colors.pitch}">P = ${P} mm</text>`;
    $("variation-name").textContent = `M${d} × ${P} × ${L}`;
    $("variation-kind").textContent =
      `${headNames[type]} · ${fine ? "fine" : "coarse"} pitch`;
    $("head-rule-title").textContent =
      type === "countersunk"
        ? "Include the flat head."
        : "Measure under the head.";
    $("head-rule-copy").textContent =
      type === "countersunk"
        ? "A flat countersunk head sits flush in a matching countersink. Measure from its flat top to the tip, including the head."
        : `For a ${headNames[type].toLowerCase()}, the nominal length runs from the underside to the tip. The head sits above the surface.`;
    $("pitch-rule-title").textContent = `${P} mm between ridges.`;
    $("pitch-rule-copy").textContent = fine
      ? `Fine pitch has closer ridges than the usual ${pitches[d][0]} mm coarse pitch for M${d}. A matching diameter alone is not enough.`
      : `Coarse is the usual pitch for M${d}. Fine pitch packs more ridges into the same length. The mating hole must match.`;
    guide
      .querySelectorAll("[data-head]")
      .forEach((button) =>
        button.setAttribute(
          "aria-pressed",
          String(button.dataset.head === type),
        ),
      );
  }
  guide.querySelectorAll("[data-preset]").forEach((button) =>
    button.addEventListener("click", () => {
      presetKey = button.dataset.preset;
      guide
        .querySelectorAll("[data-preset]")
        .forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      drawMain();
    }),
  );
  guide.querySelectorAll("[data-measure]").forEach((button) =>
    button.addEventListener("click", () => {
      selectedMeasure = button.dataset.measure;
      guide
        .querySelectorAll("[data-measure]")
        .forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      drawMain();
    }),
  );
  guide.querySelectorAll("[data-term]").forEach((button) =>
    button.addEventListener("click", () => {
      selectedTerm = button.dataset.term;
      guide
        .querySelectorAll("[data-term]")
        .forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      drawThread();
    }),
  );
  variationControls();
  guide.querySelectorAll("[data-head]").forEach((button) => {
    const h = headShape(button.dataset.head, 65, 50, 3, 9);
    button.querySelector("svg").innerHTML =
      `<path class="metal" d="${threadPath(65, 139, 50, 13.5, 9)}"/>${h.markup}`;
    button.addEventListener("click", () => {
      variation.head = button.dataset.head;
      drawVariation();
    });
  });
  $("copy-note").addEventListener("click", async () => {
    const description = `${$("record-name").textContent}\n${$("plain-description").textContent}`;
    try {
      if (!navigator.clipboard?.writeText)
        throw new Error("Clipboard unavailable");
      await navigator.clipboard.writeText(description);
      $("copy-status").textContent = "Description copied.";
    } catch {
      const range = document.createRange();
      range.selectNodeContents($("plain-description"));
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      $("copy-status").textContent =
        "Description selected. Press ⌘C on Mac or Ctrl+C to copy.";
    }
  });
  window.matchMedia("(max-width: 760px)").addEventListener("change", () => {
    drawMain();
    drawVariation();
  });
  drawMain();
  drawThread();
  drawVariation();
})();
