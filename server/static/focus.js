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

    const [x, y, w, h] = r.headers.get("X-Region").split(",");
    info.textContent = `Crop ${w}×${h} px at (${x}, ${y}) · ${r.headers.get("X-Seconds")} s per image · ` +
      `brightness ${r.headers.get("X-Mean")} · overexposed ${r.headers.get("X-Clipped")}%`;
  }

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
