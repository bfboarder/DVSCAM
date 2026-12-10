// Own card types (/cards, admin): the lists, the form with a drawing to scale, and sharing as a file.
(() => {
  const $ = (id) => document.getElementById(id);
  const RINGS = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1];
  let cards = { own: [], standard: [] };
  let editing = null;                 // id of the own card in the form, null = a new one
  let start = "";                     // the form as it was opened, to ask before throwing changes away

  // a comma is fine as decimal sign; NaN for anything that is not a number, null for empty
  const num = (text) => {
    const t = String(text).trim().replace(",", ".");
    return t === "" ? null : Number(t);
  };
  const show = (v) => (v === null || v === undefined ? "" : String(v));
  const cm = (mm) => String(Math.round(mm) / 10);

  async function api(url, options) {
    const r = await fetch(url, options);
    if (r.status === 401) { location.href = "/admin/login?next=/cards"; throw new Error("PIN"); }
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(data.error || `Error ${r.status}`), { fields: data.fields });
    return data;
  }

  function say(lines, bad) {
    const box = $("msg");
    box.textContent = [].concat(lines).filter(Boolean).join("\n");
    box.hidden = !box.textContent;
    box.classList.toggle("bad", !!bad);
    if (!box.hidden) box.scrollIntoView({ block: "nearest" });
  }

  // ---- lists ---------------------------------------------------------------------------------------
  function button(text, onClick) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = text;
    b.addEventListener("click", onClick);
    return b;
  }
  function row(card, own) {
    const li = document.createElement("li");
    const text = document.createElement("div");
    const name = document.createElement("strong");
    name.textContent = card.name;
    const info = document.createElement("span");
    info.className = "muted small";
    const std = card.replaces && cards.standard.find((c) => c.id === card.replaces);
    info.textContent = [`${cm(card.card[0])} × ${cm(card.card[1])} cm`,
      card.visuals > 1 ? T("{n} bulls", { n: card.visuals }) : "",
      own && card.lanes ? T("in use on {lanes}", { lanes: card.lanes }) : "",
      std ? T("instead of {name}", { name: std.name }) : "",
      card.replaced ? T("replaced by an own card") : "",
    ].filter(Boolean).join(" · ");
    text.append(name, info);
    const tools = document.createElement("div");
    tools.className = "card-tools";
    if (own) {
      tools.append(button(T("Change"), () => openForm(card, card.id)));
      const a = document.createElement("a");
      a.className = "button";
      a.href = `/cards/export?id=${encodeURIComponent(card.id)}`;
      a.textContent = T("Download");
      tools.append(a, button(T("Delete"), () => remove(card)));
    }
    tools.append(button(T("Copy"), () => openForm({ ...card, name: T("{name} (copy)", { name: card.name }).slice(0, 60),
      replaces: null, recognise: true }, null)));
    li.append(text, tools);
    return li;
  }
  async function load() {
    cards = await api("/api/cards");
    $("own").replaceChildren(...cards.own.map((c) => row(c, true)));
    $("standard").replaceChildren(...cards.standard.map((c) => row(c, false)));
    $("no-own").hidden = cards.own.length > 0;
    $("btn-export").hidden = cards.own.length === 0;
    const first = $("f-replaces").options[0];
    $("f-replaces").replaceChildren(first, ...cards.standard.map((c) => new Option(c.name, c.id)));
  }
  async function remove(card) {
    if (!confirm(T("Delete \"{name}\"?", { name: card.name }))) return;
    try {
      await api(`/api/cards/${encodeURIComponent(card.id)}`, { method: "DELETE" });
      await load();
      say(T("\"{name}\" is deleted.", { name: card.name }));
    } catch (e) { say(e.message, true); }
  }

  // ---- form ----------------------------------------------------------------------------------------
  RINGS.forEach((n) => {
    const label = document.createElement("label");
    label.textContent = n;
    const input = document.createElement("input");
    input.id = `ring-${n}`;
    input.inputMode = "decimal";
    input.autocomplete = "off";
    label.append(input);
    $("rings").append(label);
  });

  function read() {
    const rings = {};
    RINGS.forEach((n) => { if ($(`ring-${n}`).value.trim()) rings[n] = $(`ring-${n}`).value; });
    return {
      name: $("f-name").value, card: [$("f-w").value, $("f-h").value], black_diameter: $("f-black").value,
      visuals: $("f-visuals").value, rings, inner_ten: $("f-inner").value, x_rule: $("f-xrule").value,
      max_score: $("f-max").value, ring_line: $("f-line").value,
      distance_m: $("form").dataset.distance || null, outside_label: $("f-outside").checked,
      recognise: $("f-recognise").checked, replaces: $("f-replaces").value || null,
    };
  }
  function openForm(card, id) {
    editing = id;
    const c = card || { card: ["", ""], visuals: 1, rings: {}, recognise: true };
    $("form-title").textContent = id ? T("Change card") : T("New card type");
    $("f-name").value = show(c.name);
    $("f-w").value = show(c.card[0]);
    $("f-h").value = show(c.card[1]);
    $("f-black").value = show(c.black_diameter);
    $("f-visuals").value = show(c.visuals || 1);
    RINGS.forEach((n) => { $(`ring-${n}`).value = show(c.rings[n]); });
    $("f-inner").value = show(c.inner_ten);
    $("f-xrule").value = c.x_rule || "touch";
    $("f-max").value = show(c.max_score);
    $("f-line").value = show(c.ring_line);
    $("f-outside").checked = !!c.outside_label;
    $("f-recognise").checked = c.recognise !== false;
    $("f-replaces").value = c.replaces || "";
    $("form").dataset.distance = show(c.distance_m);
    $("more").open = false;
    $("fill-msg").textContent = "";
    clearErrors();
    say("");
    $("lists").hidden = true;
    $("form").hidden = false;
    start = JSON.stringify(read());
    draw();
    window.scrollTo(0, 0);
    $("f-name").focus({ preventScroll: true });
  }
  function closeForm() {
    $("form").hidden = true;
    $("lists").hidden = false;
  }
  const changed = () => !$("form").hidden && JSON.stringify(read()) !== start;

  function clearError(field) {
    field.classList.remove("wrong");
    field.querySelectorAll(":scope > .field-error").forEach((e) => e.remove());
    if (!document.querySelector("#form .field.wrong")) $("form-error").textContent = "";
  }
  function clearErrors() {
    document.querySelectorAll("#form .field.wrong").forEach(clearError);
    $("form-error").textContent = "";
  }
  function showErrors(message, fields) {
    clearErrors();
    $("form-error").textContent = message;
    let first = null;
    Object.entries(fields || {}).forEach(([key, text]) => {
      const field = document.querySelector(`#form [data-field="${key}"]`);
      if (!field) { $("form-error").textContent += ` ${text}`; return; }
      field.classList.add("wrong");
      const p = document.createElement("p");
      p.className = "field-error";
      p.textContent = text;
      field.append(p);
      if ($("more").contains(field)) $("more").open = true;
      first = first || field;
    });
    if (first) first.scrollIntoView({ block: "center" });
  }

  // equal steps: from the two smallest rings that are filled in, outwards to ring 1 (or the card's edge)
  $("btn-fill").addEventListener("click", () => {
    const filled = RINGS.filter((n) => num($(`ring-${n}`).value) > 0);
    const [a, b] = filled;
    const da = a && num($(`ring-${a}`).value), db = b && num($(`ring-${b}`).value);
    if (!b || a - b !== 1 || !(db > da)) {
      $("fill-msg").textContent = T("First fill in two rings next to each other, for example the 10 and the 9.");
      return;
    }
    const size = Math.min(num($("f-w").value) || Infinity, num($("f-h").value) || Infinity);
    let last = b;
    for (let n = b - 1; n >= 1; n--) {
      const d = Math.round((da + (db - da) * (a - n)) * 100) / 100;
      const fits = d <= size;
      $(`ring-${n}`).value = fits ? d : "";
      if (fits) last = n;
    }
    $("fill-msg").textContent = T("Rings {a} to {b} are filled in. Check the outer ring with a ruler.", { a, b: last });
    draw();
  });
  $("btn-clear").addEventListener("click", () => {
    RINGS.forEach((n) => { $(`ring-${n}`).value = ""; });
    $("fill-msg").textContent = "";
    draw();
  });

  // ---- drawing to scale ----------------------------------------------------------------------------
  function bullPlaces(n, w, h) {
    if (n === 1) return [[w / 2, h / 2]];
    if (n === 5) return [[0.26, 0.24], [0.74, 0.24], [0.5, 0.5], [0.26, 0.76], [0.74, 0.76]].map(([x, y]) => [x * w, y * h]);
    const cols = Math.max(1, Math.round(Math.sqrt(n * w / h))), rows = Math.ceil(n / cols);
    return Array.from({ length: n }, (_, i) => [((i % cols) + 0.5) * w / cols, (Math.floor(i / cols) + 0.5) * h / rows]);
  }
  function draw() {
    const svg = $("preview");
    const w = num($("f-w").value), h = num($("f-h").value), black = num($("f-black").value);
    svg.replaceChildren();
    if (!(w >= 50 && h >= 50 && w <= 1500 && h <= 1500)) {
      svg.setAttribute("viewBox", "0 0 100 40");
      $("preview-text").textContent = T("Fill in the card size to see the drawing.");
      return;
    }
    const add = (tag, attrs, text) => {
      const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
      Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
      if (text !== undefined) el.textContent = text;
      svg.append(el);
      return el;
    };
    const line = Math.max(w, h) / 400;
    svg.setAttribute("viewBox", `${-line} ${-line} ${w + 2 * line} ${h + 2 * line}`);
    add("rect", { x: 0, y: 0, width: w, height: h, class: "paper", "stroke-width": line });
    const clip = add("clipPath", { id: "paper-edge" });
    clip.append(add("rect", { x: 0, y: 0, width: w, height: h }));
    const visuals = Math.min(20, Math.max(1, Math.round(num($("f-visuals").value) || 1)));
    const rings = RINGS.map((n) => [n, num($(`ring-${n}`).value)]).filter(([, d]) => d > 0 && d < 4000);
    const inner = num($("f-inner").value);
    const inside = { "clip-path": "url(#paper-edge)" };
    bullPlaces(visuals, w, h).forEach(([x, y]) => {
      if (black > 0 && black < 4000) add("circle", { cx: x, cy: y, r: black / 2, class: "black", ...inside });
      const tone = (d) => (d <= black + 0.01 ? "on-black" : "on-paper");
      rings.forEach(([n, d], i) => {
        add("circle", { cx: x, cy: y, r: d / 2, class: `ring ${tone(d)}`, "stroke-width": line, ...inside });
        const smaller = i ? rings[i - 1][1] : 0;
        const band = (d - smaller) / 2;
        const size = Math.min(band * 0.7, Math.max(w, h) / 22);
        if (i === 0 || band <= 0 || size < Math.max(w, h) / 90) return;      // no room for a number
        const r = smaller / 2 + band / 2;
        add("text", { x: x + r, y, "font-size": size, class: `num ${tone(2 * r)}`, ...inside }, n);
        add("text", { x: x - r, y, "font-size": size, class: `num ${tone(2 * r)}`, ...inside }, n);
      });
      if (inner > 0 && inner < 4000) add("circle", { cx: x, cy: y, r: inner / 2, class: `ring ${tone(inner)}`, "stroke-width": line, "stroke-dasharray": line * 3 });
    });
    $("preview-text").textContent = T("To scale, {w} × {h} cm. Does it look like the real card?", { w: cm(w), h: cm(h) }) +
      (visuals > 1 ? " " + T("The bulls may be in other places on the real card.") : "");
  }
  $("form").addEventListener("input", (ev) => {
    // a field that is being corrected is no longer red (the height belongs to the width's message)
    const field = ev.target.id === "f-h" ? document.querySelector('[data-field="card"]') : ev.target.closest(".field");
    if (field) clearError(field);
    draw();
  });

  // ---- buttons -------------------------------------------------------------------------------------
  $("btn-new").addEventListener("click", () => openForm(null, null));
  $("btn-cancel").addEventListener("click", () => {
    if (!changed() || confirm(T("Throw away the changes?"))) closeForm();
  });
  window.addEventListener("beforeunload", (ev) => { if (changed()) ev.preventDefault(); });
  $("form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    $("btn-save").disabled = true;
    try {
      const card = read();
      const r = await api(editing ? `/api/cards/${encodeURIComponent(editing)}` : "/api/cards", {
        method: editing ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(card) });
      closeForm();
      await load();
      say([T("\"{name}\" is saved. Shooters can choose it now.", { name: card.name.trim() }), ...r.notes]);
    } catch (e) {
      if ($("form").hidden) say(e.message, true);
      else showErrors(e.message, e.fields);
    } finally { $("btn-save").disabled = false; }
  });

  $("btn-import").addEventListener("click", () => $("file").click());
  $("file").addEventListener("change", async () => {
    const file = $("file").files[0];
    $("file").value = "";                                  // the same file can be chosen again
    if (!file) return;
    try {
      const r = await api("/api/cards/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: file });
      await load();
      say([
        r.added.length ? T("Added: {names}.", { names: r.added.join(", ") }) : T("No cards added."),
        r.same.length ? T("Already here: {names}.", { names: r.same.join(", ") }) : "",
        ...r.wrong.map((x) => T("Not added: {name}. {error}", x)),
      ], !r.added.length && r.wrong.length);
    } catch (e) { say(e.message, true); }
  });

  load().then(() => {
    if (cards.messages.length) say([T("Some own cards could not be read and are not used:"), ...cards.messages], true);
  }).catch((e) => say(e.message, true));
})();
