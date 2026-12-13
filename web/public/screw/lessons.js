"use strict";
// Dimensions are in millimetres. The selected size supplies the model geometry.
const families = {
  machine: {
    name: "Machine",
    title: "Machine screw",
    head: "Socket cap",
    drive: "Hex socket",
    finish: "Stainless steel",
    defaultDiameter: 6,
    defaultLength: 20,
    frameLength: 32,
    tint: 0xb4c0c5,
    overview:
      "A machine screw follows a thread that already exists. The diameter and pitch must match the nut or tapped hole.",
    clue: "Look at the tip",
    clueNote: "This one has a blunt end and closely spaced threads.",
    shank:
      "Threads run almost to the head on this example. The short chamfer at the end helps the first thread enter a matching hole.",
  },
  wood: {
    name: "Wood",
    title: "Wood screw",
    head: "Flat countersunk",
    drive: "Slotted",
    finish: "Brass",
    defaultDiameter: 4,
    defaultLength: 28,
    frameLength: 34,
    tint: 0xd9a75d,
    overview:
      "A wood screw cuts a path into wood fibres. This traditional pattern has a sharp point, deep threads and a smooth section below the head.",
    clue: "Find the smooth shank",
    clueNote:
      "It lets the upper piece slide over this section as the joint draws together.",
    shank:
      "The smooth shank occupies the upper part of this screw. Below it, deep threads grip the wood and taper to a sharp point.",
  },
  sheet: {
    name: "Sheet metal",
    title: "Sheet-metal screw",
    head: "Pan head",
    drive: "Cross recess",
    finish: "Zinc-plated steel",
    defaultDiameter: 4.2,
    defaultLength: 16,
    frameLength: 26,
    tint: 0xb4c4cc,
    overview:
      "This pointed sheet-metal screw forms a mating thread in a correctly sized pilot hole. Its threads extend nearly to the underside of the head.",
    clue: "Follow the thread",
    clueNote:
      "It runs onto the tapered point. A self-drilling version has a drill-shaped tip.",
    shank:
      "This example carries thread along almost its whole shank. The pointed end enters a pilot hole and the following threads engage the sheet.",
  },
};
// Socket cap heads: ISO 4762 chart, Teng Tools. Fine pitches: TR Fastenings.
// Slotted wood heads and pan tapping heads: Fuller DIN 97 / DIN 7981 tables.
// Wood pitch and root diameters: Killich DIN 7998 table.
const dimensions = {
  machine: {
    2: { head: 3.8, height: 2, key: 1.5, pitch: 0.4, fine: 0.25 },
    3: { head: 5.5, height: 3, key: 2.5, pitch: 0.5, fine: 0.35 },
    4: { head: 7, height: 4, key: 3, pitch: 0.7, fine: 0.5 },
    5: { head: 8.5, height: 5, key: 4, pitch: 0.8, fine: 0.5 },
    6: { head: 10, height: 6, key: 5, pitch: 1, fine: 0.75 },
    8: { head: 13, height: 8, key: 6, pitch: 1.25, fine: 1 },
  },
  wood: {
    3.5: { head: 6.5, height: 1.93, pitch: 1.6, root: 2.4 },
    4: { head: 7.5, height: 2.2, pitch: 1.8, root: 2.8 },
    4.5: { head: 8.3, height: 2.35, pitch: 2, root: 3.1 },
    5: { head: 9.2, height: 2.5, pitch: 2.2, root: 3.5 },
    5.5: { head: 10.2, height: 2.75, pitch: 2.4, root: 3.8 },
  },
  sheet: {
    3.5: { head: 6.9, height: 2.6, pitch: 1.3 },
    4.2: { head: 8.2, height: 3.05, pitch: 1.4 },
    4.8: { head: 9.5, height: 3.55, pitch: 1.6 },
    5.5: { head: 10.8, height: 3.95, pitch: 1.8 },
  },
};
const lengths = {
  machine: [12, 16, 20, 25],
  wood: [20, 25, 28, 30],
  sheet: [13, 16, 19, 22],
};
function diameterName(k, d) {
  return k === "machine" ? "M" + d : k === "sheet" ? "ST" + d : d + " mm";
}
function specimen(k, settings) {
  const base = families[k],
    d = settings.nominal,
    L = settings.length,
    series = dimensions[k][d];
  const pitch = settings.fine ? series.fine : series.pitch;
  const depth =
    k === "machine"
      ? 0.61343 * pitch
      : k === "wood"
        ? (d - series.root) / 2
        : 0.315 * pitch;
  const neck =
    k === "wood"
      ? L * 0.28
      : k === "machine"
        ? Math.max(pitch * 0.7, L - (2 * d + 12))
        : 0.3 * pitch;
  return {
    ...base,
    head:
      k === "machine" && settings.drive === "Slotted"
        ? "Cylindrical head"
        : base.head,
    radius: d / 2,
    length: L,
    headR: series.head / 2,
    headH: series.height,
    keyWidth: series.key,
    pitch,
    depth,
    neck,
    point: k === "machine" ? pitch * 0.55 : k === "wood" ? d * 1.2 : d * 0.83,
    size:
      k === "machine"
        ? `M${d} × ${pitch} × ${L}`
        : `${k === "sheet" ? "ST" : ""}${d} × ${L} mm`,
  };
}
const topics = [
  "Family",
  "Head & drive",
  "Shank & point",
  "Thread pitch",
  "Diameter",
  "Length",
];
function lessonFor(key, step, options) {
  const f = specimen(key, options),
    wood = key === "wood",
    machine = key === "machine",
    p = f.pitch;
  const threadTerms = {
    pitch: [
      "Thread pitch",
      "Pitch is the distance along the axis from one thread crest to the next. On this single-start thread, one full turn advances the screw by one pitch.",
      "Between two crests",
      machine
        ? "The brass nut stays fixed. Turn the screw and watch how far its head travels."
        : p + " mm along the screw axis.",
      "Pitch · " + p + " mm",
    ],
    crest: [
      "Crest & root",
      "The crest is the outer edge of a thread ridge. The root is the valley where the two neighboring flanks meet.",
      "From ridge to valley",
      "Thread depth runs radially from crest to root.",
      "Crest & root",
    ],
    flank: [
      "Thread flank",
      "The flank is the sloping side of the ridge. The flanks of an engaged thread carry the load between the screw and the mating material.",
      "Between crest and root",
      machine
        ? "The basic metric profile has a 60° included angle."
        : "The slope and depth vary between screw designs.",
      "Flank",
    ],
  };
  const diameters = {
    major: [
      "Major diameter",
      "Measure across opposite thread crests. This is the widest diameter of the threaded portion.",
      "Across the crests",
      "The illustrated outer diameter is " + f.radius * 2 + " mm.",
      "Major diameter · " + 2 * f.radius + " mm",
    ],
    minor: [
      "Minor diameter",
      "Measure across the roots of the external thread. This is the diameter of the solid core beneath the ridges.",
      "Across the roots",
      "The roots are the deepest parts of the thread grooves.",
      "Minor diameter",
    ],
    pitch: [
      "Pitch diameter",
      "Imagine a cylinder passing through the flanks where a ridge and its gap are equally wide in the basic thread profile. Its diameter is the pitch diameter.",
      "Inside the thread profile",
      "Pitch diameter runs across the screw. Thread pitch runs along it.",
      "Pitch diameter",
    ],
  };
  const rows = [
    [
      f.title,
      f.overview,
      f.clue,
      f.clueNote,
      wood ? "Smooth shank" : machine ? "Blunt tip" : "Pointed tip",
    ],
    [
      "Head & drive",
      {
        "Hex socket":
          "A hex key fits the six flat sides of this recess. Its width across flats gives the key size.",
        Slotted:
          "A flat-blade driver fits the straight slot across the head. The slot walls transmit torque as the driver turns.",
        "Cross recess":
          "The driver engages the four arms of this cross-shaped recess to turn the screw.",
      }[options.drive],
      wood
        ? "Sits flush in a countersink"
        : machine
          ? options.drive === "Hex socket"
            ? "Socket cap head"
            : "Cylindrical head"
          : "Pan head",
      wood
        ? "A matching countersink supports the conical underside."
        : machine
          ? "A cylindrical head with a flat seating face."
          : "A broad, flat underside bears on the surface.",
      options.drive,
    ],
    [
      "Shank & point",
      machine && f.neck > f.pitch
        ? "This longer screw has a smooth shank below the head. The threaded portion ends in a short chamfer."
        : f.shank,
      wood || (machine && f.neck > f.pitch)
        ? "Partially threaded"
        : "Fully threaded example",
      wood
        ? "The shank is the body beneath the head, including the smooth section."
        : "The shank is the body beneath the head. Here, threads cover most of it.",
      wood ? "Smooth shank" : machine ? "Blunt tip" : "Pointed tip",
    ],
    threadTerms[options.threadTerm],
    diameters[options.diameter],
    [
      "Nominal length",
      wood
        ? "For this flat countersunk head, measure from the flat top to the tip. The whole head fits inside the nominal length."
        : "Measure from the flat seating face under the head to the tip. The head sits above the surface.",
      wood ? "Include the flat head" : "Start under the head",
      f.length + " mm on this example.",
      "Length · " + f.length + " mm",
    ],
  ];
  return rows[step];
}
