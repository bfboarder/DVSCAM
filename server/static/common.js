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
  // shooting position and the note of a series (lane page: position only, the note is in its field)
  const POSITION = () => ({ prone: T("Prone"), sitting: T("Sitting"), kneeling: T("Kneeling"), standing: T("Standing") });
  function positionText(m) {
    const pos = (m && POSITION()[m.position]) || "";
    if (!m || !m.supported) return pos;
    return pos ? T("{position}, supported", { position: pos }) : T("Supported");
  }
  // name under the photo; with several calibres on this card also the calibre of the series
  function captionText(s, seriesList) {
    const calName = (m) => (m && m.hole_mm ? (m.calibre || `${m.hole_mm} mm`) : null);
    const calibres = new Set(seriesList.filter((x) => x.number > 0).map((x) => calName(x.meta)).filter(Boolean));
    return T("Series {n}", { n: s.number }) + (calibres.size > 1 && calName(s.meta) ? ` · ${calName(s.meta)}` : "") +
      (positionText(s.meta) ? ` · ${positionText(s.meta)}` : "");
  }

  // ---- leaf through the series of this card: swipe over the photo, the arrows, or the arrow keys ----
  // list(): all series; shown(): the one on screen; pick(s): show it; ready(): false while busy.
  // Returns a function that updates the arrows and dots: call it after every change.
  function setupLeafing({ list, shown, pick, ready = () => true }) {
    const photo = $("photo"), prev = $("btn-prev"), next = $("btn-next"), dots = $("dots");
    const index = () => { const now = shown(); return now ? list().findIndex((s) => s.id === now.id) : -1; };
    const step = (by) => {
      const at = index(), s = at < 0 ? null : list()[at + by];
      if (s && ready()) pick(s);
    };
    prev.addEventListener("click", () => step(-1));
    next.addEventListener("click", () => step(1));
    document.addEventListener("keydown", (ev) => {
      if (ev.key !== "ArrowLeft" && ev.key !== "ArrowRight") return;
      if (ev.altKey || ev.ctrlKey || ev.metaKey || /^(INPUT|SELECT|TEXTAREA)$/.test(ev.target.tagName)) return;
      if (!photo.offsetParent || !$("zoom").hidden) return;       // editing, setting up, or enlarged
      step(ev.key === "ArrowLeft" ? -1 : 1);
    });
    let start = null, swiped = 0;
    photo.addEventListener("touchstart", (ev) => {
      start = ev.touches.length === 1 ? [ev.touches[0].clientX, ev.touches[0].clientY] : null;   // two fingers: pinch
    }, { passive: true });
    photo.addEventListener("touchcancel", () => { start = null; });
    photo.addEventListener("touchend", (ev) => {
      if (!start) return;
      const dx = ev.changedTouches[0].clientX - start[0], dy = ev.changedTouches[0].clientY - start[1];
      start = null;
      if (Math.abs(dx) < 40 || Math.abs(dx) < 1.5 * Math.abs(dy)) return;
      swiped = Date.now();
      step(dx < 0 ? 1 : -1);
    });
    // a swipe is not a tap: do not enlarge the photo
    photo.addEventListener("click", (ev) => { if (Date.now() - swiped < 400) ev.stopImmediatePropagation(); }, true);

    return () => {
      const n = list().length, at = index();
      prev.hidden = at <= 0;
      next.hidden = at < 0 || at >= n - 1;
      dots.replaceChildren();
      if (at < 0 || n < 2) return;
      if (n > 12) { dots.textContent = `${at + 1} / ${n}`; return; }
      for (let i = 0; i < n; i++) {
        const dot = document.createElement("i");
        if (i === at) dot.className = "on";
        dots.append(dot);
      }
    };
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

  // ---- match mode (#52): what the shooters on a match lane see --------------------------------
  function matchText(m) {
    if (!m) return "";
    const name = m.name ? `${m.name} · ` : "";
    const of = m.planned_series ? " " + T("of {total}", { total: m.planned_series }) : "";
    const shots = m.shots ? " · " + T("{n} shots", { n: m.shots }) : "";
    if (m.state === "shooting") return name + T("Match: series {n}, shoot now", { n: m.series + of }) + shots;
    if (!m.series) return name + T("Match: wait for the first series") + shots;
    return name + T("Match: series {n} done, wait for the next one", { n: m.series + of }) + shots;
  }

  return { setupQr, positionText, matchText, scoreText, cardTotalText, groupText, seriesText, captionText, setupLeafing, setupZoom, keepScreenOn };
})();
