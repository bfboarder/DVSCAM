// Settings: name, logo, lanes, PIN and wifi. Saving changes config.yaml and restarts DVS CAM (Windows and Raspberry Pi).
(() => {
  const $ = (id) => document.getElementById(id);
  const form = $("settings");
  let info = null;
  let names = [];                      // what is typed per lane, also for lanes hidden by a lower number

  async function load() {
    const r = await fetch("/api/settings");
    if (r.status === 401) { location.href = "/admin/login?next=" + encodeURIComponent(location.pathname + location.search); return; }
    const body = await r.json().catch(() => ({}));
    if (!r.ok) { $("msg").textContent = body.error || `Error ${r.status}`; $("msg").className = "error"; return; }
    info = body;
    for (const key of ["title", "subtitle", "keep_days", "port"]) if ($(key)) $(key).value = info[key];
    $("wifi_ssid").value = info.wifi.ssid;
    $("wifi_show_password").checked = info.wifi.show_password;
    $("demo").checked = info.demo;
    $("lanes").max = info.max_lanes;
    $("lanes").value = Math.max(1, info.lanes.length);
    names = info.lanes.map((l) => l.name);
    $("net").textContent = info.camera_net;
    $("net1").textContent = info.camera_net + "101";
    if (info.logo) { $("logo-img").src = "/logo?t=" + info.started; $("logo-img").hidden = false; $("logo-none").hidden = true; }
    $("no-logo-row").hidden = !info.logo;
    $("pin-now").textContent = info.has_pin ? "A PIN is set. Leave the field empty to keep it." : "There is no PIN yet: anyone on the wifi can open the admin pages.";
    $("pin-label").textContent = info.has_pin ? "New PIN" : "PIN (4 to 12 digits or letters)";
    $("no-pin-row").hidden = !info.has_pin;
    wifiText();
    laneRows();
    form.hidden = false;
  }

  function laneRows() {
    const count = Math.max(1, Math.min(info.max_lanes, Number($("lanes").value) || 1));
    const rows = [];
    for (let n = 1; n <= count; n++) {
      const input = Object.assign(document.createElement("input"), {
        type: "text", maxLength: 30, value: names[n - 1] || `Lane ${n}`, ariaLabel: `Name of lane ${n}` });
      input.addEventListener("input", () => { names[n - 1] = input.value; });
      const tr = document.createElement("tr");
      tr.append(Object.assign(document.createElement("td"), { textContent: `Lane ${n} · ${info.camera_net}${100 + n}` }),
                document.createElement("td"));
      tr.lastChild.append(input);
      rows.push(tr);
    }
    $("lane-names").replaceChildren(...rows);
  }

  function wifiText() {
    const same = info.wifi.has_password && $("wifi_ssid").value.trim() === info.wifi.ssid;
    $("wifi_password").placeholder = same ? "Unchanged" : "";
    $("wifi_password").disabled = $("wifi_no_password").checked;
  }

  $("lanes").addEventListener("input", laneRows);
  $("wifi_ssid").addEventListener("input", wifiText);
  $("wifi_no_password").addEventListener("change", wifiText);
  $("show-pin").addEventListener("change", () => { $("pin").type = $("show-pin").checked ? "text" : "password"; });
  $("no_pin").addEventListener("change", () => { $("pin").disabled = $("no_pin").checked; });
  $("logo").addEventListener("change", () => {
    const file = $("logo").files[0];
    if (!file) return;
    $("logo-img").src = URL.createObjectURL(file);
    $("logo-img").hidden = false;
    $("logo-none").hidden = true;
    $("no_logo").checked = false;
  });

  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    $("error").textContent = "";
    if (!info.has_pin && !$("pin").value && !confirm("Save without an admin PIN? Anyone on the wifi can then change the settings of the cameras.")) return;
    const data = new FormData(form);
    const count = Number($("lanes").value);
    data.set("lane_names", JSON.stringify(Array.from({ length: count }, (_, i) => names[i] || `Lane ${i + 1}`)));
    $("btn-save").disabled = true;
    try {
      const r = await fetch("/api/settings", { method: "POST", body: data });
      const body = await r.json().catch(() => ({}));
      if (r.status === 401) { location.href = "/admin/login?next=/settings"; return; }
      if (!r.ok) throw new Error(body.error || `Error ${r.status}`);
      form.hidden = true;
      $("msg").className = "";
      $("msg").textContent = "Saved. DVS CAM is restarting…";
      await waitForRestart(body.port);
    } catch (err) {
      $("error").textContent = err.message;
      $("btn-save").disabled = false;
    }
  });

  // the new copy of DVS CAM answers with another start time; on another port only "it answers" can be seen
  async function waitForRestart(port) {
    const base = port ? `${location.protocol}//${location.hostname}${Number(port) === 80 ? "" : ":" + port}` : location.origin;
    const samePort = base === location.origin;
    const end = Date.now() + 60000;
    await new Promise((ok) => setTimeout(ok, 2500));
    while (Date.now() < end) {
      try {
        if (samePort) {
          const r = await fetch("/api/settings", { cache: "no-store" });
          if (r.ok && (await r.json()).started !== info.started) break;
        } else {
          await fetch(base + "/", { mode: "no-cors", cache: "no-store" });
          break;
        }
      } catch { /* not there yet */ }
      await new Promise((ok) => setTimeout(ok, 1000));
    }
    if (Date.now() >= end) {
      $("msg").textContent = "DVS CAM did not come back. Start it again with the DVS CAM shortcut; the settings are saved.";
      return;
    }
    location.href = base + "/settings?saved";
  }

  load();
})();
