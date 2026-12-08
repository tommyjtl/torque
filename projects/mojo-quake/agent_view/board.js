const el = id => document.getElementById(id);
let live, selected = null, frameKey = "", listKey = "", bestRtt = Infinity, clockOffset;
let atlas, mapKey = "";
const words = value => value ? value[0].toUpperCase() + value.slice(1).replaceAll("_", " ") : "Waiting";
let commandError = "", pending = false, lastFrameFailed = false;
const boardInput = el("board-address");
const boardMode = el("board-mode");
const boardHealth = el("board-health");
const settingsTrigger = el("settings-trigger");
const settingsCard = el("game-settings");
const settingsError = el("settings-error");
const sourcePreview = el("source");
const sourceThumbnail = new Image(152, 114);
sourceThumbnail.alt = "";
el("source-image").prepend(sourceThumbnail);
const sourceFallback = el("source-fallback");
const plannerSummary = document.querySelector('[popovertarget="planner-details"]');
let displayedBoard;
let setupDefault, boardWasConnected = false;
const rowNodes = new Map();
async function syncClock() {
  try {
    const start = performance.now();
    const server = await (await fetch("/api/clock")).json();
    const end = performance.now();
    if (end - start < bestRtt) {
      bestRtt = end - start;
      clockOffset = server - (start + end) / 2;
    }
  } catch {}
}
async function command(op, setup) {
  if (pending) return;
  pending = true;
  commandError = "";
  if (setup !== undefined) {
    settingsCard.hidePopover();
    settingsError.hidden = true;
    for (const field of [boardInput, boardMode, boardHealth]) field.removeAttribute("aria-invalid");
  }
  if (live) render();
  let invalidField;
  try {
    const options = {method: "POST"};
    if (setup !== undefined) {
      options.headers = {"Content-Type": "application/json"};
      options.body = JSON.stringify(setup);
    }
    const response = await fetch("/api/" + op, options);
    if (response.status === 400 && setup !== undefined) {
      const problem = await response.json();
      settingsError.textContent = problem.error;
      settingsError.hidden = false;
      invalidField = {decision_mode: boardMode, unlimited_health: boardHealth}[problem.field] || boardInput;
      invalidField.setAttribute("aria-invalid", "true");
      return;
    }
    if (!response.ok) throw Error(String(response.status));
  } catch {
    commandError = "The board did not accept the command. Check the connection and try again.";
  } finally {
    pending = false;
    if (live) render();
    if (invalidField && !invalidField.disabled) {
      settingsCard.showPopover({source: settingsTrigger});
      positionSettings();
      invalidField.focus();
    }
  }
}
el("play").onclick = () => command(live?.requested === "play" ? "pause" : "play");
el("step").onclick = () => command("step");
el("close").onclick = () => command("close");
el("board-controls").onsubmit = event => {
  event.preventDefault();
  const setup = live?.board_address ? {board: boardInput.value.trim()} : undefined;
  if (setup && live.default_decision_mode) setup.decision_mode = boardMode.value;
  if (setup && typeof live.unlimited_health === "boolean") setup.unlimited_health = boardHealth.checked;
  command(event.submitter?.value || "connect", setup);
};
for (const field of [boardInput, boardMode, boardHealth]) {
  field.oninput = () => {
    if (!field.hasAttribute("aria-invalid")) return;
    field.removeAttribute("aria-invalid");
    settingsError.hidden = true;
  };
}
el("follow").onclick = () => {
  selected = null; render();
  el("display-title").focus({preventScroll: true});
};
el("map-mode").onchange = () => renderMap(live);
sourceThumbnail.onerror = () => {
  if (!sourceThumbnail.hasAttribute("src")) return;
  sourcePreview.hidden = true;
  el("source-status").textContent = "Frame unavailable.";
  sourceFallback.hidden = false;
};

function anchorPopover(trigger, card, alignStart = false) {
  const position = () => {
    if (!card.matches(":popover-open")) return;
    const anchor = trigger.getBoundingClientRect();
    const {clientWidth: width, clientHeight: height} = document.documentElement;
    if (anchor.bottom <= 0 || anchor.top >= height || !trigger.getClientRects().length) {
      card.hidePopover();
      return;
    }
    const above = anchor.top - 18, below = height - anchor.bottom - 18;
    const openBelow = below >= card.scrollHeight + 2 || below >= above;
    card.style.maxHeight = Math.max(0, openBelow ? below : above) + "px";
    const desiredLeft = alignStart ? anchor.left : anchor.right - card.offsetWidth;
    card.style.left = Math.max(12, Math.min(desiredLeft, width - 12 - card.offsetWidth)) + "px";
    card.style.top = (openBelow ? anchor.bottom + 6 : anchor.top - 6 - card.offsetHeight) + "px";
    if (alignStart) card.dataset.positioned = "";
  };
  card.addEventListener("toggle", position);
  new ResizeObserver(position).observe(card, {box: "border-box"});
  window.addEventListener("resize", position);
  window.addEventListener("scroll", position, {passive: true});
  return position;
}

const positionSettings = anchorPopover(settingsTrigger, settingsCard, true);
settingsCard.addEventListener("beforetoggle", event => {
  if (event.newState === "open") delete settingsCard.dataset.positioned;
  settingsTrigger.setAttribute("aria-expanded", String(event.newState === "open"));
});

for (const trigger of document.querySelectorAll(".detail-trigger")) {
  const card = el(trigger.getAttribute("popovertarget"));
  const position = anchorPopover(trigger, card);
  let hoverOpen = false, closeTimer;
  const cancelClose = () => clearTimeout(closeTimer);
  const closeOnLeave = () => {
    cancelClose();
    if (!hoverOpen) return;
    closeTimer = setTimeout(() => {
      if (!trigger.matches(":hover") && !card.matches(":hover") && !card.contains(document.activeElement)) {
        card.hidePopover();
      }
    }, 180);
  };
  trigger.addEventListener("pointerenter", event => {
    if (event.pointerType !== "mouse") return;
    cancelClose();
    if (card.matches(":popover-open")) return;
    hoverOpen = true;
    card.showPopover({source: trigger});
    position();
  });
  trigger.addEventListener("click", event => {
    const open = card.matches(":popover-open");
    const fromKeyboard = event.detail === 0;
    if (open ? !hoverOpen : !fromKeyboard) return;
    event.preventDefault();
    hoverOpen = false;
    cancelClose();
    if (!open) {
      card.showPopover({source: trigger});
      position();
    }
    if (fromKeyboard) card.focus({preventScroll: true});
  });
  trigger.addEventListener("pointerleave", closeOnLeave);
  card.addEventListener("pointerenter", cancelClose);
  card.addEventListener("pointerleave", closeOnLeave);
  card.addEventListener("focusout", closeOnLeave);
  card.addEventListener("beforetoggle", event => {
    const open = event.newState === "open";
    trigger.setAttribute("aria-expanded", String(open));
    if (!open) {
      hoverOpen = false;
      cancelClose();
    }
  });
}

function svgNode(tag, attrs, label) {
  const n = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k,v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (label) {
    const title = document.createElementNS(n.namespaceURI,"title");
    title.textContent = label; n.append(title);
  }
  return n;
}
function renderMap(s) {
  if (!s || !atlas) return;
  const routeMode = el("map-mode").value === "route";
  const hint = s.route, map = s.exploration || {}, nav = map.guidance || {};
  const heading = routeMode ? s.yaw : map.heading;
  const svg = el("map");
  const width = Math.max(180, svg.clientWidth), height = Math.max(120,svg.clientHeight);
  const key = JSON.stringify([width,height,s.generation, routeMode, hint?.source_tick, hint?.reference_tick, hint?.matched, s.matched_trail, map.total, map.current, heading, map.failed_sectors, nav.last_outcome, nav.unsuccessful]);
  if (key === mapKey) return;
  mapKey = key;
  svg.replaceChildren(); svg.setAttribute("viewBox", "0 0 "+width+" "+height);
  el("facing-legend").hidden = true;
  svg.setAttribute("aria-label",routeMode ? "Demonstrated E1M1 path and visually matched route samples" : "Estimated connections between visited camera views");
  const points = routeMode ? atlas.points.map(([x,y,tick])=>[tick,y,-x]) :
    (map.places || []).map(([id,x,y])=>[id,-y,x]);
  el("map-legend").hidden = !points.length;
  if (!points.length) {
    el("landmark").textContent = routeMode ? "Route unavailable" : "No visited places yet";
    el("map-status").textContent = el("direction").textContent = el("movement").textContent = "";
    return;
  }
  const xs = points.map(p=>p[1]), ys = points.map(p=>p[2]);
  const xmin=Math.min(...xs), xmax=Math.max(...xs), ymin=Math.min(...ys), ymax=Math.max(...ys);
  const scale = Math.min((width-62)/Math.max(2,xmax-xmin),(height-32)/Math.max(2,ymax-ymin));
  const coords = new Map(points.map(([id,x,y])=>[id,[width/2+(x-(xmin+xmax)/2)*scale,height/2+(y-(ymin+ymax)/2)*scale]]));
  const line = (a,b) => svg.append(svgNode("line",{x1:a[0],y1:a[1],x2:b[0],y2:b[1],class:"visited-line","stroke-width":1.5}));
  const dot = (p,r,cls,label) => svg.append(svgNode("circle",{cx:p[0],cy:p[1],r,class:cls},label));
  if (routeMode) {
    svg.append(svgNode("polyline",{points:[...coords.values()].map(p=>p.join(",")).join(" "),fill:"none",class:"route-line","stroke-width":1.5}));
    for (const [end,name] of atlas.stages) {
      const anchor = atlas.points.find(p=>p[2]>=end) || atlas.points.at(-1);
      dot(coords.get(anchor[2]),2.6,"waypoint",name);
    }
    for (const id of new Set(s.matched_trail || [])) if (coords.has(id)) dot(coords.get(id),2.7,"visited-point","Camera matched this part of the route");
    for (const [sample, name] of [[atlas.points[0],"Entrance"], [atlas.points.at(-1),"Exit"]]) {
      const [x,y] = coords.get(sample[2]);
      const leftLabel = name === "Entrance" && x >= 64;
      const label = svgNode("text",{
        x:leftLabel ? x-8 : Math.min(width-52,x+8),y:leftLabel ? y+4 : Math.max(13,y-8),
        "text-anchor":leftLabel ? "end" : "start",class:"map-end",
      });
      label.textContent = name; svg.append(label);
    }
  } else {
    for (const [a,b] of map.links || []) if(coords.has(a)&&coords.has(b))line(coords.get(a),coords.get(b));
    for (const [id,p] of coords) dot(p,3,"visited-point","Place P"+id);
  }
  const here = routeMode ? (s.matched_trail?.length ? coords.get(hint?.reference_tick) : null) : coords.get(map.current);
  if (here) {
    const matched = !routeMode || hint?.matched;
    svg.append(svgNode("circle",{cx:here[0],cy:here[1],r:5.5,class:matched?"map-marker":"map-marker lost","stroke-width":2},matched?"Current estimate":"Last confirmed match"));
    if (Number.isFinite(heading)) {
      const a = heading * Math.PI / 180;
      // Match the coordinate projection used by each map above.
      const dx = routeMode ? Math.sin(a) : Math.cos(a);
      const dy = routeMode ? Math.cos(a) : Math.sin(a);
      const [x, y] = here;
      const tipX = x + 22 * dx, tipY = y + 22 * dy;
      const left = [tipX - 7 * dx - 4 * dy, tipY - 7 * dy + 4 * dx];
      const right = [tipX - 7 * dx + 4 * dy, tipY - 7 * dy - 4 * dx];
      const arrow = svgNode("g", {class: matched ? "map-heading" : "map-heading last-match"},
        "Facing " + Math.round(heading) + "°" + (matched ? "" : " from last matched view"));
      arrow.append(svgNode("line", {x1:x+6*dx, y1:y+6*dy, x2:tipX, y2:tipY}));
      arrow.append(svgNode("polyline", {points:[left,[tipX,tipY],right].map(p=>p.join(",")).join(" ")}));
      svg.append(arrow);
      el("facing-legend").hidden = false;
    }
  }
  el("landmark").textContent = routeMode ? (hint ? hint.stage+" / "+hint.total+" · "+hint.name : "Finding the entrance") : "Place P"+map.current+" · "+map.total+" estimated places";
  el("map-status").textContent = routeMode ? (hint?.matched?"Camera matched":"Searching for a match")+(hint ? " at tick "+hint.source_tick : "") : "Camera-based estimate · spacing is approximate";
  el("trail-label").textContent = routeMode ? "Confirmed views" : "Visited places";
  el("position-label").textContent = routeMode && !hint?.matched ? "Last matched view" : "Estimated position";
  el("direction").textContent = routeMode ? ((hint?.objective || "") + (hint?.search_turn ? " Looking " + (hint.search_turn === "turn_left" ? "left" : "right") + " for the next landmark." : "")) : nav.last_outcome || "";
  el("movement").textContent = nav.unsuccessful?.length ? "Failed here · "+nav.unsuccessful.join(" · ") :
    routeMode ? nav.last_outcome || "" : nav.untried?.length ? "Untried · "+nav.untried.join(", ") : "";
}
function displayFrame(s, ready, running) {
  const step = selected;
  const historical = Boolean(step);
  const src = historical ? "/api/frame/" + s.generation + "/" + step.id :
    s.picture ? "data:image/jpeg;base64," + s.picture : "";
  const key = [s.generation, historical ? "step" : "board", historical ? step.id : s.tick].join("/");
  el("display-title").textContent = historical ? "Source frame" : "Board display";
  el("display-state").textContent = historical ? "Step " + step.id :
    !s.connected && s.picture ? "Last frame" : s.terminal || (running ? "Live" : ready ? "Paused" : "Offline");
  el("display-state").dataset.state = !historical && running ? "live" : "";
  const tick = historical ? step.source_tick : s.tick;
  el("tick").textContent = tick == null ? "" : "Tick " + tick;
  el("follow").hidden = !historical;
  if (key !== frameKey) {
    frameKey = key;
    lastFrameFailed = false;
    const view = el("view");
    el("age").textContent = "";
    view.onload = () => requestAnimationFrame(() => {
      if (frameKey !== key || historical || !running || !live.connected || live.mode === "paused") return;
      const age = performance.now() + clockOffset - s.capture_mac_ms;
      if (s.capture_mac_ms != null && Number.isFinite(age))
        el("age").textContent = "Preview ≈ " + Math.max(0, Math.round(age)) + " ms";
    });
    view.onerror = () => {
      if (frameKey !== key) return;
      lastFrameFailed = true; view.hidden = true;
      el("empty").hidden = false;
      el("empty").textContent = historical ? "Source frame unavailable." : "Waiting for a new board frame.";
    };
    if (src) view.src = src;
    else view.removeAttribute("src");
  }
  el("view").alt = historical ? "Quake image observed for decision " + step.id : "Rendered Quake frame from the UNO Q";
  el("view").hidden = !src || lastFrameFailed;
  el("empty").hidden = Boolean(src) && !lastFrameFailed;
  if (!src) el("empty").textContent = s.connected ? "Waiting for the first board frame." : "Open the board game to see its display.";
  if (!running || historical) el("age").textContent = "";
  el("board-stats").hidden = historical || !s.picture;
  const stats = s.stats || {};
  el("health").textContent = stats.hp == null ? "—" : Math.max(0,Number(stats.hp));
  el("kills").textContent = stats.kills ?? "—";
  el("shells").textContent = stats.ammo ? stats.ammo.split(",")[0] : "—";
  el("performance").hidden = historical || !ready || s.hz == null;
  if (!el("performance").hidden) el("timing").textContent =
    s.hz.toFixed(1) + " ticks/s · " + s.display_fps.toFixed(0) + " board FPS · " + (s.preview_fps ?? 0).toFixed(0) + " preview FPS";
}

function renderHistory(s) {
  const items = s.history;
  const key = [s.generation,items[0]?.id ?? 0,items.length,selected?.id ?? 0].join(":");
  if (key === listKey) return;
  listKey = key;
  const ids = new Set(items.map(row=>row.id));
  for (const [id,button] of rowNodes) {
    if (!ids.has(id)) { button.remove(); rowNodes.delete(id); }
  }
  const list = el("rows");
  // Insert new receipts at the top without replacing a row the operator is reading.
  let next = list.firstChild;
  for (const row of items) {
    let button = rowNodes.get(row.id);
    if (!button) {
      button = document.createElement("button");
      button.className = "row";
      for (const [cls,value] of [["num","#"+row.id],["scene",row.scene || row.status],
           ["action",words(row.action)],["lat",row.status === "applied" ? row.age_ms+" ms" : words(row.status)]]) {
        const part = document.createElement("span");
        part.className = "row-"+cls; part.textContent = value; button.append(part);
      }
      const result = row.status === "applied" ? "Applied in " + row.age_ms + " milliseconds." : words(row.status) + ".";
      button.setAttribute("aria-label", "Inspect board decision " + row.id + ", " + words(row.action) + ". " + result + " " + (row.scene || ""));
      button.onclick = () => {
        selected = row; render();
        el("follow").focus({preventScroll:true});
        el("display-title").scrollIntoView({block:"start"});
      };
      rowNodes.set(row.id,button);
    }
    button.setAttribute("aria-pressed",String(selected?.id === row.id));
    if (button !== next) list.insertBefore(button,next);
    next = button.nextSibling;
  }
  el("no-history").hidden = !!items.length;
}

function setActivityText(id, value) {
  const field = el(id);
  if (field.textContent !== value) field.textContent = value;
}

function renderSourcePreview(generation, step) {
  const url = step ? "/api/frame/" + generation + "/" + step.id : "";
  if (url === (sourceThumbnail.getAttribute("src") || "")) return;
  sourceFallback.hidden = !!step;
  sourcePreview.hidden = !step;
  if (!step) {
    sourcePreview.removeAttribute("href");
    sourceThumbnail.removeAttribute("src");
    el("source-status").textContent = "Waiting for a decision.";
    return;
  }
  sourcePreview.href = url;
  sourceThumbnail.src = url;
  el("source-tick").textContent = step.source_tick == null ? "Decision #" + step.id : "Tick " + step.source_tick;
}

function renderActivity(s, ready) {
  const step = selected || s.current || s.last;
  const model = s.decision_models?.[step?.decision_model || s.decision_model];
  setActivityText("decision-model", model?.name || "Gemma 4 31B");
  setActivityText("decision-location", model?.location || "Modular Cloud");
  const stats = s.decision_stats;
  el("run-summary").hidden = !stats && !step;
  setActivityText("decision-p50", stats?.p50_ms == null ? "—" : stats.p50_ms + " ms");
  setActivityText("decision-applied", stats ? stats.applied + " / " + stats.count : "—");
  setActivityText("decision-title", selected ? "Decision #" + selected.id : step && !s.current ? "Last decision" : "Decision");
  const phase = selected ? "History" : s.terminal || (!s.connected && step ? words(step.status) : s.phase);
  if (el("phase").textContent !== phase) {
    el("phase").textContent = phase;
    el("phase").title = phase;
  }
  el("decision-summary").hidden = !step;
  el("decision-empty").hidden = !!step;
  renderSourcePreview(s.generation, step);
  if (step) {
    const reason = step.camera_reason || step.encounter_reason || step.scene || step.objective || words(step.status);
    const pastWithoutInput = (selected || !s.current) && !step.action;
    setActivityText("action", pastWithoutInput ? "No input applied" : words(step.action));
    el("action").dataset.applied = String(step.applied_tick != null);
    setActivityText("reason", reason);
    setActivityText("full-reason", reason);
    setActivityText("observed", String(step.source_tick ?? "—"));
    setActivityText("applied", String(step.applied_tick ?? "—"));
    setActivityText("api", step.api_ms != null ? step.api_ms + " ms" : "—");
    setActivityText("input-age", step.age_ms != null ? step.age_ms + " ms" : "—");
    const context = [step.scene, step.navigation?.prepared_route?.name, step.opponent ? "Opponent · "+words(step.opponent) : "",
      step.encounter_reason, step.camera_reason, step.shot_outcome,
      step.turn_degrees ? "Camera turn · " + Math.abs(step.turn_degrees).toFixed(1) + "° " + (step.turn_degrees > 0 ? "left" : "right") : "",
      step.pitch_degrees ? "Camera pitch · " + Math.abs(step.pitch_degrees).toFixed(1) + "° " + (step.pitch_degrees > 0 ? "down" : "up") : "",
      step.tracked_guard ? "Mac tracking · tick " + step.tracked_guard.tick : "",
      step.end_state ? "Final yaw "+parseFloat(step.end_state.yaw).toFixed(1)+"°" : "", step.status !== "applied" ? words(step.status) : ""]
      .filter(item => item && item !== reason).join("  ·  ");
    setActivityText("step-context", context);
    el("step-context").hidden = !context;
  } else {
    el("decision-details").hidePopover();
    setActivityText("decision-empty", ready ? "Single step asks the decision model for one move." : "Decisions appear when the game runs.");
  }
  plannerSummary.hidden = !s.plan;
  el("planner-empty").hidden = !!s.plan;
  if (s.plan) {
    const objective = s.plan.objective || "Waiting for play.";
    setActivityText("objective", objective);
    setActivityText("full-objective", objective);
    setActivityText("evidence", s.plan.evidence || "");
    el("evidence").hidden = !s.plan.evidence;
    setActivityText("plan-tick", s.plan.source_tick == null ? "Modular Cloud" : "Modular Cloud · Tick " + s.plan.source_tick);
  } else {
    el("planner-details").hidePopover();
  }
}

function render() {
  const s = live;
  const ready = Boolean(s.connected && s.board && s.picture);
  const running = ready && (s.mode === "play" || s.mode === "step");
  const closing = s.requested === "closed";
  el("light").dataset.state = ready ? "connected" : "";
  el("connection").textContent = ready ? s.board.board + " · DSI" : "UNO Q · " + (s.phase || "Offline");
  el("play").hidden = el("step").hidden = el("close").hidden = !s.connected;
  el("board-controls").hidden = s.connected;
  if (s.connected) settingsCard.hidePopover();
  settingsTrigger.hidden = !(s.board_address || s.default_decision_mode || typeof s.unlimited_health === "boolean");
  el("board-target").hidden = !s.board_address;
  el("board-mode-field").hidden = !s.default_decision_mode;
  el("board-health-field").hidden = typeof s.unlimited_health !== "boolean";
  el("practice-badge").hidden = !s.board?.unlimited_health;
  if (s.default_decision_mode && (setupDefault !== s.default_decision_mode || (boardWasConnected && !s.connected))) {
    setupDefault = s.default_decision_mode;
    boardMode.value = setupDefault;
  }
  if (boardWasConnected && !s.connected) boardHealth.checked = false;
  boardWasConnected = s.connected;
  if (s.board_address !== displayedBoard) {
    if (s.board_address && (displayedBoard === undefined || boardInput.value === displayedBoard)) {
      boardInput.value = s.board_address;
    }
    displayedBoard = s.board_address;
  }
  el("play-label").textContent = s.requested === "play" ? "Pause" : "Play";
  el("play-icon").setAttribute("href",s.requested === "play" ? "#i-pause" : "#i-play");
  el("play").disabled = pending || !ready || closing || !!s.terminal || s.requested === "step";
  el("step").disabled = pending || !ready || closing || !!s.terminal || s.requested !== "paused" || s.mode !== "paused";
  el("close").disabled = pending || !s.connected || closing;
  boardInput.disabled = boardMode.disabled = boardHealth.disabled = el("connect").disabled = el("encounter").disabled = pending || !!s.connecting;
  const error = commandError || s.error;
  el("error").hidden = !error;
  if (el("error").textContent !== (error || "")) el("error").textContent = error || "";
  displayFrame(s,ready,running);
  renderActivity(s,ready);
  renderMap(s); renderHistory(s);
}
async function poll() {
  for (;;) {
    try {
      const r = await fetch("/api/live?after="+(live?.revision ?? -1));
      if (!r.ok) throw Error("status");
      const s=await r.json();
      if (!atlas) {
        const mapResponse = await fetch("/api/route");
        if (mapResponse.ok) atlas = await mapResponse.json();
      }
      if (s.generation !== live?.generation) {
        selected = null; listKey = ""; mapKey = ""; frameKey = ""; rowNodes.clear(); el("rows").replaceChildren();
      }
      live=s;render();
    } catch {
      el("connection").textContent="Reconnecting to the Mac"; el("light").dataset.state="";
      for (const id of ["play","step","close","board-address","board-mode","board-health","connect","encounter"]) el(id).disabled=true;
      await new Promise(resolve=>setTimeout(resolve,800));
    }
  }
}
new ResizeObserver(() => renderMap(live)).observe(el("map"));
syncClock(); setInterval(syncClock,2000); poll();
