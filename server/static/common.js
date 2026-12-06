// Shared by the lane page (shooter) and the watch page (read only): result texts, the
// enlarged photo and keeping the screen on.
window.DVS = (() => {
  const $ = (id) => document.getElementById(id);

  // score of a series (card types from the list; none for a card of a free size)
  function scoreText(s) {
    const m = s.meta || {};
    if (m.score === undefined) return "";
    const outside = s.holes.filter((h) => h.score === null && h.label);
    return T("score {n}", { n: m.score }) + (m.x_count ? ` (${m.x_count}x)` : "") +
      (outside.length ? ` · ${outside.length} ${T(outside[0].label)}` : "");
  }
  // total of the card up to series s, from the second series on
  function cardTotalText(s, seriesList) {
    const upTo = seriesList.filter((x) => x.number > 0 && x.number <= s.number && x.meta && x.meta.score !== undefined);
    if (upTo.length < 2) return "";
    const total = upTo.reduce((a, x) => a + x.meta.score, 0);
    const xs = upTo.reduce((a, x) => a + (x.meta.x_count || 0), 0);
    return " · " + T("card {n}", { n: total }) + (xs ? ` (${xs}x)` : "");
  }
  // group size: centre to centre of the two outermost holes, in mm (and MOA/mrad with a distance)
  function groupText(m) {
    if (!m || m.group_mm === undefined) return "";
    const angle = m.group_moa !== undefined ? ` (${m.group_moa.toFixed(1)} MOA, ${m.group_mrad.toFixed(2)} mrad)` : "";
    return `${Math.round(m.group_mm)} mm${angle}`;
  }
  // one line under the photo of a series
  function seriesText(s, seriesList) {
    const n = s.holes.length;
    return (n === 1 ? T("1 new hole") : T("{n} new holes", { n })) +
      (scoreText(s) ? ` · ${scoreText(s)}` : "") +
      (groupText(s.meta) ? " · " + T("group {size}", { size: groupText(s.meta) }) : "") +
      (s.meta && s.meta.edited ? " " + T("(edited)") : "") +
      cardTotalText(s, seriesList);
  }
  // the history list: one button per series, showing it when tapped
  function fillHistory(list, series, onPick) {
    list.innerHTML = "";
    // several calibres on this card: show the calibre of each series
    const calName = (m) => (m && m.hole_mm ? (m.calibre || `${m.hole_mm} mm`) : null);
    const calibres = new Set(series.filter((s) => s.number > 0).map((s) => calName(s.meta)).filter(Boolean));
    series.forEach((s) => {
      const li = document.createElement("li");
      const b = document.createElement("button");
      b.type = "button";
      b.textContent = s.number === 0 ? T("Clean card") : T("Series {n}: {holes} holes", { n: s.number, holes: s.holes.length }) +
        (s.meta && s.meta.score !== undefined ? ` · ${s.meta.score}${s.meta.x_count ? ` (${s.meta.x_count}x)` : ""}` : "") +
        (s.meta && s.meta.group_mm !== undefined ? ` · ${Math.round(s.meta.group_mm)} mm` : "") +
        (calibres.size > 1 && calName(s.meta) ? ` · ${calName(s.meta)}` : "");
      b.addEventListener("click", () => onPick(s));
      li.appendChild(b);
      list.appendChild(li);
    });
  }

  // ---- enlarge the card: tap the photo, tap again to zoom in where you tap ------
  function setupZoom() {
    const zoom = $("zoom"), zoomBox = $("zoom-box"), zoomImg = $("zoom-img");
    $("photo").addEventListener("click", () => {
      zoomImg.src = $("photo").src;
      zoomBox.classList.remove("in");
      zoom.hidden = false;
    });
    zoomImg.addEventListener("click", (ev) => {
      const r = zoomImg.getBoundingClientRect();
      const fx = (ev.clientX - r.left) / r.width, fy = (ev.clientY - r.top) / r.height;
      zoomBox.classList.toggle("in");
      if (zoomBox.classList.contains("in")) {       // keep the tapped spot in the middle
        zoomBox.scrollLeft = fx * zoomImg.offsetWidth - zoomBox.clientWidth / 2;
        zoomBox.scrollTop = fy * zoomImg.offsetHeight - zoomBox.clientHeight / 2;
      }
    });
    const closeZoom = () => { zoom.hidden = true; };
    $("zoom-close").addEventListener("click", closeZoom);
    document.addEventListener("keydown", (ev) => { if (ev.key === "Escape") closeZoom(); });
  }

  // ---- keep the phone screen on while the page is open ------------------------
  // The Wake Lock API needs https (or localhost). The Pi serves plain http, so most phones
  // get the fallback: a tiny silent black video (2 kB) playing in a loop, out of sight;
  // a playing video keeps the screen on. Phones only start it after a tap on the page.
  function keepScreenOn() {
    let wakeLock = null;
    let video = null;
    function playVideo() {
      if (!video) {
        video = document.createElement("video");
        video.src = "/static/keepawake.mp4";
        video.muted = true;
        video.loop = true;
        video.playsInline = true;
        video.setAttribute("playsinline", "");
        video.setAttribute("aria-hidden", "true");
        video.className = "keepawake";
        document.body.appendChild(video);
      }
      if (video.paused) video.play().catch(() => { /* needs a tap first: tried again on the next one */ });
    }
    async function keepAwake() {
      if (document.visibilityState !== "visible") return;
      if (window.isSecureContext && "wakeLock" in navigator) {
        if (wakeLock) return;
        try {
          wakeLock = await navigator.wakeLock.request("screen");
          wakeLock.addEventListener("release", () => { wakeLock = null; });
          return;
        } catch { /* refused (e.g. battery saver): use the video */ }
      }
      playVideo();
    }
    document.addEventListener("visibilitychange", keepAwake);
    document.addEventListener("click", keepAwake);
    document.addEventListener("touchend", keepAwake);
    keepAwake();
  }

  // ---- QR code of the watch page: shown on request, so it is only made when needed ----
  function setupQr() {
    const btn = $("btn-qr"), img = $("qr");
    if (!btn) return;
    btn.addEventListener("click", () => {
      if (!img.getAttribute("src")) img.src = img.dataset.src;
      img.hidden = !img.hidden;
      btn.textContent = img.hidden ? T("Show QR code to watch") : T("Hide QR code");
    });
  }

  return { setupQr, scoreText, cardTotalText, groupText, seriesText, fillHistory, setupZoom, keepScreenOn };
})();
