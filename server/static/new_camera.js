// Flash a new camera over USB (on the PC that runs DVS CAM, or on the Pi), and find cameras on the network.
(() => {
  const $ = (id) => document.getElementById(id);
  const api = (path, opts = {}) => fetch(path, { headers: { "Content-Type": "application/json" }, ...opts })
    .then(async (r) => {
      const body = await r.json().catch(() => ({}));
      if (r.status === 401) location.href = "/admin/login?next=/camera/new";
      if (!r.ok) throw new Error(body.error || `Error ${r.status}`);
      return body;
    });

  let info = null;
  let touched = false;            // the user chose a wifi network or address: do not fill it in again
  const option = (value, text) => Object.assign(document.createElement("option"), { value, textContent: text });
  // only when something changed: filling an open list would close it
  function fill(select, options) {
    const key = JSON.stringify(options);
    if (select.dataset.key === key) return;
    const chosen = select.value;
    select.dataset.key = key;
    select.replaceChildren(...options.map(([value, text]) => option(value, text)));
    if (options.some(([value]) => String(value) === chosen)) select.value = chosen;
  }
  const addressKind = () => document.querySelector("input[name=address]:checked")?.value;
  const setAddressKind = (kind) => { document.querySelector(`input[name=address][value=${kind}]`).checked = true; };

  // the empty password field means: use the password Windows has for this network (on the Pi: the one in Settings)
  const pc = () => (info.pi ? "the Pi" : "this PC");
  const Pc = () => (info.pi ? "The Pi" : "This PC");
  const usesPcPassword = () => info.wifi.has_password && $("ssid").value === info.wifi.ssid && !$("password").value;

  function wifiText() {
    const onPc = info.wifi.ssid && $("ssid").value === info.wifi.ssid;
    const parts = [];
    $("password").placeholder = !usesPcPassword() ? "" : info.pi ? "The password in Settings" : "The password this PC uses";
    if (onPc && info.wifi.has_password) parts.push(info.pi ? "Leave the password empty to use the one of the Pi's wifi (Settings)."
      : "Leave the password empty to use the one this PC has for this network.");
    if (onPc && info.wifi.band === "5") parts.push("This PC is on 5 GHz. The camera can only use 2.4 GHz: fine when the router sends both under the same name.");
    $("wifi-msg").textContent = parts.join(" ");
    $("btn-pc-wifi").hidden = !info.wifi.ssid || onPc;
    $("btn-pc-wifi").textContent = `Use the network of ${pc()}: ${info.wifi.ssid}`;
    $("fixed").textContent = `192.168.0.${100 + Number($("lane").value || 1)}`;
  }

  function fillPcWifi() {
    $("ssid").value = info.wifi.ssid || "";
    $("password").value = "";
    setAddressKind((info.address || "").startsWith("192.168.0.") ? "static" : "auto");
  }

  function fillPorts() {
    fill($("port"), info.ports.map((p) => [p.port, p.name.includes(p.port) ? p.name : `${p.port} · ${p.name}`]));
    const now = info.ports.find((p) => p.port === $("port").value);
    $("port-msg").textContent = !info.ports.length
      ? "No board found. Put the USB cable in; some cables only charge." +
        (info.pi ? "" : " Still nothing? Windows may need the driver of the USB chip (CH343 or CH340, from wch-ic.com).")
      : !now.board ? "This does not look like a camera board: check that it is the right one."
      : now.native ? "This is the board's own USB socket. Is there another one (UART or COM)? Use that." : "";
    $("btn-flash").disabled = !info.ports.length;
  }

  function fillAddresses() {
    $("addresses").replaceChildren(...info.lanes.map((l) => {
      const row = document.createElement("tr");
      for (const text of [l.name, l.url.replace("http://", "")]) row.insertCell().textContent = text;
      return row;
    }));
  }

  async function load() {
    info = await api("/api/flash");
    fill($("lane"), info.lanes.map((l) => [l.id, l.name]));
    if (!touched) fillPcWifi();
    fillPorts();
    fillAddresses();
    wifiText();
  }

  for (const id of ["ssid", "password"]) $(id).addEventListener("input", () => { touched = true; wifiText(); });
  document.querySelectorAll("input[name=address]").forEach((e) => e.addEventListener("change", () => { touched = true; }));
  $("lane").addEventListener("change", wifiText);
  $("port").addEventListener("change", fillPorts);
  $("btn-pc-wifi").addEventListener("click", () => { fillPcWifi(); wifiText(); });
  $("show").addEventListener("change", () => { $("password").type = $("show").checked ? "text" : "password"; });

  // ---- flashing ----
  const STEPS = {
    connecting: "Connecting to the board…", writing: "Writing the firmware…", starting: "Starting the camera…",
    wifi: "The camera joins the wifi…", camera: "On the wifi. Starting the camera module…",
    done: "The camera is ready", failed: "It did not work",
  };
  let timer = null;

  function showJob(job) {
    const busy = !["idle", "done", "failed"].includes(job.step);
    $("form").hidden = job.step !== "idle";
    $("progress").hidden = job.step === "idle";
    if (job.step === "idle") return false;
    $("step").textContent = job.step === "done" && job.warnings.length ? "On the wifi, but something is wrong" : STEPS[job.step];
    $("bar").hidden = !busy;
    if (job.step === "writing") $("bar").value = job.percent; else $("bar").removeAttribute("value");
    $("warnings").replaceChildren(...(job.warnings || []).map((w) =>
      Object.assign(document.createElement("p"), { className: "card-msg bad", textContent: w })));
    $("detail").textContent = job.step === "failed" ? job.error : job.step !== "done" ? "Leave the USB cable in." :
      `Lane ${job.lane} has the address ${job.url.replace("http://", "")}, signal ${job.rssi} dBm. ` +
      (job.reachable ? `${Pc()} can reach it: you can take out the USB cable.`
        : info.pi ? "The Pi cannot reach it. Is its access point on, and did the camera get the wifi of the Pi?"
        : "This PC cannot reach it. Is the PC on the same wifi network as the camera?");
    $("log").textContent = (job.log || []).join("\n");
    $("btn-test").hidden = job.step !== "done" || !job.reachable;
    $("btn-test").href = `/lane/${job.lane}/camera`;
    $("btn-again").hidden = busy;
    $("btn-again").textContent = job.step === "failed" ? "Try again" : "Flash another camera";
    return busy;
  }

  async function follow() {
    clearTimeout(timer);
    try {
      const { job } = await api("/api/flash?job");
      if (showJob(job)) timer = setTimeout(follow, 700);
      else await load();
    } catch { timer = setTimeout(follow, 2000); }
  }

  $("form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    const lane = info.lanes.find((l) => l.id === Number($("lane").value));
    if (!confirm(`Flash the board on ${$("port").value} as the camera of ${lane.name}? Everything on it is replaced.`)) return;
    $("btn-flash").disabled = true;
    try {
      await api("/api/flash", { method: "POST", body: JSON.stringify({
        port: $("port").value, lane: lane.id, ssid: $("ssid").value, password: $("password").value,
        pc_password: usesPcPassword(), static_ip: addressKind() === "static" }) });
      await follow();
    } catch (e) {
      $("port-msg").textContent = e.message;
      $("port-msg").scrollIntoView({ block: "center" });
    } finally { $("btn-flash").disabled = !info.ports.length; }
  });
  $("btn-again").addEventListener("click", async () => {
    await load().catch(() => {});
    $("progress").hidden = true;
    $("form").hidden = false;
  });

  // ---- finding ----
  $("btn-find").addEventListener("click", async () => {
    $("btn-find").disabled = true;
    $("find-msg").textContent = "Looking…";
    try {
      const { found } = await api("/api/cameras/find", { method: "POST" });
      $("find-msg").textContent = !found.length ? `No cameras found on the network of ${pc()}.`
        : found.map((c) => `Lane ${c.lane}: ${c.url.replace("http://", "")}` +
            (c.double ? " (two cameras have this lane number: flash one of them again)" : c.used ? "" : " (this lane is not in the settings)")).join(" · ");
      await load();
    } catch (e) { $("find-msg").textContent = e.message; }
    finally { $("btn-find").disabled = false; }
  });

  // a board that is plugged in shows up by itself
  setInterval(() => { if (!$("form").hidden && document.visibilityState === "visible" && info) load().catch(() => {}); }, 3000);
  load().then(() => { if (!["idle", "done", "failed"].includes(info.job.step)) follow(); }).catch((e) => { $("port-msg").textContent = e.message; });
})();
