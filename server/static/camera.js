// Camera test page: status, exposure, test photos and a wifi test.
(() => {
  const laneId = document.querySelector("main").dataset.lane;
  const $ = (id) => document.getElementById(id);
  const api = (path, body) =>
    fetch(`/api/lanes/${laneId}${path}`, body === undefined ? {} : {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }).then(async (r) => {
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
      return data;
    });

  // ---- status ----------------------------------------------------------------
  const LABELS = {
    online: "Reachable", rssi: "Signal (dBm)", ping_ms: "Response time (ms)", battery_v: "Battery (V)",
    free_kb: "Free memory (kB)", uptime_s: "Uptime (s)", ip: "IP address", width: "Width", height: "Height",
    version: "Firmware", rotate: "Image turned",
  };
  let camStatus = {};
  function rssiText(v) {
    if (v === undefined) return "";
    const q = v > -67 ? "excellent" : v > -80 ? "usable" : "weak";
    return `${v} (${q})`;
  }
  async function status() {
    try {
      const s = await api("/camera");
      camStatus = s;
      showFirmware();
      $("status").innerHTML = Object.entries(LABELS)
        .filter(([k]) => s[k] !== undefined && s[k] !== null)
        .map(([k, label]) => {
          const v = k === "rssi" ? rssiText(s[k]) : k === "online" ? (s[k] ? "yes" : "no") : s[k];
          return `<tr><td>${label}</td><td>${v}</td></tr>`;
        }).join("") || "<tr><td>No data</td></tr>";
    } catch (e) {
      $("status").innerHTML = `<tr><td>${e.message}</td></tr>`;
    }
  }

  // ---- exposure controls -------------------------------------------------------
  const mode = () => document.querySelector("input[name=mode]:checked").value;
  function syncControls() {
    $("ae-box").hidden = mode() !== "ae";
    $("exp-box").hidden = mode() !== "exp";
    $("dark-box").hidden = !$("dark-on").checked;
    for (const id of ["exp", "gain", "dexp", "dgain"]) $(`${id}-out`).textContent = $(id).value;
  }
  document.querySelectorAll("input, select").forEach((el) => el.addEventListener("input", syncControls));

  const exposure = () => (mode() === "ae"
    ? { ae: Number($("ae").value) }
    : { exp: Number($("exp").value), gain: Number($("gain").value) });
  const darkExposure = () => ($("dark-on").checked
    ? { exp: Number($("dexp").value), gain: Number($("dgain").value) } : null);

  async function loadSettings() {
    const lane = await api("");
    const e = lane.exposure || { ae: -2 };
    if (e.exp !== undefined) {
      document.querySelector("input[name=mode][value=exp]").checked = true;
      $("exp").value = e.exp; $("gain").value = e.gain || 0;
    } else {
      $("ae").value = e.ae ?? -2;
    }
    if (lane.dark_exposure) {
      $("dark-on").checked = true;
      $("dexp").value = lane.dark_exposure.exp; $("dgain").value = lane.dark_exposure.gain || 0;
    }
    if (!lane.corners) document.querySelector("input[name=region][value=card]").disabled = true;
    showCardSize(lane.card);
    $("distance").value = lane.distance_m ?? "";
    showCameraDistance(lane.camera_distance);
    $("rotate").value = lane.rotate;
    syncControls();
  }

  $("btn-save").addEventListener("click", async () => {
    try {
      await api("/exposure", { exposure: exposure(), dark_exposure: darkExposure() });
      $("save-msg").textContent = "Saved. New series use this exposure.";
    } catch (e) { $("save-msg").textContent = e.message; }
  });

  // ---- card (chosen on the lane page) ------------------------------------------------
  const fmt = (v) => String(Number(v));
  function showCardSize(card) {
    const c = card || {};
    $("card-msg").textContent = c.width_mm ? `Card: ${fmt(c.width_mm / 10)} × ${fmt(c.height_mm / 10)} cm.` : "Card: not set.";
  }

  // ---- camera distance: from the scale of the card; the lens is sharp at one distance only --------
  function showCameraDistance(d) {
    const el = $("cam-dist");
    el.className = "cam-dist";
    if (!d) { el.textContent = "Not known yet: run Set up card first."; return; }
    const off = d.m - d.focus_m;
    const how = d.calibrated === "this lane" ? "calibrated with a laser on this lane"
      : d.calibrated === "other lanes" ? "calibrated on another lane" : "not calibrated: about ±10 cm";
    let advice;
    if (Math.abs(off) <= 0.15) { advice = "Good."; el.classList.add("good"); }
    else {
      advice = `Move the camera ${Math.round(Math.abs(off) * 100)} cm ${off > 0 ? "closer to" : "away from"} the card, then Set up card again.`;
      el.classList.add(Math.abs(off) <= 0.3 ? "usable" : "weak");
    }
    el.textContent = `About ${d.m.toFixed(2)} m from the card; the lens is sharp at ${d.focus_m} m. ${advice}`;
    $("measured-msg").textContent = d.calibrated === "this lane" ? `This is ${how}.`
      : `This is ${how}. Measure once with a laser to calibrate; the other lanes use it too, until they have their own.`;
  }
  $("btn-measured").addEventListener("click", async () => {
    const v = $("measured").value.trim();
    try {
      const r = await api("/camera-distance", { measured_m: v === "" ? null : Number(v) });
      showCameraDistance(r.camera_distance);
      $("measured").value = "";
    } catch (e) { $("measured-msg").textContent = e.message; }
  });

  // ---- distance (for MOA / mrad) ----------------------------------------------------
  $("btn-distance").addEventListener("click", async () => {
    const v = $("distance").value.trim();
    try {
      const r = await api("/distance", { distance_m: v === "" ? null : Number(v) });
      $("distance").value = r.distance_m ?? "";
      $("distance-msg").textContent = r.distance_m
        ? `Saved: ${fmt(r.distance_m)} m. Group sizes also in MOA and mrad from the next series.`
        : "No distance: group sizes in mm only.";
    } catch (e) { $("distance-msg").textContent = e.message; }
  });

  // ---- how the camera sits in its housing ---------------------------------------------
  $("btn-rotate").addEventListener("click", async () => {
    try {
      const r = await api("/rotate", { rotate: $("rotate").value });
      if (!r.changed) { $("rotate-msg").textContent = "Nothing changed."; return; }
      $("rotate-msg").textContent = "Saved. Check the test photo below, then run Set up card and New card.";
      document.querySelector("input[name=region][value=full]").checked = true;   // the corners are cleared
      document.querySelector("input[name=region][value=card]").disabled = true;
      await shot(exposure());
      status();
    } catch (e) { $("rotate-msg").textContent = e.message; }
  });

  // ---- test photos --------------------------------------------------------------
  const region = () => document.querySelector("input[name=region]:checked").value;
  async function shot(exp) {
    const buttons = document.querySelectorAll("button");
    buttons.forEach((b) => (b.disabled = true));
    $("shot-info").textContent = "Taking photo…";
    try {
      const r = await api("/testshot", { region: region(), exposure: exp });
      $("shot").src = `/files/${r.image}?t=${Date.now()}`;
      $("shot").hidden = false;
      $("shot-info").textContent =
        `${r.width}×${r.height}${r.scale > 1 ? " (every 2nd pixel)" : ""}, ${r.kbytes} kB in ${r.seconds} s · ` +
        `mean brightness ${r.mean} · ` +
        `${r.clipped_pct}% overexposed`;
    } catch (e) { $("shot-info").textContent = e.message; }
    finally { buttons.forEach((b) => (b.disabled = false)); }
  }
  $("btn-shot").addEventListener("click", () => shot(exposure()));
  $("btn-shot-dark").addEventListener("click", () =>
    shot({ exp: Number($("dexp").value), gain: Number($("dgain").value) }));

  // ---- wifi test ----------------------------------------------------------------
  $("btn-wifi").addEventListener("click", async () => {
    const list = $("wifi-list");
    list.innerHTML = "";
    const times = [];
    let failed = 0;
    $("btn-wifi").disabled = true;
    for (let i = 1; i <= 10; i++) {
      $("wifi-info").textContent = `Photo ${i} of 10…`;
      const li = document.createElement("li");
      try {
        const r = await api("/testshot", { region: region(), exposure: exposure() });
        times.push(r.seconds);
        li.textContent = `${r.kbytes} kB in ${r.seconds} s`;
      } catch (e) {
        failed++;
        li.textContent = `failed: ${e.message}`;
      }
      list.appendChild(li);
    }
    await status();
    const avg = times.length ? (times.reduce((a, b) => a + b, 0) / times.length).toFixed(1) : "-";
    const max = times.length ? Math.max(...times).toFixed(1) : "-";
    $("wifi-info").textContent =
      `${times.length} of 10 succeeded · average ${avg} s · slowest ${max} s` +
      (failed === 0 && Number(max) <= 5 ? " · PASSED" : "");
    $("btn-wifi").disabled = false;
  });

  // ---- firmware update ------------------------------------------------------------
  let serverFw = {};
  let updating = false;
  function showFirmware() {
    const cam = camStatus.version
      ? `${camStatus.version}${camStatus.build_kind ? ` (${camStatus.build_kind} build)` : ""}`
      : camStatus.online === false ? "camera not reachable"
      : camStatus.source === "folder" ? "test folder, no firmware" : "unknown (older than 0.3.1)";
    const srv = serverFw.version ? `${serverFw.version}, uploaded ${serverFw.uploaded}` : "none uploaded yet";
    $("fw").innerHTML = `<tr><td>On the camera</td><td>${cam}</td></tr>` +
                        `<tr><td>On the server</td><td>${srv}</td></tr>`;
    $("btn-fw-update").disabled = updating || !serverFw.version || !camStatus.online || camStatus.source === "folder";
  }
  async function loadFirmware() {
    serverFw = await fetch("/api/firmware").then((r) => r.json()).catch(() => ({}));
    showFirmware();
  }

  $("btn-fw-upload").addEventListener("click", async () => {
    const file = $("fw-file").files[0];
    if (!file) { $("fw-msg").textContent = "Choose a firmware.bin file first."; return; }
    const form = new FormData();
    form.append("file", file);
    $("fw-msg").textContent = "Uploading…";
    try {
      const r = await fetch("/api/firmware", { method: "POST", body: form });
      const data = await r.json().catch(() => ({}));
      if (!r.ok) throw new Error(data.error || `Error ${r.status}`);
      serverFw = data;
      $("fw-msg").textContent = `Firmware ${data.version} is on the server (${data.size_kb} kB).`;
      showFirmware();
    } catch (e) { $("fw-msg").textContent = e.message; }
  });

  const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
  $("btn-fw-update").addEventListener("click", async () => {
    const from = camStatus.version || "?";
    if (from === serverFw.version &&
        !confirm(`The camera already has ${from}. Install it again?`)) return;
    updating = true;
    showFirmware();
    $("fw-msg").textContent = `Camera is downloading firmware ${serverFw.version}… (10–30 s)`;
    try {
      await api("/firmware", {});
      $("fw-msg").textContent = "Installed. The camera is restarting…";
      let now = null;
      for (let i = 0; i < 30 && !now; i++) {       // up to ~90 s
        await sleep(3000);
        const s = await api("/camera").catch(() => ({}));
        if (s.online && s.uptime_s < 120) now = s;
      }
      if (!now) {
        $("fw-msg").textContent = "The camera does not answer after the restart. Check it in a minute; " +
                                   "if the new firmware could not get on the wifi it goes back to the old one by itself.";
      } else if (now.version === serverFw.version) {
        $("fw-msg").textContent = `Done: the camera now runs firmware ${now.version}.`;
      } else {
        $("fw-msg").textContent = `The camera restarted with firmware ${now.version}: the update was rolled back. ` +
                                   "Was this board ever flashed over USB with firmware 0.4.0 or later?";
      }
    } catch (e) { $("fw-msg").textContent = e.message; }
    updating = false;
    await status();
  });

  loadFirmware();
  loadSettings().catch((e) => ($("save-msg").textContent = e.message));
  status();
  setInterval(status, 5000);
})();
