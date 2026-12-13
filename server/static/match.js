// Match mode (#52): the results table, on the range officer's page and on the results page.
window.MATCH = (() => {
  const el = (tag, cls, text) => Object.assign(document.createElement(tag), cls ? { className: cls } : {},
                                               text !== undefined ? { textContent: text } : {});

  // a series of one lane: the score (with the Xs), or the number of holes on a card without a score;
  // '–' when the camera gave no photo, empty while the series is still being shot
  function cell(s, scored) {
    if (!s) return ["", ""];
    if (s.missed) return ["–", "missed"];
    if (scored) return [s.score === null ? "" : String(s.score) + (s.x_count ? ` (${s.x_count}x)` : ""), ""];
    return [String(s.holes), ""];
  }

  // the table: rank, lane, shooter, a column per series, the total and the Xs
  function table(status) {
    const t = el("table", "results");
    const head = t.createTHead().insertRow();
    const numbers = Array.from({ length: status.series }, (_, i) => i + 1);
    const scored = status.results.some((r) => r.score !== null);
    for (const [text, cls] of [["#", ""], [T("Lane"), ""], [T("Shooter"), ""],
                               ...numbers.map((n) => [T("S{n}", { n }), "num"]),
                               [scored ? T("Total") : T("Holes"), "num"], ...(scored ? [["X", "num"]] : [])]) {
      head.appendChild(el("th", cls, text));
    }
    const body = t.createTBody();
    for (const r of status.results) {
      const row = body.insertRow();
      row.appendChild(el("td", "rank", r.rank ? String(r.rank) : ""));
      row.appendChild(el("td", "", r.lane));
      row.appendChild(el("td", "", r.shooter || "–"));
      for (const n of numbers) {
        const [text, cls] = cell(r.series[String(n)], scored);
        row.appendChild(el("td", "num " + cls, text));
      }
      row.appendChild(el("td", "num total", scored ? (r.score === null ? "" : String(r.score)) : String(r.holes)));
      if (scored) row.appendChild(el("td", "num", r.x_count ? String(r.x_count) : ""));
    }
    return t;
  }

  // one line about where the match is
  function state(status) {
    if (status.state === "ended") return T("Ended at {time}", { time: status.ended.slice(11, 16) });
    if (status.working === "photos") return T("Taking the photos…");
    if (status.working === "cards") return T("Taking the clean cards…");
    if (status.state === "shooting") return T("Series {n}: shooting", { n: status.series });
    if (!status.series) return T("Ready for the first series");
    return T("Series {n} done", { n: status.series });
  }

  return { table, state };
})();
