// Focusing page: keeps fetching a full-resolution piece of the image with a sharpness score.
(() => {
  const lane = document.querySelector("main").dataset.lane;
  const $ = (id) => document.getElementById(id);
  const img = $("live"), scoreEl = $("score"), bestEl = $("best"), info = $("info");
  const graph = $("graph"), ctx = graph.getContext("2d");

  let running = false;
  let point = null;            // {x, y} in full-frame pixels, null = middle
  let best = 0;
  const history = [];          // last scores for the graph

  function fmt(n) { return n.toLocaleString("en-GB", { maximumFractionDigits: 1 }); }

  function drawGraph() {
    const w = graph.width, h = graph.height;
    ctx.clearRect(0, 0, w, h);
    if (history.length < 2) return;
    const max = Math.max(...history, best) * 1.1 || 1;
    const min = Math.min(...history) * 0.9;
    const step = w / (history.length - 1);
    ctx.lineWidth = 2;
    ctx.strokeStyle = "#e8832a";
    ctx.beginPath();
    history.forEach((v, i) => {
      const y = h - ((v - min) / (max - min || 1)) * (h - 6) - 3;
      i ? ctx.lineTo(i * step, y) : ctx.moveTo(0, y);
    });
    ctx.stroke();
    // line for the best value
    const by = h - ((best - min) / (max - min || 1)) * (h - 6) - 3;
    ctx.strokeStyle = "rgba(60,141,78,.6)";
    ctx.setLineDash([4, 4]);
    ctx.beginPath(); ctx.moveTo(0, by); ctx.lineTo(w, by); ctx.stroke();
    ctx.setLineDash([]);
  }

  async function grab() {
    const params = new URLSearchParams({ size: $("size").value });
    if (point) { params.set("x", point.x); params.set("y", point.y); }
    const r = await fetch(`/api/lanes/${lane}/focus?${params}`, { cache: "no-store" });
    if (!r.ok) {
      let msg = `Error ${r.status}`;
      try { msg = (await r.json()).error || msg; } catch (e) { /* not JSON */ }
      throw new Error(msg);
    }
    const blob = await r.blob();
    const old = img.src;
    img.src = URL.createObjectURL(blob);
    if (old) URL.revokeObjectURL(old);

    const score = parseFloat(r.headers.get("X-Sharpness"));
    scoreEl.textContent = fmt(score);
    if (score > best) { best = score; bestEl.textContent = fmt(best); }
    scoreEl.classList.toggle("good", score >= best * 0.97);
    history.push(score);
    if (history.length > 40) history.shift();
    drawGraph();

    showDistance(JSON.parse(r.headers.get("X-Distance") || "null"));

    const [x, y, w, h] = r.headers.get("X-Region").split(",");
    info.textContent = `Crop ${w}×${h} px at (${x}, ${y}) · ${r.headers.get("X-Seconds")} s per image · ` +
      `brightness ${r.headers.get("X-Mean")} · overexposed ${r.headers.get("X-Clipped")}%`;
  }

  // ---- camera distance: from the size of the card in every image (median of the last 3 against jitter) ----
  const distances = [];
  let missed = 0;
  function showDistance(d) {
    const el = $("cam-dist");
    if (!d) {
      if (++missed >= 2) { el.className = "cam-dist"; el.textContent = "Card not found in the image. Is the whole card in view?"; }
      return;
    }
    missed = 0;
    distances.push(d.m);
    if (distances.length > 3) distances.shift();
    const m = [...distances].sort((a, b) => a - b)[Math.floor(distances.length / 2)];
    const off = m - d.focus_m;
    let advice, cls;
    if (Math.abs(off) <= 0.15) { advice = "Good."; cls = "good"; }
    else {
      advice = `Move the camera ${Math.round(Math.abs(off) * 100)} cm ${off > 0 ? "closer to" : "away from"} the card.`;
      cls = Math.abs(off) <= 0.3 ? "usable" : "weak";
    }
    el.className = "cam-dist " + cls;
    const how = d.calibrated === "this lane" ? "calibrated" : d.calibrated === "other lanes" ? "calibrated on another lane" : "not calibrated, ±10 cm";
    el.textContent = `${m.toFixed(2)} m from the card (sharp at ${d.focus_m} m, ${how}). ${advice}`;
  }
  $("btn-measured").addEventListener("click", async () => {
    const v = $("measured").value.trim();
    try {
      const r = await fetch(`/api/lanes/${lane}/camera-distance`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ measured_m: v === "" ? null : Number(v) }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      distances.length = 0;
      showDistance(d.camera_distance);
      $("measured").value = "";
      $("measured-msg").textContent = v === "" ? "Calibration removed." : "Calibrated. The other lanes use it too, until they have their own.";
    } catch (e) { $("measured-msg").textContent = e.message; }
  });

  async function loop() {
    while (running) {
      try {
        await grab();
      } catch (e) {
        info.textContent = `No image: ${e.message}. Retrying in 2 s…`;
        await new Promise((res) => setTimeout(res, 2000));
      }
    }
  }

  $("toggle").addEventListener("click", () => {
    running = !running;
    $("toggle").textContent = running ? "Stop live view" : "Start live view";
    if (running) loop();
  });

  $("reset").addEventListener("click", () => {
    best = 0; history.length = 0;
    bestEl.textContent = "–"; drawGraph();
  });

  $("size").addEventListener("change", () => { best = 0; history.length = 0; bestEl.textContent = "–"; });
  $("zoom").addEventListener("change", (e) => $("view").classList.toggle("zoom", e.target.checked));

  // overview: a whole-frame photo (half resolution) to tap the focus point on
  $("overview").addEventListener("click", async () => {
    const box = $("overview-box");
    const wasRunning = running;
    running = false;
    $("toggle").textContent = "Start live view";
    info.textContent = "Fetching overview…";
    try {
      const r = await fetch(`/api/lanes/${lane}/testshot`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ region: "full" }),
      });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || r.status);
      const o = $("overview-img");
      o.src = `/files/${d.image}?t=${Date.now()}`;
      o.dataset.scale = d.scale;
      box.hidden = false;
      info.textContent = "Tap the overview to pick the spot.";
    } catch (e) {
      info.textContent = `Overview failed: ${e.message}`;
      if (wasRunning) $("toggle").click();
    }
  });

  $("overview-img").addEventListener("click", (e) => {
    const o = e.currentTarget, rect = o.getBoundingClientRect();
    const scale = parseFloat(o.dataset.scale || "1");
    point = {
      x: Math.round((e.clientX - rect.left) / rect.width * o.naturalWidth * scale),
      y: Math.round((e.clientY - rect.top) / rect.height * o.naturalHeight * scale),
    };
    $("overview-box").hidden = true;
    best = 0; history.length = 0; bestEl.textContent = "–";
    if (!running) $("toggle").click();
  });
})();
