// Match mode (#52): the results table, on the range officer's page and on the results page.
window.MATCH = (() => {
  const el = (tag, cls, text) => Object.assign(document.createElement(tag), cls ? { className: cls } : {},
                                               text !== undefined ? { textContent: text } : {});

  // a series of one lane: the score (with the Xs), or the number of holes on a card without a score;
  // '–' when the camera gave no photo, empty while the series is still being shot
  function cell(s, scored) {
    if (!s) return ["", ""];
    if (s.missed) return ["–", "missed"];
    const flag = (s.review === "open" ? " ⚑" : "") + (s.count_off ? " ⚠" : "");  // review asked; holes ≠ shots
    if (scored) {
      const score = s.score === null ? (s.holes === 0 ? "0" : "") : String(s.score) + (s.x_count ? ` (${s.x_count}x)` : "");
      return [score + flag, flag ? "flagged" : ""];
    }
    return [String(s.holes) + flag, flag ? "flagged" : ""];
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
    // what the signs in the cells mean, only when one of them is in the table
    const cells = status.results.flatMap((r) => Object.values(r.series));
    const notes = [];
    if (cells.some((s) => s.review === "open")) notes.push(T("⚑ the shooter asked for a review"));
    if (cells.some((s) => s.count_off)) notes.push(T("⚠ more or fewer holes than the {n} shots", { n: status.shots }));
    if (cells.some((s) => s.missed)) notes.push(T("– no photo (camera not reachable)"));
    if (!notes.length) return t;
    const box = el("div");
    box.append(t, el("p", "muted small legend", notes.join(" · ")));
    return box;
  }

  // one line about where the match is
  function state(status) {
    if (status.state === "ended") return T("Ended at {time}", { time: status.ended.slice(11, 16) });
    if (status.working === "photos") return T("Taking the photos…");
    if (status.working === "cards") return T("Taking the clean cards…");
    const of = status.planned_series ? " " + T("of {total}", { total: status.planned_series }) : "";
    const shots = status.shots ? " · " + T("{n} shots", { n: status.shots }) : "";
    if (status.state === "shooting") return T("Series {n}: shooting", { n: status.series + of }) + shots;
    if (!status.series) return T("Ready for the first series") + shots;
    return T("Series {n} done", { n: status.series + of }) + shots;
  }

  // the reviews the shooters asked for, for the range officer: open ones with their buttons
  function reviews(status, decide) {
    const list = el("div", "reviews");
    for (const r of status.reviews) {
      const item = el("div", "review " + r.state);
      item.appendChild(el("p", "review-head", [r.lane, T("Series {n}", { n: r.series }), r.shooter].filter(Boolean).join(" · ")));
      item.appendChild(el("p", "", r.reason || "–"));
      if (r.state === "open") {
        const row = el("div", "row");
        const look = el("a", "button", T("Look / edit holes"));
        look.href = `/lane/${r.lane_id}?series=${r.series_id}`;
        look.target = "_blank";
        const yes = el("button", "primary", T("Accept"));
        const no = el("button", "", T("Reject"));
        yes.type = no.type = "button";
        yes.addEventListener("click", () => decide(r.series_id, "accepted"));
        no.addEventListener("click", () => decide(r.series_id, "rejected"));
        row.append(look, yes, no);
        item.appendChild(row);
      } else {
        item.appendChild(el("p", "muted small", r.state === "accepted" ? T("Accepted") : T("Rejected")));
      }
      list.appendChild(item);
    }
    return list;
  }

  return { table, state, reviews };
})();
