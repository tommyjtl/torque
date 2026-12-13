// Bundle with bun build viewer-source.js --format=iife --minify --outfile=public/screw/assets/viewer.js
import * as T from "../vendor/three/three.module.min.js";
const TAU = Math.PI * 2,
  clamp = T.MathUtils.clamp;
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
function studio(renderer) {
  const width = 256,
    height = 128,
    pixels = new Float32Array(width * height * 4);
  for (let j = 0; j < height; j++)
    for (let i = 0; i < width; i++) {
      const u = i / width,
        v = j / height;
      const panel = (cx, cy, w, h, power) => {
        const x = Math.min(Math.abs(u - cx), 1 - Math.abs(u - cx)) / w,
          y = Math.abs(v - cy) / h;
        return power * Math.exp(-Math.pow(x, 8) - Math.pow(y, 8));
      };
      const cool =
        panel(0.18, 0.56, 0.075, 0.33, 3.8) +
        panel(0.74, 0.78, 0.29, 0.065, 2.5);
      const warm =
        panel(0.47, 0.45, 0.034, 0.38, 4.1) +
        panel(0.92, 0.47, 0.11, 0.16, 1.4);
      const base = 0.035 + 0.12 * Math.max(0, v - 0.36);
      pixels.set(
        [
          base + cool * 0.87 + warm,
          base + cool * 0.96 + warm * 0.96,
          base + cool + warm * 0.85,
          1,
        ],
        (j * width + i) * 4,
      );
    }
  const texture = new T.DataTexture(
    pixels,
    width,
    height,
    T.RGBAFormat,
    T.FloatType,
  );
  texture.mapping = T.EquirectangularReflectionMapping;
  texture.needsUpdate = true;
  const pmrem = new T.PMREMGenerator(renderer),
    target = pmrem.fromEquirectangular(texture);
  texture.dispose();
  pmrem.dispose();
  return target;
}
function surface(rows, sides, sample) {
  const pts = [],
    indices = [];
  for (let row = 0; row <= rows; row++)
    for (let i = 0; i <= sides; i++) {
      const a = (TAU * i) / sides,
        [y, r] = sample(row / rows, a);
      pts.push(r * Math.cos(a), y, -r * Math.sin(a));
      if (row < rows && i < sides) {
        const k = row * (sides + 1) + i;
        indices.push(
          k,
          k + 1,
          k + sides + 1,
          k + 1,
          k + sides + 2,
          k + sides + 1,
        );
      }
    }
  const geometry = new T.BufferGeometry();
  geometry.setAttribute("position", new T.Float32BufferAttribute(pts, 3));
  geometry.setIndex(indices);
  geometry.computeVertexNormals();
  const normals = geometry.getAttribute("normal"),
    v = new T.Vector3(),
    other = new T.Vector3();
  for (let row = 0; row <= rows; row++) {
    const first = row * (sides + 1),
      last = first + sides;
    v.fromBufferAttribute(normals, first)
      .add(other.fromBufferAttribute(normals, last))
      .normalize();
    normals.setXYZ(first, v.x, v.y, v.z);
    normals.setXYZ(last, v.x, v.y, v.z);
  }
  return geometry;
}
function polygonRadius(angle, sides, inradius) {
  const step = TAU / sides;
  return (
    inradius /
    Math.cos(((((angle + step / 2) % step) + step) % step) - step / 2)
  );
}
function makeScrew(key, f, opt) {
  const group = new T.Group(),
    metal = new T.MeshStandardMaterial({
      color: f.tint,
      metalness: 0.98,
      roughness: key === "wood" ? 0.28 : 0.31,
      side: T.DoubleSide,
    });
  const recess = new T.MeshStandardMaterial({
    color: new T.Color(f.tint).multiplyScalar(0.38),
    metalness: 0.83,
    roughness: 0.49,
    side: T.DoubleSide,
  });
  const length = f.length - (key === "wood" ? f.headH : 0),
    radius = f.radius;
  function add(g, part, mat = metal) {
    const m = new T.Mesh(g, mat);
    m.userData.part = part;
    group.add(m);
    return m;
  }
  const meshBody = surface(
    Math.ceil((length / opt.pitch) * 29),
    112,
    (t, a) => {
      const y = -length + length * t,
        below = -y;
      const phase = (((y / opt.pitch - a / TAU) % 1) + 1) % 1;
      const ridge = clamp((0.5 - Math.abs(phase - 0.5) - 0.095) / 0.32, 0, 1);
      const amplitude = clamp((below - f.neck + 0.4) / 0.65, 0, 1);
      const taper =
        key === "machine"
          ? 0.84 + 0.16 * clamp((y + length) / f.point, 0, 1)
          : clamp((y + length) / f.point, 0.015, 1);
      const neckRadius = key === "wood" ? radius - 0.3 : radius - 0.07;
      const r =
        T.MathUtils.lerp(
          neckRadius,
          radius - f.depth + ridge * f.depth,
          amplitude,
        ) * taper;
      return [y, r];
    },
  );
  add(meshBody, "body");
  const foot = add(
    new T.CircleGeometry(key === "machine" ? radius * 0.75 : 0.025, 72),
    "body",
  );
  foot.rotation.x = Math.PI / 2;
  foot.position.y = -length + 0.006;
  const R = f.headR,
    H = f.headH;
  let profile =
    key === "machine"
      ? [
          [0.64, 0],
          [0.94, 0],
          [1, 0.05],
          [1, 0.9],
          [0.97, 0.95],
          [0.9, 1],
        ]
      : key === "wood"
        ? [
            [0.42, 0],
            [1, 0.91],
            [1, 0.98],
            [0.97, 1],
          ]
        : [
            [0.47, 0],
            [0.92, 0],
            [0.99, 0.11],
            [1, 0.27],
            [0.96, 0.53],
            [0.83, 0.78],
            [0.62, 0.94],
            [0.48, 1],
          ];
  const sides = key === "machine" ? 320 : 160;
  for (let i = 1; i < profile.length; i++) {
    const [r0, y0] = profile[i - 1],
      [r1, y1] = profile[i];
    add(
      surface(1, sides, (t, a) => {
        const y = T.MathUtils.lerp(y0, y1, t);
        const knurl =
          key === "machine" && y > 0.01 && y < 0.96
            ? 0.008 * (0.5 + 0.5 * Math.cos(a * 64))
            : 0;
        return [H * y, R * (T.MathUtils.lerp(r0, r1, t) - knurl)];
      }),
      "head",
    );
  }
  function hole(a) {
    if (opt.drive === "Hex socket") return polygonRadius(a, 6, f.keyWidth / 2);
    const x = Math.abs(Math.cos(a)),
      z = Math.abs(Math.sin(a)),
      arm = R * (key === "sheet" ? 0.44 : 0.6),
      w = R * 0.09;
    const slot = Math.min(arm / Math.max(x, 0.0001), w / Math.max(z, 0.0001));
    if (opt.drive === "Slotted") return slot;
    return Math.max(
      slot,
      Math.min(w / Math.max(x, 0.0001), arm / Math.max(z, 0.0001)),
    );
  }
  const floorRatio = opt.drive === "Hex socket" ? 1 : 0.83;
  const crown = profile.at(-1)[0] * R,
    holeN = 240;
  add(
    surface(1, holeN, (t, a) => [H, T.MathUtils.lerp(crown, hole(a), t)]),
    "head",
  );
  add(
    surface(1, holeN, (t, a) => [
      H * (1 - 0.48 * t),
      hole(a) * T.MathUtils.lerp(1, floorRatio, t),
    ]),
    "head",
    recess,
  );
  add(
    surface(1, holeN, (t, a) => [H * 0.52, hole(a) * floorRatio * (1 - t)]),
    "head",
    recess,
  );
  return { group, length };
}
function cutawayNut(radius, pitch, position, depth) {
  const group = new T.Group(),
    m = new T.MeshStandardMaterial({
      color: 0xb89858,
      metalness: 0.7,
      roughness: 0.32,
      side: T.DoubleSide,
    });
  const outside = radius * 1.67,
    h = radius * 1.55,
    start = 0.11 * TAU,
    end = 0.82 * TAU,
    sides = 90,
    rows = 60;
  const p = [],
    idx = [];
  function point(a, y, r) {
    return [Math.cos(a) * r, y, -Math.sin(a) * r];
  }
  function outsideR(a) {
    return polygonRadius(a, 6, outside);
  }
  function insideR(a, y) {
    const phase = ((((y + position) / pitch - a / TAU) % 1) + 1) % 1;
    return (
      radius +
      0.05 -
      depth +
      depth * clamp((0.5 - Math.abs(phase - 0.5) - 0.095) / 0.32, 0, 1)
    );
  }
  function patch(n, k, sample) {
    const off = p.length / 3;
    for (let j = 0; j <= k; j++)
      for (let i = 0; i <= n; i++) {
        p.push(...sample(i / n, j / k));
        if (i < n && j < k) {
          const l = off + j * (n + 1) + i;
          idx.push(l, l + 1, l + n + 1, l + 1, l + n + 2, l + n + 1);
        }
      }
  }
  for (const outer of [true, false])
    patch(sides, outer ? 1 : rows, (s, t) => {
      const a = start + (end - start) * s,
        y = (t - 0.5) * h;
      return point(a, y, outer ? outsideR(a) : insideR(a, y));
    });
  for (const y of [-h / 2, h / 2])
    patch(sides, 1, (s, t) => {
      const a = start + (end - start) * s;
      return point(a, y, T.MathUtils.lerp(insideR(a, y), outsideR(a), t));
    });
  for (const a of [start, end])
    patch(1, rows, (s, t) => {
      const y = (t - 0.5) * h;
      return point(a, y, T.MathUtils.lerp(insideR(a, y), outsideR(a), s));
    });
  const g = new T.BufferGeometry();
  g.setAttribute("position", new T.Float32BufferAttribute(p, 3));
  g.setIndex(idx);
  g.computeVertexNormals();
  group.add(new T.Mesh(g, m));
  return group;
}
function disposeGroup(group) {
  if (!group) return;
  const mats = new Set();
  group.traverse((o) => {
    o.geometry?.dispose();
    if (o.material) mats.add(o.material);
  });
  mats.forEach((m) => m.dispose());
  group.removeFromParent();
}
window.createAtlasViewer = function (canvas, events) {
  const renderer = new T.WebGLRenderer({
    canvas,
    alpha: true,
    antialias: true,
    powerPreference: "low-power",
  });
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.setClearColor(0, 0);
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.8;
  const scene = new T.Scene(),
    camera = new T.OrthographicCamera(-1, 1, 1, -1, 0.1, 400);
  camera.position.z = 100;
  const env = studio(renderer);
  scene.environment = env.texture;
  const light = new T.DirectionalLight(0xf6fbff, 1.4);
  light.position.set(-4, 9, 8);
  scene.add(light, new T.HemisphereLight(0xe4edff, 0x506172, 0.5));
  const pivot = new T.Group(),
    assembly = new T.Group();
  scene.add(pivot);
  pivot.add(assembly);
  const cast = new T.Raycaster(),
    pointers = new Map();
  let screw,
    nut,
    witness,
    ghost,
    key,
    f,
    step,
    opt,
    length,
    width = 1,
    height = 1,
    signature = "",
    frame = 0,
    time = 0,
    spinStart = null,
    progress = 0,
    lastCopy = false;
  let zoom = 1,
    scale = 1,
    rx = 0.36,
    ry = 0,
    rz = 0.94,
    tx = rx,
    ty = ry,
    tz = rz,
    focus = 0,
    targetFocus = 0;
  function wake() {
    if (!frame && !renderer.getContext().isContextLost())
      frame = requestAnimationFrame(draw);
  }
  function setView() {
    tx =
      step === 1
        ? 0.98
        : step === 5 || step === 4
          ? 0.04
          : step === 3
            ? 0.42
            : 0.36;
    ty = 0;
    tz = step === 1 ? 0.68 : step === 3 ? 1.2 : step >= 4 ? 1.34 : 0.94;
    zoom = step === 1 ? 1.33 : step === 3 ? 1.02 : 1;
    targetFocus = step === 1 ? (length + f.headH) * 0.18 : 0;
    wake();
  }
  function set(k, s, o, modelSpec, keepView) {
    const next = [k, o.drive, o.pitch, o.nominal, o.length].join("/");
    if (signature !== next) {
      disposeGroup(ghost);
      disposeGroup(screw);
      disposeGroup(nut);
      nut = null;
      witness = null;
      ghost = null;
      f = modelSpec;
      key = k;
      const model = makeScrew(k, f, o);
      screw = model.group;
      length = model.length;
      assembly.add(screw);
      if (k === "machine") {
        nut = cutawayNut(f.radius, o.pitch, -length * 0.57, f.depth);
        assembly.add(nut);
        nut.position.y = -length * 0.57;
        const ink = new T.MeshBasicMaterial({ color: 0xe6fa86 });
        witness = new T.Mesh(
          new T.BoxGeometry(f.headR * 0.26, 0.06, 0.16),
          ink,
        );
        screw.add(witness);
        witness.position.set(f.headR * 0.71, f.headH + 0.04, 0);
        ghost = new T.Mesh(
          new T.TorusGeometry(f.headR * 0.91, 0.045, 5, 96),
          ink.clone(),
        );
        ghost.rotation.x = Math.PI / 2;
        ghost.position.y = f.headH + 0.02;
        assembly.add(ghost);
      }
      signature = next;
    }
    step = s;
    opt = { ...o };
    progress = 0;
    spinStart = null;
    lastCopy = false;
    screw.rotation.y = 0;
    screw.position.y = 0;
    const demo = step === 3 && key === "machine" && opt.threadTerm === "pitch";
    if (nut) {
      nut.visible = !!demo;
      witness.visible = !!demo;
      ghost.visible = false;
    }
    if (keepView) wake();
    else setView();
  }
  function project(x, y, z = 0) {
    const v = new T.Vector3(x, y, z);
    screw.localToWorld(v);
    v.project(camera);
    return { x: ((v.x + 1) * width) / 2, y: ((1 - v.y) * height) / 2 };
  }
  function highlight() {
    const r = f.radius,
      shaft = -length * 0.35;
    let anchor,
      bracket = [];
    const axis = new T.Vector3(0, 1, 0).applyQuaternion(
      screw.getWorldQuaternion(new T.Quaternion()),
    );
    const side = new T.Vector3()
      .crossVectors(axis, new T.Vector3(0, 0, 1))
      .normalize();
    const inverse = screw.getWorldQuaternion(new T.Quaternion()).invert();
    side.applyQuaternion(inverse);
    const edge = (y, rad, direction = side) =>
      project(direction.x * rad, y, direction.z * rad);
    if (step === 0)
      anchor =
        key === "sheet"
          ? edge(-length + 0.8, 0.4)
          : key === "wood"
            ? edge(-f.neck * 0.51, r - 0.3)
            : edge(-length + 0.18, r * 0.83);
    if (step === 1) anchor = project(0, f.headH + 0.01, 0);
    if (step === 2)
      anchor =
        key === "wood" ? edge(-f.neck * 0.51, r - 0.3) : project(0, -length, 0);
    if (step === 3) {
      const a = Math.atan2(-side.z, side.x);
      const y =
        (Math.round(shaft / opt.pitch - a / TAU - 0.5) + a / TAU + 0.5) *
        opt.pitch;
      if (lastCopy && opt.threadTerm === "pitch") {
        const headEdge = f.headR * 0.96;
        bracket = [
          edge(f.headH, headEdge),
          edge(f.headH + opt.pitch, headEdge),
        ];
        anchor = edge(f.headH + opt.pitch / 2, headEdge);
      } else if (opt.threadTerm === "pitch") {
        bracket = [edge(y, r), edge(y + opt.pitch, r)];
        anchor = edge(y + opt.pitch / 2, r);
      } else if (opt.threadTerm === "crest") {
        bracket = [edge(y, r), edge(y + opt.pitch * 0.5, r - f.depth)];
        anchor = bracket[0];
      } else anchor = edge(y + opt.pitch * 0.25, r - f.depth * 0.45);
    }
    if (step === 4) {
      const d =
        opt.diameter === "major"
          ? r
          : opt.diameter === "minor"
            ? r - f.depth
            : r - (key === "machine" ? 0.32476 * opt.pitch : f.depth * 0.5);
      const y = -length * 0.58;
      bracket = [edge(y, d), edge(y, -d)];
      anchor = bracket[0];
    }
    if (step === 5) {
      const y = key === "wood" ? f.headH : 0;
      bracket = [edge(y, -f.headR * 1.23), edge(-length, -f.headR * 1.23)];
      anchor = bracket[0];
    }
    events.annotation(anchor, bracket, width, height);
  }
  function draw(now) {
    frame = 0;
    if (!screw) return;
    const dt = Math.min(70, now - (time || now));
    time = now;
    const a = reduced.matches ? 1 : 1 - Math.exp(-dt * 0.014);
    rx += (tx - rx) * a;
    ry += (ty - ry) * a;
    rz += (tz - rz) * a;
    scale += (zoom - scale) * a;
    focus += (targetFocus - focus) * a;
    if (spinStart !== null) {
      const t = reduced.matches ? 1 : clamp((now - spinStart) / 1900, 0, 1);
      progress = t * t * (3 - 2 * t);
      screw.rotation.y = -TAU * progress;
      screw.position.y = -opt.pitch * progress;
      if (ghost) ghost.visible = progress > 0.03;
      if (t === 1) {
        spinStart = null;
        if (!lastCopy) {
          lastCopy = true;
          events.turned(opt.pitch);
        }
      }
    }
    pivot.rotation.order = "ZXY";
    pivot.rotation.set(rx, ry, rz, "ZXY");
    assembly.position.y = (length - f.headH) / 2 - focus;
    const total = f.frameLength,
      aspect = width / height;
    const extent = Math.max(total * 0.99, (total * 1.26) / aspect) / scale;
    camera.left = (-extent * aspect) / 2;
    camera.right = -camera.left;
    camera.top = extent / 2;
    camera.bottom = -camera.top;
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld();
    scene.updateMatrixWorld();
    renderer.render(scene, camera);
    highlight();
    events.zoom(zoom);
    if (
      spinStart !== null ||
      Math.abs(tx - rx) +
        Math.abs(ty - ry) +
        Math.abs(tz - rz) +
        Math.abs(zoom - scale) +
        Math.abs(focus - targetFocus) >
        0.002
    )
      wake();
  }
  const ro = new ResizeObserver(() => {
    const box = canvas.getBoundingClientRect();
    width = Math.max(1, box.width);
    height = Math.max(1, box.height);
    renderer.setSize(width, height, false);
    wake();
  });
  ro.observe(canvas);
  function changeZoom(n) {
    zoom = clamp(zoom * n, 0.72, 2.15);
    wake();
  }
  let startX,
    startY,
    moved = false,
    pinch = 0;
  const distance = () => {
    const [a, b] = [...pointers.values()];
    return Math.hypot(a.x - b.x, a.y - b.y);
  };
  canvas.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    canvas.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    startX = e.clientX;
    startY = e.clientY;
    moved = pointers.size > 1;
    if (pointers.size === 2) pinch = distance();
  });
  canvas.addEventListener("pointermove", (e) => {
    const old = pointers.get(e.pointerId);
    if (!old) return;
    const dx = e.clientX - old.x,
      dy = e.clientY - old.y;
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 2) {
      const d = distance();
      if (pinch > 0 && d > 0) changeZoom(d / pinch);
      pinch = d;
      moved = true;
      return;
    }
    if (Math.hypot(e.clientX - startX, e.clientY - startY) > 5) moved = true;
    if (moved) {
      ty += dx * 0.014;
      tx = clamp(tx + dy * 0.012, -1.4, 1.4);
      wake();
    }
  });
  canvas.addEventListener("pointerup", (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.delete(e.pointerId);
    if (moved || !screw) return;
    const box = canvas.getBoundingClientRect();
    cast.setFromCamera(
      new T.Vector2(
        ((e.clientX - box.left) / width) * 2 - 1,
        1 - ((e.clientY - box.top) / height) * 2,
      ),
      camera,
    );
    const hit = cast
      .intersectObjects(screw.children)
      .find((h) => h.object.userData.part);
    if (hit) {
      const y = screw.worldToLocal(hit.point.clone()).y;
      events.select(
        hit.object.userData.part === "head"
          ? 1
          : y < -length + f.point + 0.65 || y > -f.neck
            ? 2
            : 3,
      );
    }
  });
  canvas.addEventListener("pointercancel", (e) => {
    pointers.delete(e.pointerId);
    moved = true;
  });
  canvas.addEventListener(
    "wheel",
    (e) => {
      if (!e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      changeZoom(Math.exp(-e.deltaY * 0.008));
    },
    { passive: false },
  );
  canvas.addEventListener("keydown", (e) => {
    const action = {
      ArrowLeft: () => (ty -= 0.28),
      ArrowRight: () => (ty += 0.28),
      ArrowUp: () => (tx = clamp(tx + 0.2, -1.4, 1.4)),
      ArrowDown: () => (tx = clamp(tx - 0.2, -1.4, 1.4)),
      "+": () => changeZoom(1.18),
      "=": () => changeZoom(1.18),
      "-": () => changeZoom(1 / 1.18),
      Home: setView,
    }[e.key];
    if (action) {
      e.preventDefault();
      action();
      wake();
    }
  });
  canvas.addEventListener("webglcontextlost", (e) => {
    e.preventDefault();
    cancelAnimationFrame(frame);
    frame = 0;
    ro.disconnect();
    events.lost();
  });
  return {
    set,
    reset: setView,
    zoom: changeZoom,
    turn() {
      if (spinStart !== null) return;
      lastCopy = false;
      spinStart = performance.now();
      wake();
    },
  };
};
