// Signal strength of every camera, refreshed every 2 s: for placing the cameras and the router.
(() => {
  const $ = (id) => document.getElementById(id);
  let lowest = {};                       // lane id -> weakest rssi seen since the page was opened
  let lanes = [];                        // the last answer of /api/signal

  const quality = (v) => v > -67 ? ["good", "Good"] : v > -80 ? ["usable", "Usable"] : ["weak", "Weak"];
  const bar = (v) => Math.max(4, Math.min(100, Math.round((v + 95) / 55 * 100)));     // -95 dBm = empty, -40 = full

  function row(lane) {
    const el = document.createElement("section");
    el.className = "signal-row";
    const head = document.createElement("div");
    head.className = "signal-head";
    head.append(Object.assign(document.createElement("strong"), { textContent: lane.name }),
                Object.assign(document.createElement("span"), { className: "muted small", textContent: lane.url.replace("http://", "") }));
    const value = document.createElement("div");
    value.className = "signal-value";
    const meter = document.createElement("div");
    meter.className = "signal-bar";
    const fill = document.createElement("span");
    meter.append(fill);
    const extra = document.createElement("div");
    extra.className = "muted small";
    if (lane.busy) {
      value.textContent = "taking a photo…";
    } else if (!lane.online || lane.rssi == null) {
      value.textContent = "not reachable";
      el.classList.add("weak");
      extra.textContent = lowest[lane.id] != null ? `Lowest: ${lowest[lane.id]} dBm` : "";
    } else {
      lowest[lane.id] = Math.min(lowest[lane.id] ?? 0, lane.rssi);
      const [cls, word] = quality(lane.rssi);
      el.classList.add(cls);
      value.textContent = `${lane.rssi} dBm · ${word}`;
      fill.style.width = bar(lane.rssi) + "%";
      extra.textContent = `Lowest: ${lowest[lane.id]} dBm · answer in ${lane.ping_ms} ms`;
    }
    el.append(head, value, meter, extra);
    return el;
  }

  async function refresh() {
    try {
      const r = await fetch("/api/signal", { cache: "no-store" });
      if (r.status === 401) { location.href = "/admin/login?next=/signal"; return; }
      const body = await r.json();
      lanes = body.lanes;
      $("signal").replaceChildren(...body.lanes.map(row));
      if (!body.lanes.length) $("msg").textContent = "No lanes with a camera.";
      else $("msg").textContent = "";
    } catch {
      $("msg").textContent = "DVS CAM does not answer. Is this phone still on the wifi?";
    }
    setTimeout(refresh, 2000);
  }
  $("btn-reset").addEventListener("click", () => { lowest = {}; });     // shown at the next refresh
  $("btn-restart-all").addEventListener("click", async () => {
    const online = lanes.filter((l) => l.online || l.busy);
    if (!online.length) { $("restart-msg").textContent = "No camera is reachable."; return; }
    if (!confirm(`Restart ${online.length} camera(s)?`)) return;
    $("restart-msg").textContent = "Restarting…";
    const results = await Promise.all(online.map(async (l) => {
      const r = await fetch(`/api/lanes/${l.id}/restart`, { method: "POST" });
      const data = await r.json().catch(() => ({}));
      return r.ok ? null : `${l.name}: ${data.error || r.status}`;
    }));
    const failed = results.filter(Boolean);
    $("restart-msg").textContent = failed.length ? failed.join(" · ")
      : "Restarting. The cameras are back in about 15 s.";
  });
  refresh();
})();
