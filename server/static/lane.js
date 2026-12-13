// Lane page: new card, series done, set card corners.
(() => {
  const laneId = document.querySelector("main").dataset.lane;
  const $ = (id) => document.getElementById(id);
  const api = (path, opts = {}) =>
    fetch(`/api/lanes/${laneId}${path}`, {
      headers: { "Content-Type": "application/json" },
      ...opts,
    }).then(async (r) => {
      const body = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(body.error || T("Error {code}", { code: r.status }));
      return body;
    });

  let match = null;           // this lane is in a running match: the range officer takes the photos
  let admin = false;          // logged in with the PIN (the range officer)
  function showMatch() {
    $("match-banner").hidden = !match;
    $("match-banner").textContent = DVS.matchText(match) + (match ? "\n" + T("The range officer takes the photos.") : "");
    $("match-banner").classList.toggle("shooting", !!match && match.state === "shooting");
    for (const id of ["btn-series", "btn-card", "btn-setup"]) $(id).disabled = !!match;
    // the position is agreed before a match: no buttons for it on a match lane
    document.querySelector("fieldset.positions").hidden = !!match;
    $("position-msg").hidden = !!match;
  }
  const busy = (on, text) => {
    document.querySelectorAll("#view button").forEach((b) => (b.disabled = on));
    if (text !== undefined) $("result").textContent = text;
    if (!on) showMatch();
  };

  let hideMarks = false;      // show the photo without the rings: to look at the holes themselves
  function showSeries(s) {
    const img = s.annotated || s.raw;
    if (!img) return;
    const canHide = s.number > 0 && s.id && s.rect_path;
    $("photo").src = hideMarks && canHide
      ? `/api/lanes/${laneId}/series/${s.id}/clean.jpg?old=0&t=${Date.now()}`
      : `/files/${img}?t=${Date.now()}`;
    $("btn-marks").hidden = !canHide;
    $("btn-marks").textContent = hideMarks ? T("Show marks") : T("Hide marks");
    $("photo").hidden = false;
    $("caption").textContent = s.number === 0 ? T("Clean card (reference)") : DVS.captionText(s, seriesList);
    const shotAt = s.number === 0 && seriesList.length > 1 && seriesList.some((x) => x.id === s.id);
    if (shotAt) $("result").textContent = "";          // leafed back to the clean card
    else if (s.number === 0) $("result").textContent = recognisedText(s.meta) + cardCheckText(s.meta) +
      (s.meta && s.meta.wrong_card ? "" : bullCheckText(s.meta)) +
      T("New card ready. Good luck!");
    else $("result").textContent = DVS.seriesText(s, seriesList);
    shown = s;
    showCorrection();
    updateLeafing();
    // during a match only the range officer edits the holes
    $("btn-edit").hidden = !(s.number > 0 && s.id && s.rect_path) || (!!match && !admin);
    showRemark(s);
    showReview(s);
  }

  $("btn-marks").addEventListener("click", () => {
    hideMarks = !hideMarks;
    if (shown) showSeries(shown);
  });

  // ---- scope clicks: move the centre of the group onto the bull -----------------------
  // The click size belongs to the shooter's scope, so it is remembered on this phone.
  let shown = null;
  const CLICK_KEY = "dvscam-clicks";
  if (localStorage.getItem(CLICK_KEY)) $("clicks").value = localStorage.getItem(CLICK_KEY);
  $("clicks").addEventListener("change", () => {
    localStorage.setItem(CLICK_KEY, $("clicks").value);
    showCorrection();
  });
  function showCorrection() {
    const m = shown && shown.number > 0 ? shown.meta : null;
    const out = $("correction");
    if (!m || !m.offset_mm) { out.textContent = ""; return; }
    if (!m.distance_m) { out.textContent = T("Scope clicks: the range officer has not set this lane's distance yet."); return; }
    const mrad = $("clicks").value === "0.1mrad";
    const perClick = mrad ? 0.1 : Number($("clicks").value);                 // mrad or MOA per click
    const unitMm = mrad ? m.distance_m                                       // 1 mrad = 1 mm per metre
                        : m.distance_m * 1000 * Math.tan(Math.PI / 180 / 60); // 1 MOA in mm at this distance
    const clicks = (mm) => Math.round(-mm / (unitMm * perClick));          // dial against the error
    const [right, up] = m.offset_mm;
    const elev = clicks(up), wind = clicks(right);
    // one text per direction and number, so every language can word it its own way
    const CLICKS = {
      up: [T("1 click up"), T("{n} clicks up")], down: [T("1 click down"), T("{n} clicks down")],
      right: [T("1 click right"), T("{n} clicks right")], left: [T("1 click left"), T("{n} clicks left")],
    };
    const part = (n, dir) => n === 0 ? null : (Math.abs(n) === 1 ? CLICKS[dir][0] : CLICKS[dir][1].split("{n}").join(Math.abs(n)));
    const parts = [part(elev, elev > 0 ? "up" : "down"), part(wind, wind > 0 ? "right" : "left")].filter(Boolean);
    const where = (up >= 0 ? T("Group centre {up} mm high", { up: Math.abs(up).toFixed(0) })
                         : T("Group centre {up} mm low", { up: Math.abs(up).toFixed(0) })) + ", " +
                  (right >= 0 ? T("{right} mm right", { right: Math.abs(right).toFixed(0) })
                            : T("{right} mm left", { right: Math.abs(right).toFixed(0) }));
    out.textContent = parts.length ? T("{where}. Scope: {clicks}.", { where, clicks: parts.join(", ") })
                                   : T("{where}. On the bull: no clicks needed.", { where });
  }

  let seriesList = [];
  function bullCheckText(meta) {
    const b = meta && meta.bull_check;
    if (!b) return "";
    return (b.expected === 1 ? T("Found {found} of the 1 bull of this card type:", { found: b.found })
                             : T("Found {found} of the {expected} bulls of this card type:", { found: b.found, expected: b.expected })) + " " +
      T("is the right card chosen, and the card set up? Without the bull there is no score.") + " ";
  }

  // another card hangs there than the one set on the lane: say so with every series of that card
  let wrongCard = null;       // {chosen: {id, name}, better: [{id, name}, ...]}
  let laneTarget = null;
  function showWrongCard() {
    $("wrong-card").hidden = !wrongCard;
    $("wrong-card-buttons").replaceChildren();
    if (!wrongCard) return;
    const now = wrongCard.better.find((t) => t.id === laneTarget);
    if (now) {
      $("wrong-card-text").textContent = T("Card: {name}.", { name: T(now.name) }) + " " + T("Now tap New card.");
      return;
    }
    $("wrong-card-text").textContent = T("Wrong card chosen? This looks like {name}, but {chosen} is set. The score and the group size will then be wrong.",
      { name: wrongCard.better.map((t) => T(t.name)).join(" / "), chosen: T(wrongCard.chosen.name) });
    for (const t of wrongCard.better) {
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = T("Use {name}", { name: T(t.name) });
      b.addEventListener("click", () => saveTarget({ target: t.id, framed: true }));
      $("wrong-card-buttons").append(b);
    }
  }

  let laneCard = null, lastSeen = "";
  async function refresh() {
    const lane = await api("");
    lastSeen = JSON.stringify([lane.match, lane.series.map((s) => [s.id, s.annotated_path, s.meta.review && s.meta.review.state])]);
    match = lane.match;
    admin = lane.admin;
    showMatch();
    laneCard = lane.card;
    seriesList = lane.series;
    const clean = lane.series.find((s) => s.number === 0);
    wrongCard = (clean && clean.meta && clean.meta.wrong_card) || null;
    showTarget(lane.target, lane.card, lane.target_auto);
    showCalibre(lane.hole_mm, lane.calibre);
    showShooter(lane.shooter);
    showPosition(lane.position, lane.supported);
    const last = lane.series[lane.series.length - 1];
    if (last) showSeries({ ...last, annotated: last.annotated_path, raw: last.raw_path });
    if (!lane.corners) $("caption").textContent = T("Card not set up yet: tap Set up card.");
  }

  async function cameraStatus() {
    const pill = $("cam-status");
    try {
      const s = await api("/camera");
      pill.className = "pill " + (s.online ? "ok" : "bad");
      pill.textContent = s.online ? (s.rssi !== undefined ? T("camera {rssi} dBm", { rssi: s.rssi }) : T("camera ok")) : T("camera offline");
    } catch {
      pill.className = "pill bad";
      pill.textContent = T("camera offline");
    }
  }

  $("btn-series").addEventListener("click", async () => {
    busy(true, T("Taking photo…"));
    try { showSeries(await api("/series", { method: "POST" })); await refresh(); }
    catch (e) { $("result").textContent = e.message; }
    finally { busy(false); }
  });

  // New card checks where the card hangs: a small shift is followed, a big one needs 'Set up card'
  function recognisedText(meta) {
    const r = meta && meta.recognised;
    if (!r) return "";
    if (r.switched) return T("Card recognised: {name}.", { name: T(r.name) }) + " ";
    if (r.need_setup) return T("This looks like {name}, but the card itself was not found: tap Set up card, then New card.", { name: T(r.name) }) + " ";
    if (r.sure === false && !meta.target) return T("Card type not recognised: choose it under Card for a score.") + " ";
    return "";
  }
  function cardCheckText(meta) {
    const c = meta && meta.card_check;
    if (c === "followed") return T("The card had moved a little: followed automatically.") + " ";
    if (c === "moved") return T("The card seems to have moved, or it is another size: tap Set up card, then New card.") + " ";
    return "";
  }

  $("btn-card").addEventListener("click", async () => {
    if (!confirm(T("Start a new card? Hang the clean card first."))) return;
    busy(true, T("Taking reference photo…"));
    try { showSeries(await api("/card", { method: "POST", body: "{}" })); await refresh(); }
    catch (e) { $("result").textContent = e.message; }
    finally { busy(false); }
  });

  const updateLeafing = DVS.setupLeafing({          // before setupZoom: a swipe must not enlarge the photo
    list: () => seriesList, shown: () => shown, ready: () => !$("btn-series").disabled,
    pick: (s) => showSeries({ ...s, annotated: s.annotated_path, raw: s.raw_path }),
  });
  DVS.setupZoom();
  DVS.setupQr();
  DVS.keepScreenOn();

  // ---- edit the holes of a series: remove false ones, add missed ones ----------------
  let editing = null;     // { series, holes: [...], undo: [[...], ...] }
  function drawHoles() {
    const svg = $("edit-dots");
    const w = laneCard.width_mm, h = laneCard.height_mm;
    svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
    const line = w / 250;
    svg.innerHTML = editing.holes.map((p) => {
      const r = Math.max(p.r_mm + 3, 4);
      return `<circle cx="${p.x_mm}" cy="${p.y_mm}" r="${r}" fill="none" stroke="#1f2937" stroke-width="${line * 2.2}"/>` +
             `<circle cx="${p.x_mm}" cy="${p.y_mm}" r="${r}" fill="${p.manual ? "rgba(240,138,60,0.25)" : "none"}" ` +
             `stroke="#f08a3c" stroke-width="${line}"/>`;
    }).join("") + editing.marks.map((p) => {          // where the shooter says it is wrong (review)
      const r = Math.max(w / 45, 6);
      return `<circle cx="${p.x_mm}" cy="${p.y_mm}" r="${r}" fill="rgba(220,38,38,0.15)" stroke="#dc2626" ` +
             `stroke-width="${line * 1.6}" stroke-dasharray="${line * 3} ${line * 2}"/>` +
             `<text x="${p.x_mm}" y="${p.y_mm - r - line * 2}" font-size="${r * 1.2}" fill="#dc2626" ` +
             `text-anchor="middle" font-weight="700">?</text>`;
    }).join("");
    if (editing.review) {
      const n = editing.marks.length;
      $("edit-msg").textContent = n === 1 ? T("1 mark.") : T("{n} marks.", { n });
      $("btn-edit-undo").disabled = editing.undo.length === 0;
      return;
    }
    const before = editing.series.holes.length, now = editing.holes.length;
    $("edit-msg").textContent = (now === 1 ? T("1 hole in this series") : T("{n} holes in this series", { n: now })) +
      (now !== before || editing.undo.length ? " " + T("(was {n})", { n: before }) : "") + ".";
    $("btn-edit-undo").disabled = editing.undo.length === 0;
  }
  // review: the same screen, but the taps place red marks for the range officer instead of holes
  function openEdit(review) {
    if (!shown || !shown.id || !laneCard) return;
    const asked = shown.meta && shown.meta.review;
    editing = { series: shown, holes: shown.holes.map((h) => ({ ...h })), undo: [], review,
                marks: (asked && asked.marks || []).map((p) => ({ ...p })) };
    $("edit-title").textContent = (review ? T("Ask for a review") : T("Edit holes")) + " · " + T("Series {n}", { n: shown.number });
    $("edit-intro").hidden = review;
    $("review-intro").hidden = !review;
    $("review-reason").hidden = !review;
    $("review-reason").value = review && asked ? asked.reason || "" : "";
    $("btn-edit-save").textContent = review ? T("Send to the range officer") : T("Save");
    // the range officer sees what the shooter asked
    $("review-asked").hidden = review || !asked;
    $("review-asked").textContent = asked ? T("Review asked: {reason}", { reason: asked.reason || "–" }) : "";
    $("edit-img").src = `/api/lanes/${laneId}/series/${shown.id}/clean.jpg?t=${Date.now()}`;
    $("edit-box").classList.remove("in");
    drawHoles();
    $("view").hidden = true;
    $("edit").hidden = false;
    window.scrollTo(0, 0);
  }
  $("btn-edit").addEventListener("click", () => openEdit(false));
  $("edit-img").addEventListener("click", (ev) => {
    const rect = ev.target.getBoundingClientRect();
    const mmPerPx = laneCard.width_mm / rect.width;
    const x = (ev.clientX - rect.left) * mmPerPx;
    const y = (ev.clientY - rect.top) * mmPerPx;
    if (editing.review) {                // a mark: tap it again to remove it
      editing.undo.push(editing.marks.map((p) => ({ ...p })));
      const reach = Math.max(22 * mmPerPx, laneCard.width_mm / 45);
      const near = editing.marks.findIndex((p) => Math.hypot(p.x_mm - x, p.y_mm - y) <= reach);
      if (near >= 0) editing.marks.splice(near, 1);
      else if (editing.marks.length < 20) editing.marks.push({ x_mm: Math.round(x * 10) / 10, y_mm: Math.round(y * 10) / 10 });
      drawHoles();
      return;
    }
    editing.undo.push(editing.holes.map((h) => ({ ...h })));
    // a tap on (or close to) a ring removes it; anywhere else adds a hole
    const reach = Math.max(22 * mmPerPx, 4);
    let near = -1, best = Infinity;
    editing.holes.forEach((h, i) => {
      const d = Math.hypot(h.x_mm - x, h.y_mm - y);
      if (d < best) { best = d; near = i; }
    });
    if (near >= 0 && best <= Math.max(reach, editing.holes[near].r_mm + 3)) editing.holes.splice(near, 1);
    else editing.holes.push({ x_mm: Math.round(x * 10) / 10, y_mm: Math.round(y * 10) / 10, manual: true });
    editing.holes.forEach((h) => { if (h.r_mm === undefined) h.r_mm = (editing.series.meta.hole_mm || 4.5) / 2; });
    drawHoles();
  });
  $("btn-edit-undo").addEventListener("click", () => {
    if (editing.undo.length) {
      if (editing.review) editing.marks = editing.undo.pop();
      else editing.holes = editing.undo.pop();
    }
    drawHoles();
  });
  $("btn-edit-zoom").addEventListener("click", () => {
    const box = $("edit-box");
    const fx = (box.scrollLeft + box.clientWidth / 2) / box.scrollWidth;
    const fy = (box.scrollTop + box.clientHeight / 2) / box.scrollHeight;
    box.classList.toggle("in");
    box.scrollLeft = fx * box.scrollWidth - box.clientWidth / 2;    // keep the middle in view
    box.scrollTop = fy * box.scrollHeight - box.clientHeight / 2;
    $("btn-edit-zoom").textContent = box.classList.contains("in") ? T("Zoom out") : T("Zoom");
  });
  const closeEdit = () => { editing = null; $("edit").hidden = true; $("view").hidden = false; };
  $("btn-edit-cancel").addEventListener("click", closeEdit);
  $("btn-edit-save").addEventListener("click", async () => {
    $("btn-edit-save").disabled = true;
    try {
      const id = editing.series.id;
      if (editing.review) {
        const r = await api(`/series/${id}/review`, { method: "POST",
          body: JSON.stringify({ reason: $("review-reason").value, marks: editing.marks }) });
        closeEdit();
        const s = seriesList.find((x) => x.id === id);
        if (s) s.meta = r.meta;
        if (shown && shown.id === id) { shown.meta = r.meta; showReview(shown); }
        return;
      }
      await api(`/series/${id}/holes`, { method: "POST", body: JSON.stringify({ holes: editing.holes }) });
      closeEdit();
      await refresh();
      const lane = await api("");
      const s = lane.series.find((x) => x.id === id);
      if (s) showSeries({ ...s, annotated: s.annotated_path, raw: s.raw_path });
    } catch (e) { $("edit-msg").textContent = e.message; }
    finally { $("btn-edit-save").disabled = false; }
  });

  // ---- corner picking ----------------------------------------------------
  let points = [];
  let natural = { w: 1, h: 1 };
  let scale = 1;              // preview is every 2nd pixel: corners x2 for the full frame
  const labels = [T("TL"), T("TR"), T("BR"), T("BL")];   // top left, top right, bottom right, bottom left

  function drawDots() {
    const svg = $("setup-dots");
    svg.setAttribute("viewBox", `0 0 ${natural.w} ${natural.h}`);
    const r = natural.w / 120;
    svg.innerHTML = points.map((p, i) =>
      `<circle cx="${p[0]}" cy="${p[1]}" r="${r}" fill="#f08a3c" stroke="#fff" stroke-width="${r / 3}"/>` +
      `<text x="${p[0] + r * 1.5}" y="${p[1] - r * 1.5}" font-size="${r * 3}" fill="#f08a3c" font-weight="700">${labels[i]}</text>`
    ).join("") + (points.length === 4
      ? `<polygon points="${points.map((p) => p.join(",")).join(" ")}" fill="none" stroke="#f08a3c" stroke-width="${r / 2}"/>`
      : "");
    $("setup-msg").textContent = T("{n} of 4 corners", { n: points.length });
    $("btn-setup-save").disabled = points.length !== 4;
  }

  async function openSetup() {
    busy(true, T("Taking photo for the setup…"));
    try {
      const p = await api("/preview", { method: "POST" });
      natural = { w: p.width, h: p.height };
      scale = p.scale || 1;
      $("setup-img").src = `/files/${p.image}?t=${Date.now()}`;
      points = p.auto ? p.auto.corners.map(([x, y]) => [Math.round(x), Math.round(y)]) : [];
      drawDots();
      $("setup-msg").textContent = p.auto
        ? T("Card found automatically (confidence {pct}%). Looks right? Save.", { pct: Math.round(p.auto.score * 100) }) + " " +
          T("If a corner is off, tap the right spot close to that corner.")
        : T("Card not found automatically. Tap the 4 corners.");
      $("view").hidden = true;
      $("setup").hidden = false;
      $("result").textContent = "";
    } catch (e) {
      $("result").textContent = e.message;
      if (!$("setup").hidden) $("setup-msg").textContent = e.message;
    }
    finally { busy(false); }
  }
  // 'Set up card' on this page, and from the camera page (…/lane/N#setup)
  $("btn-setup").addEventListener("click", openSetup);
  if (location.hash === "#setup") {
    history.replaceState(null, "", location.pathname);
    openSetup();
  }
  $("btn-setup-retake").addEventListener("click", openSetup);

  $("setup-img").addEventListener("click", (ev) => {
    const rect = ev.target.getBoundingClientRect();
    const x = ((ev.clientX - rect.left) / rect.width) * natural.w;
    const y = ((ev.clientY - rect.top) / rect.height) * natural.h;
    if (points.length >= 4) {
      // all four there: move the nearest corner to the tapped spot
      let near = 0;
      points.forEach((p, i) => {
        if (Math.hypot(p[0] - x, p[1] - y) < Math.hypot(points[near][0] - x, points[near][1] - y)) near = i;
      });
      points[near] = [Math.round(x), Math.round(y)];
    } else {
      points.push([Math.round(x), Math.round(y)]);
    }
    drawDots();
  });

  $("btn-setup-reset").addEventListener("click", () => { points = []; drawDots(); });
  $("btn-setup-cancel").addEventListener("click", () => { $("setup").hidden = true; $("view").hidden = false; });
  $("btn-setup-save").addEventListener("click", async () => {
    try {
      const full = points.map(([x, y]) => [x * scale, y * scale]);
      const r = await api("/corners", { method: "POST", body: JSON.stringify({ corners: full }) });
      $("setup").hidden = true;
      $("view").hidden = false;
      if (r.recognised) await refresh();      // the card type (and size) may have changed
      $("result").textContent = T("Card set up ({scale} px/mm).", { scale: fmt(r.px_per_mm) }) + " " +
        (r.recognised ? T("Recognised: {name}.", { name: r.recognised.name }) + " " : "") + bullText(r.bulls) + " " +
        T("Now start a new card.");
      wrongCard = r.wrong_card;
      showWrongCard();
    } catch (e) { $("setup-msg").textContent = e.message; }
  });

  // ---- calibre: the shooter can change it at any time, it applies from the next series ----
  const fmt = (v) => String(Number(v));
  function bullText(bulls) {
    if (!bulls || !bulls.length) return T("No black bull found: the whole card is compared with one exposure.");
    const d = Math.round(bulls[0][2] * 2);
    return bulls.length === 1
      ? T("Bull found: Ø {d} mm.", { d })
      : T("{n} bulls found, each Ø {d} mm.", { n: bulls.length, d });
  }
  function showCalibre(holeMm, name) {
    const hole = Number(holeMm ?? 4.5);
    const opts = [...$("calibre").options];
    // the chosen name; for older settings without a name: the first calibre of that size
    const known = (name && opts.find((o) => o.value === name && Number(o.dataset.mm) === hole)) ||
                  (!name && opts.find((o) => Number(o.dataset.mm) === hole));
    $("calibre").value = known ? known.value : "custom";
    $("calibre-mm").value = hole;
    $("calibre-mm").hidden = $("calibre").value !== "custom";
  }
  async function saveCalibre(hole, name) {
    if (!(hole >= 2 && hole <= 15)) { $("calibre-msg").textContent = T("Fill in a diameter between 2 and 15 mm."); return; }
    try {
      const r = await api("/calibre", { method: "POST", body: JSON.stringify({ hole_mm: hole, name }) });
      showCalibre(r.hole_mm, r.name);
      $("calibre-msg").textContent = T("Next series: {calibre}.", { calibre: `${r.name ? r.name + ", " : ""}${fmt(r.hole_mm)} mm` });
    } catch (e) { $("calibre-msg").textContent = e.message; }
  }
  $("calibre").addEventListener("change", () => {
    const opt = $("calibre").selectedOptions[0];
    const custom = opt.value === "custom";
    $("calibre-mm").hidden = !custom;
    if (custom) $("calibre-mm").focus();
    else saveCalibre(Number(opt.dataset.mm), opt.value);
  });
  $("calibre-mm").addEventListener("change", () => saveCalibre(Number($("calibre-mm").value), null));

  // ---- card type: chosen by the shooter; another size needs 'Set up card' and a new card ----
  const targetName = (id) => {
    const o = [...$("target").options].find((x) => x.value === id);
    return o ? o.text.split(" · ")[0] : null;
  };
  function showTarget(id, card, auto) {
    const c = card || {};
    laneTarget = id;
    showWrongCard();
    $("target").value = auto ? "auto" : (id || "");
    if (auto)
      $("target-msg").textContent = id ? T("Recognised at New card. Now: {name}.", { name: targetName(id) }) : T("The card is recognised at New card.");
    $("target-w").value = c.width_mm ?? "";
    $("target-h").value = c.height_mm ?? "";
    $("target-size").hidden = $("target").value !== "";
  }
  async function saveTarget(body) {
    try {
      const r = await api("/target", { method: "POST", body: JSON.stringify(body) });
      showTarget(r.target, r, r.auto);
      if (r.auto) return;
      const size = `${fmt(r.width_mm / 10)} × ${fmt(r.height_mm / 10)} cm`;
      $("target-msg").textContent = (r.target ? T("Card: {name}.", { name: $("target").selectedOptions[0].text.split(" · ")[0] })
                                              : T("Card: {size}, no score.", { size })) + " " +
        (r.size_changed ? T("Another size: tap Set up card, then New card.") : T("Applies from the next New card."));
    } catch (e) { $("target-msg").textContent = e.message; }
  }
  $("target").addEventListener("change", () => {
    const id = $("target").value;
    $("target-size").hidden = id !== "";
    if (id) saveTarget({ target: id });
    else { $("target-msg").textContent = T("Fill in the width and height of the card in mm."); $("target-w").focus(); }
  });
  $("btn-target-size").addEventListener("click", () => {
    const w = Number($("target-w").value), h = Number($("target-h").value);
    if (!w || !h) { $("target-msg").textContent = T("Fill in the width and height."); return; }
    saveTarget({ target: null, width_mm: w, height_mm: h });
  });

  // ---- shooting position: kept on the lane, stored with every series from the next one ----
  // four buttons with a picture (tap the chosen one again: none) and a tick for supported
  let position = null;
  function showPosition(pos, supported) {
    position = pos || null;
    document.querySelectorAll("#positions .pos").forEach((b) =>
      b.setAttribute("aria-pressed", String(b.dataset.pos === position)));
    $("supported").checked = !!supported;
  }
  async function savePosition(pos) {
    try {
      const r = await api("/position", { method: "POST",
        body: JSON.stringify({ position: pos, supported: $("supported").checked }) });
      showPosition(r.position, r.supported);
      const text = DVS.positionText(r);
      $("position-msg").textContent = text ? T("Next series: {position}.", { position: text }) : "";
    } catch (e) { $("position-msg").textContent = e.message; }
  }
  document.querySelectorAll("#positions .pos").forEach((b) =>
    b.addEventListener("click", () => savePosition(b.dataset.pos === position ? null : b.dataset.pos)));
  $("supported").addEventListener("change", () => savePosition(position));

  // ---- a note with the series on screen: also later, while leafing through this card ----
  function showRemark(s) {
    const can = s.number > 0 && s.id && s.rect_path;
    $("remark-row").hidden = !can;
    $("remark-msg").hidden = true;
    if (can && document.activeElement !== $("remark")) $("remark").value = (s.meta && s.meta.remark) || "";
  }
  async function saveRemark() {
    if (!shown || !shown.id) return;
    const id = shown.id;
    try {
      const r = await api(`/series/${id}/remark`, { method: "POST", body: JSON.stringify({ remark: $("remark").value }) });
      const s = seriesList.find((x) => x.id === id);
      if (s) s.meta = r.meta;
      if (shown.id === id) shown.meta = r.meta;
      $("remark-msg").textContent = r.meta.remark ? T("Note saved.") : T("Note removed.");
    } catch (e) { $("remark-msg").textContent = e.message; }
    $("remark-msg").hidden = false;
    $("remark").blur();
  }
  $("btn-remark").addEventListener("click", saveRemark);

  // ---- match: the shooter thinks a series is not right, the range officer looks at it again ----
  function showReview(s) {
    const m = s.meta && s.meta.match;
    const can = !!match && !!m && m.id === match.id && m.series > 0;
    $("review-row").hidden = !can;
    if (!can) return;
    const r = s.meta.review;
    $("btn-review").hidden = !!r && r.state === "open";
    $("btn-review").textContent = r ? T("Ask for a review again") : T("Ask for a review");
    $("review-msg").className = "review-msg " + (r ? r.state : "");
    $("review-msg").textContent = !r ? "" : r.state === "open"
      ? T("Review asked: {reason}. The range officer will look at it.", { reason: r.reason || "–" }) +
        (r.marks && r.marks.length ? " " + (r.marks.length === 1 ? T("1 mark.") : T("{n} marks.", { n: r.marks.length })) : "")
      : r.state === "accepted" ? T("Review: accepted by the range officer.") : T("Review: rejected by the range officer.");
  }
  $("btn-review").addEventListener("click", () => openEdit(true));
  $("remark").addEventListener("keydown", (ev) => { if (ev.key === "Enter") saveRemark(); });

  // ---- who is shooting: kept on the lane for today, stored with every series ----------------
  // This phone remembers its shooter's details and fills them in on a lane where nobody is set yet.
  const SHOOTER_KEY = "dvscam-shooter";
  const FIELDS = ["name", "firearm", "optic", "ammo", "member"];
  const field = (k) => $(`sh-${k}`);
  const mine = () => { try { return JSON.parse(localStorage.getItem(SHOOTER_KEY)) || null; } catch { return null; } };
  let filledIn = false;           // only once per visit: 'Someone else' must not bring the details back
  function shooterLine(sh) {
    return sh ? T("Shooter: {name}", { name: [sh.name, sh.firearm].filter(Boolean).join(" · ") })
              : T("Shooter: who is shooting?");
  }
  function showShooter(sh) {
    $("shooter-summary").textContent = shooterLine(sh);
    if (!$("shooter-box").open) FIELDS.forEach((k) => (field(k).value = (sh && sh[k]) || ""));
    if (!sh && !filledIn && mine() && mine().name) {
      filledIn = true;
      saveShooter(mine(), T("Your details from this phone are filled in."));
    }
    filledIn = true;
  }
  async function saveShooter(details, done) {
    try {
      const r = await api("/shooter", { method: "POST", body: JSON.stringify(details) });
      if (r.shooter) localStorage.setItem(SHOOTER_KEY, JSON.stringify(r.shooter));
      $("shooter-box").open = false;
      showShooter(r.shooter);
      $("shooter-msg").textContent = done || (r.shooter ? T("Saved: from the next series on.") : "");
    } catch (e) { $("shooter-msg").textContent = e.message; }
  }
  $("btn-shooter-save").addEventListener("click", () => {
    const details = Object.fromEntries(FIELDS.map((k) => [k, field(k).value.trim()]));
    if (!details.name) { $("shooter-msg").textContent = T("Fill in a name"); field("name").focus(); return; }
    saveShooter(details);
  });
  $("btn-shooter-clear").addEventListener("click", async () => {
    localStorage.removeItem(SHOOTER_KEY);       // a shared phone or the screen at the firing line
    FIELDS.forEach((k) => (field(k).value = ""));
    try {
      await api("/shooter", { method: "POST", body: "{}" });
      $("shooter-summary").textContent = shooterLine(null);
      $("shooter-msg").textContent = T("Cleared: fill in who shoots now.");
      $("shooter-box").open = true;
      field("name").focus();
    } catch (e) { $("shooter-msg").textContent = e.message; }
  });

  refresh().then(() => {
    // from the range officer's page (a review): /lane/N?series=<id> opens that series
    const wanted = seriesList.find((x) => x.id === Number(new URLSearchParams(location.search).get("series")));
    if (wanted) showSeries({ ...wanted, annotated: wanted.annotated_path, raw: wanted.raw_path });
  }).catch((e) => ($("result").textContent = e.message));
  cameraStatus();
  setInterval(cameraStatus, 15000);
  // during a match the photos come from the range officer's page: follow them (and the end of the match)
  setInterval(async () => {
    if (!match || document.visibilityState !== "visible" || !$("edit").hidden || !$("setup").hidden) return;
    try {
      const lane = await api("");
      if (JSON.stringify([lane.match, lane.series.map((s) => [s.id, s.annotated_path, s.meta.review && s.meta.review.state])]) !== lastSeen) await refresh();
    } catch { /* next time */ }
  }, 4000);
})();
