// Watch page: follow a lane on another phone or a screen. Read only: it only fetches,
// every few seconds, and shows the newest series as soon as it is there.
(() => {
  const laneId = document.querySelector("main").dataset.lane;
  const $ = (id) => document.getElementById(id);
  const EVERY = 4000;              // ms between checks; one small JSON request

  let series = [];
  let shown = null;                // the series on screen
  let following = true;            // false while the viewer looks at an older series
  let hideMarks = false;
  let lastState = "";

  // changes when the holes of a series are edited (the photo keeps its name)
  const sig = (s) => JSON.stringify([s.holes.length, s.meta]);

  function showSeries(s) {
    const img = s.annotated_path || s.raw_path;
    if (!img) return;
    shown = s;
    const canHide = s.number > 0 && s.id && s.rect_path;
    const src = hideMarks && canHide
      ? `/api/lanes/${laneId}/series/${s.id}/clean.jpg?old=0`
      : `/files/${img}`;
    // the same photo again: do not reload it (no flicker every few seconds)
    const key = src + sig(s);
    if ($("photo").dataset.key !== key) {
      $("photo").dataset.key = key;
      $("photo").src = `${src}${src.includes("?") ? "&" : "?"}t=${Date.now()}`;
    }
    $("photo").hidden = false;
    $("btn-marks").hidden = !canHide;
    $("btn-marks").textContent = hideMarks ? T("Show marks") : T("Hide marks");
    const last = series[series.length - 1];
    $("btn-latest").hidden = !last || last.id === s.id;
    $("caption").textContent = s.number === 0 ? T("Clean card (no shots yet)") : DVS.captionText(s, series);
    $("result").textContent = s.number === 0 ? "" : DVS.seriesText(s, series);
    $("offset").textContent = offsetText(s);
    $("remark").textContent = s.number > 0 && s.meta && s.meta.remark ? T("Note: {note}", { note: s.meta.remark }) : "";
    updateLeafing();
  }

  // where the group sits on the bull (no scope clicks: those belong to the shooter's scope)
  function offsetText(s) {
    const m = s.number > 0 && s.meta;
    if (!m || !m.offset_mm) return "";
    const [right, up] = m.offset_mm;
    return (up >= 0 ? T("Group centre {up} mm high", { up: Math.abs(up).toFixed(0) })
                         : T("Group centre {up} mm low", { up: Math.abs(up).toFixed(0) })) + ", " +
           (right >= 0 ? T("{right} mm right of the bull.", { right: Math.abs(right).toFixed(0) })
                        : T("{right} mm left of the bull.", { right: Math.abs(right).toFixed(0) }));
  }

  function cardInfo(lane) {
    const parts = [];
    const sh = lane.shooter;          // who shoots on this lane today
    if (sh) parts.push([sh.name, sh.firearm, sh.optic].filter(Boolean).join(", "));
    if (lane.target_name) parts.push(lane.target_name);
    else if (lane.card && lane.card.width_mm) parts.push(T("Card {w} × {h} cm", { w: lane.card.width_mm / 10, h: lane.card.height_mm / 10 }));
    if (lane.calibre || lane.hole_mm) parts.push(lane.calibre || `${lane.hole_mm} mm`);
    if (lane.distance_m) parts.push(`${lane.distance_m} m`);
    return parts.join(" · ");
  }

  async function check() {
    let lane;
    try {
      const r = await fetch(`/api/lanes/${laneId}`, { cache: "no-store" });
      if (!r.ok) throw new Error();
      lane = await r.json();
    } catch {
      $("live").className = "pill bad";
      $("live").textContent = T("no connection");
      return;
    }
    $("live").className = "pill ok";
    $("live").textContent = lane.busy ? T("taking photo…") : T("watching");
    $("card-info").textContent = cardInfo(lane);
    $("match-banner").hidden = !lane.match;
    $("match-banner").textContent = DVS.matchText(lane.match);
    $("match-banner").classList.toggle("shooting", !!lane.match && lane.match.state === "shooting");

    // only redraw when something changed: a new card, a new series, or edited holes
    const state = JSON.stringify([lane.card_id, lane.series.map((s) => [s.id, s.annotated_path, sig(s)])]);
    if (state === lastState) return;
    const newCard = !lastState || JSON.parse(lastState)[0] !== lane.card_id;
    lastState = state;
    series = lane.series;
    if (!series.length) {
      shown = null;
      $("photo").hidden = true;
      $("btn-marks").hidden = $("btn-latest").hidden = true;
      $("caption").textContent = T("No card on this lane yet.");
      $("result").textContent = $("offset").textContent = $("remark").textContent = "";
      updateLeafing();
      return;
    }
    if (newCard) following = true;
    const again = shown && series.find((s) => s.id === shown.id);
    showSeries(following || !again ? series[series.length - 1] : again);
  }

  $("btn-marks").addEventListener("click", () => {
    hideMarks = !hideMarks;
    if (shown) showSeries(shown);
  });
  $("btn-latest").addEventListener("click", () => {
    following = true;
    showSeries(series[series.length - 1]);
  });

  const updateLeafing = DVS.setupLeafing({          // before setupZoom: a swipe must not enlarge the photo
    list: () => series, shown: () => shown,
    pick: (s) => { following = s.id === series[series.length - 1].id; showSeries(s); },
  });
  DVS.setupZoom();
  DVS.setupQr();
  DVS.keepScreenOn();
  check();
  setInterval(() => { if (document.visibilityState === "visible") check(); }, EVERY);
  document.addEventListener("visibilitychange", () => { if (document.visibilityState === "visible") check(); });
})();
