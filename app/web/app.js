/* Twiggy + Genie plain vanilla JS frontend (Chef Genie Edition).
 * SECURITY: Always render untrusted server/dataset text with textContent — NEVER innerHTML.
 * NO fake food images — dish hover/tap shows only real dataset fields.
 */
(() => {
  "use strict";

  const EVAL_TOKEN_KEY = "twiggy_eval_token";
  const THEME_KEY = "twiggy_theme";
  const TRACKED_ALLERGENS = ["peanut", "dairy", "gluten", "egg", "shellfish", "soy", "tree_nut"];

  const state = {
    profile: null,
    sessionId: null,
    evalToken: null,
    orderStream: null,
    lastCartCount: 0,
    showTrace: false,
    dishMeta: new Map(),
    chef: null,
    authChef: null,
    pendingCartAction: null,
    voice: null,
    chatAbortCtrl: null,
    nextTurnInterrupted: false,
    nextTurnGen: null,
    quickAllergens: new Set(),
    signupAllergens: new Set(),
    exploreLoaded: false,
  };

  try {
    state.evalToken = sessionStorage.getItem(EVAL_TOKEN_KEY) || null;
  } catch (_e) {
    state.evalToken = null;
  }

  function applyTheme(theme) {
    const next = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    const btn = el("theme-toggle-btn");
    if (btn) {
      btn.textContent = next === "dark" ? "Light" : "Dark";
      btn.setAttribute("aria-pressed", String(next === "dark"));
    }
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch (_e) {
      // ignore storage errors
    }
  }

  function setEvalToken(token) {
    state.evalToken = token || null;
    try {
      if (state.evalToken) sessionStorage.setItem(EVAL_TOKEN_KEY, state.evalToken);
      else sessionStorage.removeItem(EVAL_TOKEN_KEY);
    } catch (_e) {
      // memory fallback only
    }
  }

  function authHeaders(extra = {}) {
    const h = { ...extra };
    if (state.evalToken) h.Authorization = `Bearer ${state.evalToken}`;
    return h;
  }

  const BLOCKED_ERROR_CODES = new Set([
    "ALLERGEN_BLOCKED",
    "DIET_BLOCKED",
    "RESTAURANT_CLOSED",
    "UNKNOWN_ALLERGEN",
    "MISSING_ALLERGENS",
    "OTHER_RESTAURANT_IN_CART",
  ]);

  const ORDER_QUOTES = [
    {
      tag: "Allergy Mode",
      text: "Khane mein hai restriction? This app gives no friction — use our allergy mode to filter out unsafe dishes automatically.",
    },
    {
      tag: "Voice Ordering",
      text: "Haath busy hain? Tap Mic (en-IN / hi-IN) — just speak your craving, Chef Genie listens and writes it down.",
    },
    {
      tag: "Safe Confirm",
      text: "Koi surprise order nahi: Chef Genie always reads back your slip and waits for your explicit 'yes' before placing.",
    },
    {
      tag: "Taste Memory",
      text: "Pehle order kiya tha & gave it 3★+? Check My Orders — Genie remembers what's worth doing again.",
    },
    {
      tag: "Hinglish Ready",
      text: "Bina peanut, jain, 300 ke andar? Seedha Hinglish mein bolo — safety rules run in code, not just the prompt.",
    },
    {
      tag: "High-Value Gate",
      text: "Bill ₹2,000 ke upar? Chef Genie double-checks with you a second time before ringing the kitchen bell.",
    },
  ];
  let quoteIdx = 0;
  let quoteTimer = null;

  function renderBorderPizzas() {
    const host = el("border-pizzas");
    if (!host) return;
    clear(host);
    const SVG_NS = "http://www.w3.org/2000/svg";
    const mkSvg = (tag, attrs = {}, parent = null) => {
      const n = document.createElementNS(SVG_NS, tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
      if (parent) parent.appendChild(n);
      return n;
    };
    const spots = [
      "pz-tl",
      "pz-tr is-reverse",
      "pz-ml is-reverse",
      "pz-mr",
      "pz-bl",
      "pz-br is-reverse",
    ];
    for (const cls of spots) {
      const isRight = cls.includes("-tr") || cls.includes("-mr") || cls.includes("-br");
      const pair = mk("div", `pizza-waiter-pair ${cls.split(" ")[0]}`);

      // Mini cute waiter holding a brass tray next to the rotating pizza
      const wSvg = mkSvg("svg", { viewBox: "0 0 60 72", class: `mini-waiter${isRight ? " is-right" : ""}` });
      // Tiny chef toque hat
      mkSvg("path", { d: "M19 20 C14 18, 15 9, 22 9 C24 4, 36 4, 38 9 C45 9, 46 18, 41 20 Z", fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2.1, "stroke-linejoin": "round" }, wSvg);
      mkSvg("rect", { x: 19, y: 18, width: 22, height: 5, rx: 2, fill: "#F2EBE1", stroke: "#1C1613", "stroke-width": 1.8 }, wSvg);
      // Cute warm face + smile
      mkSvg("circle", { cx: 30, cy: 31, r: 10.5, fill: "#ECC09D", stroke: "#1C1613", "stroke-width": 2.1 }, wSvg);
      mkSvg("circle", { cx: 26.5, cy: 30, r: 1.4, fill: "#1C1613" }, wSvg);
      mkSvg("circle", { cx: 33.5, cy: 30, r: 1.4, fill: "#1C1613" }, wSvg);
      mkSvg("path", { d: "M26.5 34.5 Q30 37.5 33.5 34.5", fill: "none", stroke: "#1C1613", "stroke-width": 1.5, "stroke-linecap": "round" }, wSvg);
      // Tailored vest + bow tie
      mkSvg("path", { d: "M19 42 H41 L43 62 H17 Z", fill: "#2A231F", stroke: "#1C1613", "stroke-width": 2, "stroke-linejoin": "round" }, wSvg);
      mkSvg("polygon", { points: "26,42 30,45 34,42 30,49", fill: "#FFFDF9" }, wSvg);
      mkSvg("path", { d: "M25 43 L30 45 L35 43 L35 47 L30 45 L25 47 Z", fill: "#E6511E" }, wSvg);
      // Feet
      mkSvg("ellipse", { cx: 24, cy: 65, rx: 5, ry: 3, fill: "#1C1613" }, wSvg);
      mkSvg("ellipse", { cx: 36, cy: 65, rx: 5, ry: 3, fill: "#1C1613" }, wSvg);

      // Serving arm + brass tray pointing toward the pizza
      const armX = isRight ? 10 : 50;
      mkSvg("line", { x1: isRight ? 19 : 41, y1: 48, x2: armX, y2: 42, stroke: "#1C1613", "stroke-width": 4.2, "stroke-linecap": "round" }, wSvg);
      mkSvg("line", { x1: armX - 7, y1: 41, x2: armX + 7, y2: 41, stroke: "#D99216", "stroke-width": 3, "stroke-linecap": "round" }, wSvg);

      const svg = mkSvg("svg", { viewBox: "0 0 120 120", class: `border-pizza${cls.includes("is-reverse") ? " is-reverse" : ""}` });
      mkSvg("circle", { cx: 60, cy: 60, r: 54, fill: "#D99216", stroke: "#1C1613", "stroke-width": 3.4 }, svg);
      mkSvg("circle", { cx: 60, cy: 60, r: 44, fill: "#E6511E", stroke: "#1C1613", "stroke-width": 2.2 }, svg);
      mkSvg("circle", { cx: 60, cy: 60, r: 38, fill: "#FBE5B0" }, svg);
      for (const angle of [0, 60, 120]) {
        const rad = (angle * Math.PI) / 180;
        const dx = Math.cos(rad) * 44;
        const dy = Math.sin(rad) * 44;
        mkSvg("line", { x1: 60 - dx, y1: 60 - dy, x2: 60 + dx, y2: 60 + dy, stroke: "#1C1613", "stroke-width": 1.8, opacity: 0.4 }, svg);
      }
      for (const [cx, cy, r, fill] of [
        [44, 42, 6.8, "#C43F12"],
        [76, 44, 6.4, "#C43F12"],
        [60, 32, 5.6, "#C43F12"],
        [42, 72, 6.2, "#C43F12"],
        [76, 74, 6.6, "#C43F12"],
        [60, 86, 5.4, "#C43F12"],
      ]) {
        mkSvg("circle", { cx, cy, r, fill, stroke: "#1C1613", "stroke-width": 1.4 }, svg);
      }
      for (const [x, y, rot] of [[58, 56, -24], [34, 58, 30], [82, 58, -12], [62, 70, 40]]) {
        mkSvg("ellipse", { cx: x, cy: y, rx: 5.2, ry: 2.6, fill: "#1B6B45", transform: `rotate(${rot} ${x} ${y})` }, svg);
      }
      for (const [x, y] of [[50, 48], [72, 64], [52, 76]]) {
        mkSvg("circle", { cx: x, cy: y, r: 2.3, fill: "none", stroke: "#1C1613", "stroke-width": 1.8 }, svg);
      }

      // Original crunchy nacho platter + salsa cup right next to the rotating pizza
      const nSvg = mkSvg("svg", { viewBox: "0 0 68 58", class: `border-nachos${isRight ? " is-alt" : ""}` });
      // Back left tortilla chip
      mkSvg("polygon", { points: "6,40 24,10 38,40", fill: "#F6B93B", stroke: "#1C1613", "stroke-width": 2.2, "stroke-linejoin": "round" }, nSvg);
      // Back right tortilla chip
      mkSvg("polygon", { points: "24,38 44,6 60,38", fill: "#E5A024", stroke: "#1C1613", "stroke-width": 2.2, "stroke-linejoin": "round" }, nSvg);
      // Front hero tortilla chip
      mkSvg("polygon", { points: "16,48 34,16 52,48", fill: "#FFD15C", stroke: "#1C1613", "stroke-width": 2.3, "stroke-linejoin": "round" }, nSvg);
      // Melted cheese drizzle + toasted spots
      mkSvg("path", { d: "M27 29 Q34 36 41 29 Q39 39 34 34 Q29 40 27 29 Z", fill: "#FF8C1A", stroke: "#C45B00", "stroke-width": 1.1 }, nSvg);
      mkSvg("circle", { cx: 28, cy: 40, r: 1.5, fill: "#B87514" }, nSvg);
      mkSvg("circle", { cx: 40, cy: 41, r: 1.3, fill: "#B87514" }, nSvg);
      // Jalapeno ring
      mkSvg("circle", { cx: 34, cy: 25, r: 2.6, fill: "#1B6B45", stroke: "#36E29C", "stroke-width": 1.2 }, nSvg);
      // Mini salsa dip cup
      mkSvg("path", { d: "M46,38 H63 L60,52 H49 Z", fill: "#E8324F", stroke: "#1C1613", "stroke-width": 1.9, "stroke-linejoin": "round" }, nSvg);
      mkSvg("ellipse", { cx: 54.5, cy: 38, rx: 8.5, ry: 3, fill: "#FF5C28", stroke: "#1C1613", "stroke-width": 1.6 }, nSvg);

      if (isRight) {
        pair.appendChild(nSvg);
        pair.appendChild(svg);
        pair.appendChild(wSvg);
      } else {
        pair.appendChild(wSvg);
        pair.appendChild(svg);
        pair.appendChild(nSvg);
      }
      host.appendChild(pair);
    }
  }

  function showQuoteAt(index, fade = false) {
    const tagEl = el("quote-tag");
    const txtEl = el("quote-text");
    if (!tagEl || !txtEl) return;
    const q = ORDER_QUOTES[index % ORDER_QUOTES.length];
    if (!fade) {
      tagEl.textContent = q.tag;
      txtEl.textContent = q.text;
      return;
    }
    txtEl.classList.add("is-fading");
    setTimeout(() => {
      tagEl.textContent = q.tag;
      txtEl.textContent = q.text;
      txtEl.classList.remove("is-fading");
    }, 180);
  }

  function showOrderQuotes() {
    const banner = el("order-quotes-banner");
    if (!banner) return;
    banner.classList.remove("hidden");
    showQuoteAt(quoteIdx, false);
    if (quoteTimer) clearInterval(quoteTimer);
    quoteTimer = setInterval(() => {
      quoteIdx = (quoteIdx + 1) % ORDER_QUOTES.length;
      showQuoteAt(quoteIdx, true);
    }, 4800);
  }

  function hideOrderQuotes() {
    const banner = el("order-quotes-banner");
    if (banner) banner.classList.add("hidden");
    if (quoteTimer) {
      clearInterval(quoteTimer);
      quoteTimer = null;
    }
  }

  const QUICK_PROMPTS = [
    "kuch sasta khilao",
    "spicy veg under ₹300 in 30 min",
    "no peanuts, light dinner",
    "make it two",
  ];

  const el = (id) => document.getElementById(id);
  const mk = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  };
  const clear = (node) => {
    while (node.firstChild) node.removeChild(node.firstChild);
  };

  /* ================= Real-data-only dish hover/tap tooltip ================= */
  const tipBox = el("dish-tooltip");
  const tipName = el("dt-name");
  const tipPrice = el("dt-price");
  const tipBadges = el("dt-badges");
  const tipAllergens = el("dt-allergens");
  let activeTipTarget = null;

  function formatVegLabel(vegType) {
    if (vegType === "veg") return "Veg";
    if (vegType === "egg") return "Egg";
    if (vegType === "nonveg") return "Non-veg";
    return vegType ? String(vegType) : "Unknown diet";
  }

  function showDishTooltip(target, dish) {
    if (!tipBox || !dish) return;
    tipName.textContent = dish.name || dish.dish_id || "Dish";
    const priceVal = dish.price ?? dish.unit_price;
    tipPrice.textContent = priceVal !== undefined && priceVal !== null ? `₹${priceVal}` : "";
    clear(tipBadges);

    const vegClass = dish.veg_type === "veg" ? "dt-badge is-veg" : dish.veg_type === "egg" ? "dt-badge is-egg" : "dt-badge is-nonveg";
    tipBadges.appendChild(mk("span", vegClass, formatVegLabel(dish.veg_type)));
    if (dish.jain_friendly) {
      tipBadges.appendChild(mk("span", "dt-badge is-veg", "Jain"));
    }
    if (dish.spice_level !== undefined && dish.spice_level !== null) {
      tipBadges.appendChild(mk("span", "dt-badge", `Spice ${dish.spice_level}/5`));
    }
    if (dish.allergens === null || dish.allergens === undefined) {
      tipAllergens.textContent = "Allergens: unknown (blocked by safety rules)";
    } else if (dish.allergens.length === 0) {
      tipAllergens.textContent = "Allergens: none listed";
    } else {
      tipAllergens.textContent = `Allergens: ${dish.allergens.join(", ")}`;
    }

    activeTipTarget = target;
    tipBox.classList.remove("hidden");
    const rect = target.getBoundingClientRect();
    const top = Math.max(10, rect.top - tipBox.offsetHeight - 8);
    const left = Math.min(Math.max(10, rect.left), window.innerWidth - tipBox.offsetWidth - 12);
    tipBox.style.top = `${top}px`;
    tipBox.style.left = `${left}px`;
  }

  function hideDishTooltip() {
    activeTipTarget = null;
    if (tipBox) tipBox.classList.add("hidden");
  }

  function bindDishDataHover(node, dishOrId) {
    const getDish = () => {
      if (typeof dishOrId === "string") return state.dishMeta.get(dishOrId) || null;
      return dishOrId;
    };
    node.addEventListener("pointerenter", () => {
      const d = getDish();
      if (d) showDishTooltip(node, d);
    });
    node.addEventListener("pointerleave", hideDishTooltip);
    node.addEventListener("click", (ev) => {
      const d = getDish();
      if (!d) return;
      if (activeTipTarget === node) {
        hideDishTooltip();
      } else {
        ev.stopPropagation();
        showDishTooltip(node, d);
      }
    });
  }

  function recordDishMeta(dishes) {
    if (!Array.isArray(dishes)) return;
    for (const d of dishes) {
      const id = d && (d.dish_id || d.id);
      if (id) state.dishMeta.set(String(id), { ...d, dish_id: String(id) });
    }
  }

  document.addEventListener("click", (ev) => {
    if (activeTipTarget && !activeTipTarget.contains(ev.target)) {
      hideDishTooltip();
    }
  });

  function initSpotlight() {
    document.addEventListener("pointermove", (ev) => {
      document.documentElement.style.setProperty("--cursor-x", `${ev.clientX}px`);
      document.documentElement.style.setProperty("--cursor-y", `${ev.clientY}px`);
      const spot = ev.target && ev.target.closest ? ev.target.closest(".spotlight-card") : null;
      if (spot) {
        const r = spot.getBoundingClientRect();
        spot.style.setProperty("--mx", `${ev.clientX - r.left}px`);
        spot.style.setProperty("--my", `${ev.clientY - r.top}px`);
      }
    });
  }

  function renderQuickPrompts() {
    const qp = el("quick-prompts");
    if (!qp) return;
    clear(qp);
    const city = (state.profile && state.profile.city) || "Bengaluru";
    const budget = (state.profile && state.profile.default_budget) || 500;
    const prompts = [
      `veg meal under ₹${budget} in ${city}`,
      "allergen-safe options for me",
      "spicy veg under ₹300 in 30 min",
      "kuch sasta khilao",
      "make it two",
    ];
    for (const text of prompts) {
      const chip = mk("button", "prompt-chip", text);
      chip.type = "button";
      chip.addEventListener("click", () => {
        el("chat-input").value = text;
        el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
      });
      qp.appendChild(chip);
    }
  }

  function renderQuickAllergenChips() {
    const box = el("quick-allergen-chips");
    if (!box) return;
    clear(box);
    for (const name of TRACKED_ALLERGENS) {
      const label = name.replace("_", " ");
      const chip = mk("button", `allergen-chip${state.quickAllergens.has(name) ? " is-selected" : ""}`, label);
      chip.type = "button";
      chip.setAttribute("aria-pressed", String(state.quickAllergens.has(name)));
      chip.addEventListener("click", () => {
        if (state.quickAllergens.has(name)) state.quickAllergens.delete(name);
        else state.quickAllergens.add(name);
        chip.classList.toggle("is-selected", state.quickAllergens.has(name));
        chip.setAttribute("aria-pressed", String(state.quickAllergens.has(name)));
      });
      box.appendChild(chip);
    }
  }

  function addSafetyBadge(bar, kind, text) {
    if (!bar) return;
    bar.classList.remove("hidden");
    const existing = bar.querySelector(`[data-badge="${kind}"]`);
    if (existing) {
      existing.textContent = text;
      return;
    }
    const badge = mk("span", `safety-badge is-${kind}`, text);
    badge.setAttribute("data-badge", kind);
    bar.appendChild(badge);
  }

  function renderRateLimitCard(container, retrySeconds, messageText) {
    const card = mk("div", "rate-limit-card");
    const label = mk("span", "", `Rate limit hit (429) — retry available in ${retrySeconds}s`);
    const retryBtn = mk("button", "primary-btn", "Retry");
    retryBtn.type = "button";
    retryBtn.disabled = retrySeconds > 0;
    card.appendChild(label);
    card.appendChild(retryBtn);
    container.appendChild(card);

    let remaining = retrySeconds;
    const timer = setInterval(() => {
      remaining -= 1;
      if (remaining <= 0) {
        clearInterval(timer);
        label.textContent = "Ready to retry your request.";
        retryBtn.disabled = false;
      } else {
        label.textContent = `Rate limit hit (429) — retry available in ${remaining}s`;
      }
    }, 1000);

    retryBtn.addEventListener("click", () => {
      clearInterval(timer);
      card.remove();
      el("chat-input").value = messageText;
      el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
    });
  }

  function createSteamSvg() {
    const wrap = mk("div", "steam-wrap");
    wrap.setAttribute("aria-hidden", "true");
    const SVG_NS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 36 26");
    svg.setAttribute("class", "steam-svg");
    const paths = [
      ["w1", "M10 22 C8 16, 13 13, 10 6"],
      ["w2", "M18 23 C16 15, 22 12, 18 4"],
      ["w3", "M26 22 C24 16, 29 13, 26 7"],
    ];
    for (const [cls, d] of paths) {
      const p = document.createElementNS(SVG_NS, "path");
      p.setAttribute("class", `steam-wisp ${cls}`);
      p.setAttribute("d", d);
      svg.appendChild(p);
    }
    wrap.appendChild(svg);
    return wrap;
  }

  /* ================= Safe Markdown Renderer (ZERO innerHTML) ================= */
  function appendInlineSafe(parent, text) {
    const pattern = /(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g;
    let last = 0;
    let match;
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > last) {
        parent.appendChild(document.createTextNode(text.slice(last, match.index)));
      }
      const tok = match[0];
      if (tok.startsWith("**") && tok.endsWith("**")) {
        parent.appendChild(mk("strong", "", tok.slice(2, -2)));
      } else if (tok.startsWith("`") && tok.endsWith("`")) {
        const codeText = tok.slice(1, -1);
        const isDishId = /^D\d{4}$/.test(codeText);
        const codeEl = mk("code", isDishId ? "code-pill dish-code-pill" : "code-pill", codeText);
        if (isDishId) {
          codeEl.tabIndex = 0;
          bindDishDataHover(codeEl, codeText);
        }
        parent.appendChild(codeEl);
      } else if (tok.startsWith("*") && tok.endsWith("*")) {
        parent.appendChild(mk("em", "", tok.slice(1, -1)));
      }
      last = pattern.lastIndex;
    }
    if (last < text.length) {
      parent.appendChild(document.createTextNode(text.slice(last)));
    }
  }

  function renderSafeMarkdown(container, rawText) {
    clear(container);
    const text = String(rawText || "");
    if (!text.trim()) return;
    container.className = "md-body";
    const lines = text.split("\n");
    let listEl = null;

    for (const rawLine of lines) {
      const line = rawLine.trim();
      if (!line) {
        listEl = null;
        continue;
      }
      if (/^[*_]*\(?\s*Note:/i.test(line)) {
        listEl = null;
        const cleanNote = line.replace(/^[*_\s(]+|[*_\s)]+$/g, "");
        container.appendChild(mk("div", "md-note", cleanNote));
        continue;
      }
      if (/^[-*•]\s+/.test(line)) {
        const content = line.replace(/^[-*•]\s+/, "");
        if (/^(Allergens?|Price|Spice|Prep|ETA|Rating|Note)\s*:/i.test(content)) {
          const metaRow = mk("div", "md-meta-line");
          appendInlineSafe(metaRow, content);
          container.appendChild(metaRow);
          continue;
        }
        if (!listEl) {
          listEl = mk("div", "md-list");
          container.appendChild(listEl);
        }
        const row = mk("div", "md-dish-row");
        appendInlineSafe(row, content);
        const idMatch = content.match(/\b(D\d{4})\b/);
        if (idMatch) bindDishDataHover(row, idMatch[1]);
        listEl.appendChild(row);
        continue;
      }
      listEl = null;
      if (/^\*\*[^*]+\*\*/.test(line) && line.length < 100) {
        const heading = mk("div", "md-heading");
        appendInlineSafe(heading, line);
        container.appendChild(heading);
        continue;
      }
      const p = mk("p", "md-para");
      appendInlineSafe(p, line);
      container.appendChild(p);
    }
  }

  /* ================= API & Auth ================= */
  async function api(path, options = {}) {
    const res = await fetch(path, {
      credentials: "same-origin",
      ...options,
      headers: authHeaders({ "Content-Type": "application/json", ...(options.headers || {}) }),
    });
    const isJson = (res.headers.get("content-type") || "").includes("application/json");
    const data = isJson ? await res.json() : await res.text();
    if (!res.ok) {
      const msg = (data && data.detail) || (data && data.error && data.error.message) || `HTTP ${res.status}`;
      const err = new Error(msg);
      err.status = res.status;
      throw err;
    }
    return data;
  }

  function renderProfilePills(p) {
    const bar = el("profile-pill-bar");
    if (!bar || !p) return;
    clear(bar);
    bar.appendChild(mk("span", "status-chip", p.city));
    bar.appendChild(mk("span", `status-chip diet-${p.diet}`, String(p.diet).toUpperCase()));
    if (p.allergens && p.allergens.length) {
      bar.appendChild(mk("span", "status-chip", `No ${p.allergens.join(", ")}`));
    }
    if (p.default_budget !== null && p.default_budget !== undefined) {
      bar.appendChild(mk("span", "status-chip", `Budget ₹${p.default_budget}`));
    }
    bar.classList.remove("hidden");
  }

  function showAuth(message) {
    el("auth-view").classList.remove("hidden");
    el("app-view").classList.add("hidden");
    el("nav-bar").classList.add("hidden");
    el("profile-pill-bar").classList.add("hidden");
    hideDishTooltip();
    if (state.authChef) state.authChef.setState("greeting", { immediate: true, announce: false });
    const err = el("auth-error");
    if (message) {
      err.textContent = message;
      err.classList.remove("hidden");
    } else {
      err.classList.add("hidden");
    }
  }

  function showApp() {
    el("auth-view").classList.add("hidden");
    el("app-view").classList.remove("hidden");
    el("nav-bar").classList.remove("hidden");
    hideDishTooltip();
  }

  async function loadCities() {
    const data = await api("/api/cities");
    state.validCities = data.valid_cities || [];
    for (const selectId of ["signup-city", "profile-city", "quick-city", "explore-city"]) {
      const select = el(selectId);
      if (!select) continue;
      clear(select);
      if (selectId === "explore-city") {
        const allOpt = mk("option", "", "All 6 cities (120 kitchens)");
        allOpt.value = "ALL";
        select.appendChild(allOpt);
      }
      for (const city of state.validCities) {
        const opt = mk("option", "", city);
        opt.value = city;
        select.appendChild(opt);
      }
    }
  }

  /* ================= Cart & Order UI (mirrors Chef Genie's notepad) ================= */
  function renderCart(cart, opts = {}) {
    if (cart && Array.isArray(cart.items)) recordDishMeta(cart.items);
    if (state.chef) state.chef.updateCart(cart, opts);

    const panel = el("cart-panel");
    const badge = el("cart-count-badge");
    clear(panel);
    if (!cart || !cart.items || cart.items.length === 0) {
      panel.appendChild(mk("p", "muted", "Cart is empty. Tell Chef Genie what you feel like eating!"));
      badge.classList.add("hidden");
      state.lastCartCount = 0;
      return;
    }

    const totalQty = cart.items.reduce((acc, it) => acc + (it.quantity || 1), 0);
    badge.textContent = String(totalQty);
    badge.classList.remove("hidden");
    if (totalQty !== state.lastCartCount) {
      badge.classList.remove("bump");
      void badge.offsetWidth;
      badge.classList.add("bump");
      state.lastCartCount = totalQty;
    }

    if (cart.restaurant && cart.restaurant.name) {
      const restRow = mk("div", "cart-restaurant");
      restRow.appendChild(mk("span", "", cart.restaurant.name));
      restRow.appendChild(mk("span", "muted small-text", `${cart.eta_minutes || 0} min ETA`));
      panel.appendChild(restRow);
    }
    for (const item of cart.items) {
      const row = mk("div", "cart-item");
      row.appendChild(window.ChefGenie.createHeadLogo(30, "chef-head-logo cart-logo"));
      const info = mk("div", "cart-item-info");
      info.appendChild(mk("div", "cart-item-name", `${item.quantity} × ${item.name}`));
      info.appendChild(mk("div", "cart-item-sub", item.dish_id));
      row.appendChild(info);
      row.appendChild(mk("span", "cart-item-price", `₹${item.line_total}`));
      bindDishDataHover(row, item);
      panel.appendChild(row);
    }
    const totalRow = mk("div", "cart-total-row");
    totalRow.appendChild(mk("span", "", "Total"));
    totalRow.appendChild(mk("span", "", `₹${cart.total}`));
    panel.appendChild(totalRow);
  }

  function buildProgressRail(timeline) {
    const done = (timeline || []).filter((s) => s.completed).length;
    const total = Math.max((timeline || []).length, 1);
    const pct = Math.min(100, Math.max(8, Math.round((done / total) * 100)));
    const rail = mk("div", "progress-rail");
    const fill = mk("div", "progress-fill");
    fill.style.width = `${pct}%`;
    const rider = mk("div", "progress-rider");
    rider.style.left = `${pct}%`;
    rail.appendChild(fill);
    rail.appendChild(rider);
    return rail;
  }

  function renderOrder(order, targetCard = null, updateChef = false) {
    const panel = el("order-panel");
    clear(panel);
    if (!order) {
      panel.appendChild(mk("p", "muted", "No active order yet."));
      return;
    }
    panel.appendChild(mk("div", "small-text muted", `Order #${order.order_id.slice(0, 8)}`));
    panel.appendChild(mk("strong", "", `Status: ${order.status}`));
    panel.appendChild(
      mk("div", "muted small-text", `Total ₹${order.total} · ETA ${order.eta_remaining_minutes ?? order.eta_minutes} min`)
    );
    if (order.timeline && order.timeline.length) {
      panel.appendChild(buildProgressRail(order.timeline));
      for (const step of order.timeline) {
        const cls = step.completed ? "timeline-row done" : "timeline-row";
        panel.appendChild(mk("div", cls, `${step.completed ? "✓" : "○"} ${step.status}`));
      }
    }
    if (["PLACED", "ACCEPTED"].includes(order.status)) {
      const cancelBtn = mk("button", "ghost-btn", "Cancel order");
      cancelBtn.type = "button";
      cancelBtn.style.marginTop = "0.5rem";
      cancelBtn.addEventListener("click", async () => {
        try {
          const updated = await api(`/api/orders/${encodeURIComponent(order.order_id)}/cancel`, {
            method: "POST",
          });
          renderOrder(updated, targetCard, true);
        } catch (err) {
          if (state.chef) state.chef.setState("error", { message: err.message });
          appendMessage("assistant", `Cancel failed: ${err.message}`);
        }
      });
      panel.appendChild(cancelBtn);
    }
    if (targetCard) {
      clear(targetCard);
      targetCard.appendChild(mk("strong", "", `Live Order #${order.order_id.slice(0, 8)} — ${order.status}`));
      targetCard.appendChild(
        mk("div", "muted small-text", `Total ₹${order.total} · ETA remaining ${order.eta_remaining_minutes ?? order.eta_minutes} min`)
      );
      if (order.timeline && order.timeline.length) {
        targetCard.appendChild(buildProgressRail(order.timeline));
        const stages = order.timeline.map((s) => `${s.completed ? "✓" : "○"} ${s.status}`).join(" → ");
        targetCard.appendChild(mk("div", "timeline-row", stages));
      }
    }
    if (updateChef && state.chef) {
      if (order.status === "CANCELLED") {
        state.chef.setState("cancelled", { message: "Order cancelled and ticket crossed out." });
      } else if (order.status === "PLACED") {
        state.chef.setState("confirmed", { orderId: order.order_id });
      } else {
        state.chef.setState("tracking", { status: order.status, orderId: order.order_id });
      }
    }
  }

  function watchOrder(orderId, targetCard = null) {
    if (state.orderStream) {
      state.orderStream.close();
      state.orderStream = null;
    }
    if (!orderId) return;
    const es = new EventSource(`/api/orders/${encodeURIComponent(orderId)}/events`);
    state.orderStream = es;
    es.addEventListener("status", (ev) => {
      try {
        renderOrder(JSON.parse(ev.data), targetCard, true);
      } catch (_e) {
        /* ignore malformed event */
      }
    });
    es.onerror = () => {
      es.close();
    };
  }

  function appendLiveOrderCard(order) {
    const container = el("chat-messages");
    const card = mk("div", "order-card");
    container.appendChild(card);
    renderOrder(order, card, true);
    hideOrderQuotes();
    container.scrollTop = container.scrollHeight;
    watchOrder(order.order_id, card);
  }

  async function loadFavorites() {
    const bar = el("favorites-bar");
    clear(bar);
    try {
      const data = await api("/api/profile/favorites");
      const favs = data.favorites || [];
      if (!favs.length) {
        bar.classList.add("hidden");
        return;
      }
      bar.appendChild(mk("span", "muted small-text", "Your usuals:"));
      for (const fav of favs) {
        const chip = mk("button", "fav-chip");
        chip.type = "button";
        chip.appendChild(window.ChefGenie.createHeadLogo(16));
        const rateSuffix = fav.avg_rating !== null && fav.avg_rating !== undefined ? ` · ${fav.avg_rating}★` : "";
        chip.appendChild(document.createTextNode(`${fav.dish_name} (${fav.times_ordered}×)${rateSuffix}`));
        chip.addEventListener("click", () => {
          el("chat-input").value = `order my usual: ${fav.dish_name} (${fav.dish_id}) from ${fav.restaurant_name}`;
          el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
        });
        bar.appendChild(chip);
      }
      bar.classList.remove("hidden");
    } catch (_e) {
      bar.classList.add("hidden");
    }
  }

  function renderPreviewCard(preview, sessionState) {
    const box = el("preview-card");
    clear(box);
    if (!preview || !["AWAITING_CONFIRM", "AWAITING_HIGH_VALUE"].includes(sessionState)) {
      box.classList.add("hidden");
      return;
    }
    box.classList.remove("hidden");
    const heading = sessionState === "AWAITING_HIGH_VALUE"
      ? `Second confirmation required (> ₹${preview.high_value_threshold || 2000})`
      : "Ready to send to the kitchen?";
    box.appendChild(mk("strong", "", heading));
    box.appendChild(mk("div", "muted small-text", `Total ₹${preview.total} · ETA ${preview.eta_minutes} min · 5-min locked confirmation`));
    const actions = mk("div", "preview-actions");
    const confirmBtn = mk("button", "primary-btn", "Confirm & Place");
    confirmBtn.type = "button";
    confirmBtn.addEventListener("click", async () => {
      confirmBtn.disabled = true;
      if (state.chef) state.chef.setState("sending", { immediate: true });
      try {
        const res = await api(`/api/chat/sessions/${state.sessionId}/confirm`, { method: "POST" });
        appendMessage("assistant", res.reply, res.trace);
        renderPreviewCard(preview, res.state);
        if (res.order) {
          appendLiveOrderCard(res.order);
          renderCart(null);
          loadFavorites();
        } else if (res.state === "AWAITING_HIGH_VALUE" && state.chef) {
          state.chef.setState("double_checking", { message: res.reply });
        } else if (state.chef) {
          state.chef.setState("error", { message: res.reply });
        }
      } catch (err) {
        if (state.chef) state.chef.setState("error", { message: err.message });
        appendMessage("assistant", err.message);
      } finally {
        confirmBtn.disabled = false;
      }
    });
    const cancelBtn = mk("button", "ghost-btn", "Cancel");
    cancelBtn.type = "button";
    cancelBtn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/chat/sessions/${state.sessionId}/cancel`, { method: "POST" });
        appendMessage("assistant", res.reply);
        renderPreviewCard(null, res.state);
        if (state.chef) state.chef.setState("cancelled", { message: "Crossed out — tell me what to change." });
      } catch (err) {
        if (state.chef) state.chef.setState("error", { message: err.message });
        appendMessage("assistant", err.message);
      }
    });
    actions.appendChild(confirmBtn);
    actions.appendChild(cancelBtn);
    box.appendChild(actions);
  }

  function appendMessage(role, text, trace = []) {
    const container = el("chat-messages");
    const row = mk("div", `msg-row ${role}`);
    if (role === "assistant" && window.ChefGenie) {
      row.appendChild(window.ChefGenie.createAvatar(22));
    }
    const wrap = mk("div", `msg ${role}`);
    const body = mk("div", "");
    if (role === "assistant") {
      if (text) renderSafeMarkdown(body, text);
    } else {
      body.textContent = text;
    }
    wrap.appendChild(body);
    if (trace && trace.length > 0) {
      const details = mk("details", "trace-box");
      details.appendChild(mk("summary", "", `Tool trace (${trace.length})`));
      for (const item of trace) {
        const trow = mk("div", "trace-item");
        trow.appendChild(mk("div", "", `${item.name}(${JSON.stringify(item.arguments || {})})`));
        trow.appendChild(mk("div", "muted", `${item.is_error ? "ERROR: " : ""}${item.result_summary} · ${item.duration_ms}ms`));
        details.appendChild(trow);
      }
      wrap.appendChild(details);
    }
    if (role === "assistant" && text && state.voice && state.voice.getState().ttsSupported) {
      const replayBtn = mk("button", "ghost-btn replay-btn", "Listen");
      replayBtn.type = "button";
      replayBtn.addEventListener("click", () => state.voice.speak(text, true));
      wrap.appendChild(replayBtn);
    }
    row.appendChild(wrap);
    container.appendChild(row);
    container.scrollTop = container.scrollHeight;
    return body;
  }

  async function startNewChat() {
    const data = await api("/api/chat/sessions", { method: "POST" });
    state.sessionId = data.session_id;
    clear(el("chat-messages"));
    renderPreviewCard(null, "BROWSING");
    showOrderQuotes();
    if (state.chef) state.chef.setState("greeting", { immediate: true });
    appendMessage("assistant", "What can I get you today? Tell me what you're craving — I'll note it down and enforce your diet and allergens automatically.");
  }

  async function loadTokens() {
    const list = el("token-list");
    clear(list);
    const rows = await api("/api/tokens");
    if (!rows.length) {
      list.appendChild(mk("p", "muted", "No MCP tokens yet."));
      return;
    }
    for (const row of rows) {
      const div = mk("div", "token-row");
      const label = row.revoked_at ? `${row.name} (revoked)` : `${row.name} (active)`;
      div.appendChild(mk("span", "", label));
      if (!row.revoked_at) {
        const btn = mk("button", "ghost-btn", "Revoke");
        btn.type = "button";
        btn.addEventListener("click", async () => {
          await api(`/api/tokens/${encodeURIComponent(row.id)}`, { method: "DELETE" });
          await loadTokens();
        });
        div.appendChild(btn);
      }
      list.appendChild(div);
    }
  }

  function fillProfileForm(p) {
    el("profile-city").value = p.city;
    el("profile-diet").value = p.diet;
    el("profile-allergens").value = (p.allergens || []).join(", ");
    el("profile-budget").value = p.default_budget ?? "";
    el("profile-address").value = p.address || "";
    const exploreCity = el("explore-city");
    if (exploreCity && p.city) exploreCity.value = p.city;
    renderProfilePills(p);
    renderQuickPrompts();
  }

  async function bootstrapSession() {
    await loadCities();
    renderQuickAllergenChips();
    renderQuickPrompts();
    try {
      const profile = await api("/api/profile");
      state.profile = profile;
      state.exploreLoaded = false;
      fillProfileForm(profile);
      showApp();
      renderCart(await api("/api/cart"));
      const orders = await api("/api/orders?limit=1");
      if (orders.orders && orders.orders.length) {
        renderOrder(orders.orders[0]);
        if (!state.evalToken && !["DELIVERED", "CANCELLED"].includes(orders.orders[0].status)) {
          watchOrder(orders.orders[0].order_id);
        }
      }
      if (!state.evalToken) {
        await loadTokens();
      }
      await loadFavorites();
      await startNewChat();
    } catch (_err) {
      if (state.evalToken) setEvalToken(null);
      showAuth();
    }
  }

  function showAuthTab(mode) {
    el("login-form").classList.toggle("hidden", mode !== "login");
    el("signup-form").classList.toggle("hidden", mode !== "signup");
    const qForm = el("quick-form");
    if (qForm) qForm.classList.toggle("hidden", mode !== "quick");
    const showLogin = el("show-login-btn");
    const showSignup = el("show-signup-btn");
    const showQuick = el("show-quick-btn");
    showLogin.classList.toggle("active", mode === "login");
    showLogin.setAttribute("aria-selected", String(mode === "login"));
    showSignup.classList.toggle("active", mode === "signup");
    showSignup.setAttribute("aria-selected", String(mode === "signup"));
    if (showQuick) {
      showQuick.classList.toggle("active", mode === "quick");
      showQuick.setAttribute("aria-selected", String(mode === "quick"));
    }
    const heading = el("auth-heading");
    const subheading = el("auth-subheading");
    if (heading && subheading) {
      if (mode === "signup") {
        heading.textContent = "Create your account";
        subheading.textContent = "Save your diet, allergies, ratings, and order history securely.";
      } else if (mode === "quick") {
        heading.textContent = "Try as a guest";
        subheading.textContent = "No email needed — explore every feature with an isolated demo profile.";
      } else {
        heading.textContent = "Welcome back";
        subheading.textContent = "Log in to access your saved allergies, cart, orders & taste memory.";
      }
    }
    const quickDivider = el("auth-quick-divider");
    const quickJump = el("jump-quick-btn");
    if (quickDivider) quickDivider.classList.toggle("hidden", mode === "quick");
    if (quickJump) quickJump.classList.toggle("hidden", mode === "quick");
    const errBox = el("auth-error");
    if (errBox) errBox.classList.add("hidden");
  }

  // Event wiring
  el("show-login-btn").addEventListener("click", () => showAuthTab("login"));
  el("show-signup-btn").addEventListener("click", () => showAuthTab("signup"));
  const showQuickBtn = el("show-quick-btn");
  if (showQuickBtn) showQuickBtn.addEventListener("click", () => showAuthTab("quick"));

  const jumpSignupBtn = el("jump-signup-btn");
  if (jumpSignupBtn) jumpSignupBtn.addEventListener("click", () => showAuthTab("signup"));
  const jumpLoginBtn = el("jump-login-btn");
  if (jumpLoginBtn) jumpLoginBtn.addEventListener("click", () => showAuthTab("login"));
  const jumpQuickBtn = el("jump-quick-btn");
  if (jumpQuickBtn) jumpQuickBtn.addEventListener("click", () => showAuthTab("quick"));
  const jumpSignupQuickBtn = el("jump-signup-from-quick-btn");
  if (jumpSignupQuickBtn) jumpSignupQuickBtn.addEventListener("click", () => showAuthTab("signup"));

  document.querySelectorAll("[data-toggle-pw]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = el(btn.getAttribute("data-toggle-pw"));
      if (!target) return;
      const reveal = target.type === "password";
      target.type = reveal ? "text" : "password";
      btn.textContent = reveal ? "Hide" : "Show";
      btn.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
    });
  });

  const signupAllergenBox = el("signup-allergen-chips");
  if (signupAllergenBox) {
    clear(signupAllergenBox);
    for (const allergen of TRACKED_ALLERGENS) {
      const chip = mk("button", "allergen-chip", allergen.replace("_", " "));
      chip.type = "button";
      chip.setAttribute("aria-pressed", "false");
      chip.addEventListener("click", () => {
        const active = state.signupAllergens.has(allergen);
        if (active) state.signupAllergens.delete(allergen);
        else state.signupAllergens.add(allergen);
        chip.classList.toggle("is-selected", !active);
        chip.setAttribute("aria-pressed", String(!active));
      });
      signupAllergenBox.appendChild(chip);
    }
  }

  function triggerLoginWelcome() {
    try {
      if (window.ChefGenieWelcome && typeof window.ChefGenieWelcome.showOnce === "function") {
        window.ChefGenieWelcome.showOnce();
      }
    } catch (_err) {
      // Fail-safe: never block login
    }
  }

  function resetLoginWelcome() {
    try {
      if (window.ChefGenieWelcome && typeof window.ChefGenieWelcome.resetFlag === "function") {
        window.ChefGenieWelcome.resetFlag();
      }
    } catch (_err) {
      // ignore
    }
  }

  const quickForm = el("quick-form");
  if (quickForm) {
    quickForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = el("quick-submit-btn");
      if (btn) btn.disabled = true;
      try {
        const budgetRaw = String(el("quick-budget").value || "").trim();
        const issued = await api("/api/eval/token", {
          method: "POST",
          body: JSON.stringify({
            city: el("quick-city").value,
            diet: el("quick-diet").value,
            allergens: Array.from(state.quickAllergens),
            budget: budgetRaw ? Number(budgetRaw) : null,
          }),
        });
        setEvalToken(issued.token);
        resetLoginWelcome();
        await bootstrapSession();
        triggerLoginWelcome();
      } catch (err) {
        showAuth(err.message);
      } finally {
        if (btn) btn.disabled = false;
      }
    });
  }

  el("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: fd.get("email"), password: fd.get("password") }),
      });
      resetLoginWelcome();
      await bootstrapSession();
      triggerLoginWelcome();
    } catch (err) {
      showAuth(err.message);
    }
  });

  el("signup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const allergens = Array.from(state.signupAllergens);
    const budgetRaw = String(fd.get("default_budget") || "").trim();
    try {
      await api("/api/auth/signup", {
        method: "POST",
        body: JSON.stringify({
          email: fd.get("email"),
          password: fd.get("password"),
          city: fd.get("city"),
          diet: fd.get("diet"),
          allergens,
          default_budget: budgetRaw ? Number(budgetRaw) : null,
          address: String(fd.get("address") || ""),
        }),
      });
      resetLoginWelcome();
      await bootstrapSession();
      triggerLoginWelcome();
    } catch (err) {
      showAuth(err.message);
    }
  });

  async function resetSession(openQuick = true) {
    resetLoginWelcome();
    if (state.orderStream) {
      state.orderStream.close();
      state.orderStream = null;
    }
    if (state.evalToken) {
      setEvalToken(null);
    } else {
      try {
        await api("/api/auth/logout", { method: "POST" });
      } catch (_e) {
        // ignore logout errors during reset
      }
    }
    state.profile = null;
    state.sessionId = null;
    state.exploreLoaded = false;
    state.quickAllergens.clear();
    renderQuickAllergenChips();
    clear(el("chat-messages"));
    renderCart(null);
    showAuth();
    if (openQuick) showAuthTab("quick");
  }

  el("logout-btn").addEventListener("click", () => resetSession(false));
  const resetSessionBtn = el("reset-session-btn");
  if (resetSessionBtn) resetSessionBtn.addEventListener("click", () => resetSession(true));

  const themeToggleBtn = el("theme-toggle-btn");
  if (themeToggleBtn) {
    themeToggleBtn.addEventListener("click", () => {
      const cur = document.documentElement.getAttribute("data-theme") || "light";
      applyTheme(cur === "dark" ? "light" : "dark");
    });
  }

  function createDishPlateSvg(dishName, cuisine) {
    const s = `${dishName || ""} ${cuisine || ""}`.toLowerCase();
    const SVG_NS = "http://www.w3.org/2000/svg";
    const mkSvg = (tag, attrs = {}, parent = null) => {
      const n = document.createElementNS(SVG_NS, tag);
      for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
      if (parent) parent.appendChild(n);
      return n;
    };
    const svg = mkSvg("svg", { viewBox: "0 0 64 64", class: "dish-plate-svg", "aria-hidden": "true" });

    // Base warm plate / rim glow
    if (/biryani|pulao|rice|khichdi/.test(s)) {
      mkSvg("ellipse", { cx: 32, cy: 48, rx: 22, ry: 7, fill: "rgba(0,0,0,0.22)" }, svg);
      mkSvg("path", { d: "M12 30 Q12 50 32 50 Q52 50 52 30 Z", fill: "#C95226", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("ellipse", { cx: 32, cy: 30, rx: 21, ry: 9, fill: "#FFF1C4", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("ellipse", { cx: 32, cy: 29, rx: 16, ry: 6.5, fill: "#FFD15C" }, svg);
      mkSvg("circle", { cx: 25, cy: 28, r: 2.2, fill: "#E6511E" }, svg);
      mkSvg("circle", { cx: 39, cy: 31, r: 2, fill: "#B85C14" }, svg);
      mkSvg("ellipse", { cx: 33, cy: 25, rx: 5, ry: 2.3, fill: "#1B8A56", transform: "rotate(-18 33 25)" }, svg);
    } else if (/dosa|idli|uttapam|vada|south indian/.test(s)) {
      mkSvg("ellipse", { cx: 32, cy: 46, rx: 24, ry: 8, fill: "#F5F5FA", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("polygon", { points: "10,42 36,18 52,40", fill: "#E69B2E", stroke: "#181520", "stroke-width": 2.2, "stroke-linejoin": "round" }, svg);
      mkSvg("path", { d: "M18 39 L37 22", stroke: "#9C5A10", "stroke-width": 1.6, opacity: 0.7 }, svg);
      mkSvg("circle", { cx: 47, cy: 44, r: 6.2, fill: "#36E29C", stroke: "#181520", "stroke-width": 1.8 }, svg);
      mkSvg("circle", { cx: 22, cy: 45, r: 5.5, fill: "#FF6E3A", stroke: "#181520", "stroke-width": 1.8 }, svg);
    } else if (/noodle|ramen|momo|pasta|chinese|chow|hakka|manchurian/.test(s)) {
      mkSvg("path", { d: "M10 30 Q10 52 32 52 Q54 52 54 30 Z", fill: "#282236", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("ellipse", { cx: 32, cy: 30, rx: 22, ry: 8.5, fill: "#FFBE3B", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("path", { d: "M16 30 Q24 23 32 30 T48 30", fill: "none", stroke: "#D97706", "stroke-width": 2.6, "stroke-linecap": "round" }, svg);
      mkSvg("path", { d: "M18 34 Q26 27 34 34 T46 33", fill: "none", stroke: "#FFF1C4", "stroke-width": 2, "stroke-linecap": "round" }, svg);
      mkSvg("line", { x1: 30, y1: 12, x2: 56, y2: 24, stroke: "#F97316", "stroke-width": 3, "stroke-linecap": "round" }, svg);
      mkSvg("line", { x1: 36, y1: 10, x2: 58, y2: 20, stroke: "#FFD166", "stroke-width": 2.6, "stroke-linecap": "round" }, svg);
      mkSvg("circle", { cx: 24, cy: 27, r: 2.3, fill: "#36E29C" }, svg);
    } else if (/pizza|burger|roll|wrap|sandwich|kathi|taco/.test(s)) {
      mkSvg("polygon", { points: "12,48 32,12 52,48", fill: "#F6B93B", stroke: "#181520", "stroke-width": 2.3, "stroke-linejoin": "round" }, svg);
      mkSvg("path", { d: "M12 45 Q32 52 52 45 L50 51 Q32 58 14 51 Z", fill: "#C97A1A", stroke: "#181520", "stroke-width": 2 }, svg);
      mkSvg("circle", { cx: 30, cy: 32, r: 4, fill: "#E8324F", stroke: "#181520", "stroke-width": 1.3 }, svg);
      mkSvg("circle", { cx: 39, cy: 40, r: 3.6, fill: "#E8324F", stroke: "#181520", "stroke-width": 1.3 }, svg);
      mkSvg("ellipse", { cx: 25, cy: 42, rx: 3.6, ry: 2, fill: "#1B8A56" }, svg);
    } else if (/cake|gulab|kheer|sweet|dessert|brownie|halwa|ice cream|pastry|waffle/.test(s)) {
      mkSvg("ellipse", { cx: 32, cy: 48, rx: 20, ry: 6.5, fill: "#FFE4EC", stroke: "#181520", "stroke-width": 2 }, svg);
      mkSvg("path", { d: "M18 46 V32 Q32 20 46 32 V46 Z", fill: "#FF8FAB", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("path", { d: "M18 35 Q25 40 32 34 T46 35", fill: "none", stroke: "#FFFDF9", "stroke-width": 3, "stroke-linecap": "round" }, svg);
      mkSvg("circle", { cx: 32, cy: 20, r: 4.5, fill: "#E82646", stroke: "#181520", "stroke-width": 1.8 }, svg);
    } else if (/chai|tea|coffee|lassi|shake|juice|drink|cooler|soda|mojito/.test(s)) {
      mkSvg("path", { d: "M22 18 H42 L38 52 H26 Z", fill: "#FFBE3B", stroke: "#181520", "stroke-width": 2.2, "stroke-linejoin": "round" }, svg);
      mkSvg("path", { d: "M23 26 H41 L38 51 H26 Z", fill: "#FF7B29", opacity: 0.72 }, svg);
      mkSvg("line", { x1: 35, y1: 10, x2: 32, y2: 30, stroke: "#36E29C", "stroke-width": 3, "stroke-linecap": "round" }, svg);
      mkSvg("ellipse", { cx: 32, cy: 18, rx: 10, ry: 3, fill: "#FFFDF9", stroke: "#181520", "stroke-width": 1.8 }, svg);
    } else if (/tikka|kebab|tandoor|fry|wing|skewer|chaat|samosa|pakora|momo/.test(s)) {
      mkSvg("ellipse", { cx: 32, cy: 40, rx: 24, ry: 12, fill: "#282236", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("line", { x1: 14, y1: 42, x2: 50, y2: 24, stroke: "#D4DCE6", "stroke-width": 2.6, "stroke-linecap": "round" }, svg);
      mkSvg("circle", { cx: 22, cy: 38, r: 5.5, fill: "#E6511E", stroke: "#181520", "stroke-width": 1.6 }, svg);
      mkSvg("circle", { cx: 32, cy: 33, r: 5.5, fill: "#FF7B29", stroke: "#181520", "stroke-width": 1.6 }, svg);
      mkSvg("circle", { cx: 42, cy: 28, r: 5.2, fill: "#36E29C", stroke: "#181520", "stroke-width": 1.6 }, svg);
    } else {
      // Rich glossy curry / masala / paneer / dal bowl
      mkSvg("path", { d: "M10 31 Q10 52 32 52 Q54 52 54 31 Z", fill: "#B8471E", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("ellipse", { cx: 32, cy: 31, rx: 22, ry: 9, fill: "#FF6E2E", stroke: "#181520", "stroke-width": 2.2 }, svg);
      mkSvg("path", { d: "M21 31 Q32 23 43 31 Q32 37 21 31", fill: "none", stroke: "#FFF5DC", "stroke-width": 2.4, "stroke-linecap": "round" }, svg);
      mkSvg("rect", { x: 25, y: 26, width: 6, height: 6, rx: 1.5, fill: "#FFFDF5", stroke: "#D97706", "stroke-width": 1.2 }, svg);
      mkSvg("rect", { x: 35, y: 28, width: 6, height: 6, rx: 1.5, fill: "#FFFDF5", stroke: "#D97706", "stroke-width": 1.2 }, svg);
    }
    return svg;
  }

  const EXACT_DISH_PHOTOS = {
    "aloo paratha": "aloo_paratha.jpg",
    "bhel puri": "bhel_puri.jpg",
    "butter chicken": "butter_chicken.jpg",
    "chettinad chicken": "chettinad_chicken.jpg",
    "chicken kathi roll": "chicken_kathi_roll.jpg",
    "chilli paneer": "chilli_paneer.jpg",
    "chocolate brownie": "chocolate_brownie.jpg",
    "chole bhature": "chole_bhature.jpg",
    "crab masala": "crab_masala.jpg",
    "dabeli": "dabeli.jpg",
    "dal makhani": "dal_makhani.jpg",
    "egg biryani": "biryani.jpg",
    "egg fried rice": "egg_fried_rice.jpg",
    "fish fry": "fish_fry.jpg",
    "fruit custard": "fruit_custard.jpg",
    "grilled chicken bowl": "grilled_chicken_bowl.jpg",
    "gulab jamun": "dessert.jpg",
    "hyderabadi chicken biryani": "biryani.jpg",
    "idli sambar": "idli_sambar.jpg",
    "jeera rice": "jeera_rice.jpg",
    "kadai paneer": "kadai_paneer.jpg",
    "kung pao chicken": "kung_pao_chicken.jpg",
    "lemon rice": "lemon_rice.jpg",
    "masala dosa": "south_indian.jpg",
    "medu vada": "medu_vada.jpg",
    "millet khichdi": "millet_khichdi.jpg",
    "mutton biryani": "mutton_biryani.jpg",
    "mysore masala dosa": "mysore_masala_dosa.jpg",
    "paneer biryani": "biryani.jpg",
    "paneer butter masala": "curry_paneer.jpg",
    "paneer tikka salad": "paneer_tikka_salad.jpg",
    "pani puri": "street_chaat.jpg",
    "pav bhaji": "pav_bhaji.jpg",
    "peanut chikki": "peanut_chikki.jpg",
    "prawn curry": "seafood.jpg",
    "quinoa salad": "healthy_bowl.jpg",
    "rasmalai": "rasmalai.jpg",
    "rava upma": "rava_upma.jpg",
    "rogan josh": "rogan_josh.jpg",
    "schezwan fried rice": "egg_fried_rice.jpg",
    "sprouts chaat": "sprouts_chaat.jpg",
    "vada pav": "vada_pav.jpg",
    "veg dum biryani": "biryani.jpg",
    "veg hakka noodles": "chinese_noodles.jpg",
    "veg manchurian": "veg_manchurian.jpg",
    "veg thali": "thali.jpg",
    "veg thali (coastal)": "thali.jpg",
  };

  function pickCategoryPhoto(dishName, cuisine) {
    const raw = String(dishName || "").trim().toLowerCase();
    const base = raw.replace(/\s*\([^)]*\)\s*$/, "").trim();
    if (EXACT_DISH_PHOTOS[raw]) return `/static/photos/${EXACT_DISH_PHOTOS[raw]}`;
    if (EXACT_DISH_PHOTOS[base]) return `/static/photos/${EXACT_DISH_PHOTOS[base]}`;
    const c = String(cuisine || "").toLowerCase();
    if (c.includes("biryani")) return "/static/photos/biryani.jpg";
    if (c.includes("south indian")) return "/static/photos/south_indian.jpg";
    if (c.includes("chinese")) return "/static/photos/chinese_noodles.jpg";
    if (c.includes("seafood")) return "/static/photos/seafood.jpg";
    if (c.includes("dessert")) return "/static/photos/dessert.jpg";
    if (c.includes("healthy")) return "/static/photos/healthy_bowl.jpg";
    if (c.includes("street")) return "/static/photos/street_chaat.jpg";
    return "/static/photos/thali.jpg";
  }

  function getBaseDishName(dishName) {
    return String(dishName || "")
      .replace(/\s*\((?:combo|large|regular|special|coastal|mini|half|full)\)\s*$/i, "")
      .trim() || String(dishName || "Dish");
  }

  function getVariantLabel(dishName) {
    const m = String(dishName || "").match(/\(([^)]+)\)\s*$/);
    return m ? m[1] : "";
  }

  function groupCardsByDish(cards) {
    const map = new Map();
    for (const { rest, dish } of cards) {
      const baseName = getBaseDishName(dish.name);
      const key = baseName.toLowerCase();
      if (!map.has(key)) {
        map.set(key, {
          key,
          baseName,
          cuisine: rest.cuisine || "",
          veg_type: dish.veg_type,
          jain_friendly: Boolean(dish.jain_friendly),
          minSpice: Number(dish.spice_level ?? 0),
          maxSpice: Number(dish.spice_level ?? 0),
          allergens: Array.isArray(dish.allergens) ? dish.allergens : null,
          anyOpen: Boolean(rest.is_open),
          minPrice: Number(dish.price ?? 0),
          maxPrice: Number(dish.price ?? 0),
          kitchenIds: new Set(),
          offers: [],
        });
      }
      const g = map.get(key);
      g.anyOpen = g.anyOpen || Boolean(rest.is_open);
      g.jain_friendly = g.jain_friendly && Boolean(dish.jain_friendly);
      const sp = Number(dish.spice_level ?? 0);
      if (sp < g.minSpice) g.minSpice = sp;
      if (sp > g.maxSpice) g.maxSpice = sp;
      const pr = Number(dish.price ?? 0);
      if (pr < g.minPrice) g.minPrice = pr;
      if (pr > g.maxPrice) g.maxPrice = pr;
      g.kitchenIds.add(rest.id);
      g.offers.push({ rest, dish, variant: getVariantLabel(dish.name) });
    }
    const groups = Array.from(map.values());
    for (const g of groups) {
      g.offers.sort((a, b) => Number(a.dish.price ?? 0) - Number(b.dish.price ?? 0));
    }
    groups.sort((a, b) => b.kitchenIds.size - a.kitchenIds.size || a.baseName.localeCompare(b.baseName));
    return groups;
  }

  function renderExploreCards(cards, { fullMode = false, cityLabel = "", totalKitchens = 0, hiddenNote = "" } = {}) {
    const grid = el("explore-grid");
    const summary = el("explore-summary");
    if (!grid) return;
    const oldMore = el("explore-load-more-wrap");
    if (oldMore) oldMore.remove();
    recordDishMeta(cards.map((c) => c.dish));
    clear(grid);

    const groups = groupCardsByDish(cards);
    if (summary) {
      const modeText = fullMode ? "full menus loaded" : "click 'Load all menus' to compare every kitchen & size";
      summary.textContent = `${groups.length} unique dish(es) · ${cards.length} total listing(s) across ${totalKitchens} kitchen(s) in ${cityLabel} (${state.profile.diet.toUpperCase()} · ${modeText}).${hiddenNote}`;
    }
    if (!groups.length) {
      grid.appendChild(mk("p", "muted", "No matching safe dishes found. Try clicking 'Clear' or unchecking 'Open now' (safety rules stay enforced)."));
      return;
    }

    const INITIAL_OFFERS = 4;
    for (const g of groups) {
      const card = mk("article", "dish-card has-photo grouped-dish-card");
      const media = mk("div", "dish-card-media");
      const img = document.createElement("img");
      img.className = "dish-photo-img";
      img.src = pickCategoryPhoto(g.baseName, g.cuisine);
      img.alt = g.baseName;
      img.loading = "lazy";
      img.decoding = "async";
      img.addEventListener("error", () => {
        img.classList.add("hidden");
      });
      media.appendChild(img);
      media.appendChild(mk("div", "dish-photo-scrim"));

      const isHot = g.maxSpice >= 1 || /biryani|curry|masala|tikka|noodle|soup|dosa|dal|paneer|roti|naan|kadai|korma|fry|momo|ramen|rice|roll|pulao|chai|coffee|prawn|fish|crab/i.test(g.baseName);
      if (isHot) {
        const steam = createSteamSvg();
        steam.classList.add("on-photo");
        media.appendChild(steam);
      }

      const priceLabel = g.minPrice === g.maxPrice ? `₹${g.minPrice}` : `₹${g.minPrice}–₹${g.maxPrice}`;
      media.appendChild(mk("span", "dish-photo-price", priceLabel));
      media.appendChild(mk("span", `dish-photo-status ${g.anyOpen ? "is-open" : "is-closed"}`, g.anyOpen ? `${g.kitchenIds.size} KITCHEN${g.kitchenIds.size === 1 ? "" : "S"} · OPEN` : `${g.kitchenIds.size} KITCHEN${g.kitchenIds.size === 1 ? "" : "S"} · CLOSED`));
      card.appendChild(media);

      const body = mk("div", "dish-card-body");
      body.appendChild(mk("div", "dish-card-title", g.baseName));

      const meta = mk("div", "dish-card-meta");
      meta.appendChild(mk("span", "dt-badge", formatVegLabel(g.veg_type)));
      if (g.jain_friendly) meta.appendChild(mk("span", "dt-badge is-jain", "Jain"));
      const spiceTxt = g.minSpice === g.maxSpice ? `Spice ${g.minSpice}/5` : `Spice ${g.minSpice}–${g.maxSpice}/5`;
      meta.appendChild(mk("span", "dt-badge", spiceTxt));
      meta.appendChild(mk("span", "dt-badge", `${g.offers.length} option${g.offers.length === 1 ? "" : "s"}`));
      body.appendChild(meta);

      const allgText = Array.isArray(g.allergens)
        ? (g.allergens.length ? `Allergens: ${g.allergens.join(", ")}` : "Allergens: none listed")
        : "Allergens: unknown (blocked)";
      body.appendChild(mk("div", "dish-card-allergens", allgText));

      const offerList = mk("div", "offer-list");
      const renderOffers = (limit) => {
        clear(offerList);
        const slice = g.offers.slice(0, limit);
        for (const { rest, dish, variant } of slice) {
          const row = mk("div", "offer-row");
          const left = mk("div", "offer-left");
          const nameLine = mk("div", "offer-rest", rest.name);
          const subLine = mk(
            "div",
            "offer-sub",
            `${variant ? `${variant} · ` : ""}${rest.city ? `${rest.city} · ` : ""}${rest.eta_minutes} min · ${rest.is_open ? "Open" : "Closed"}`,
          );
          left.appendChild(nameLine);
          left.appendChild(subLine);

          const right = mk("div", "offer-right");
          right.appendChild(mk("span", "offer-price", `₹${dish.price}`));
          const askBtn = mk("button", "offer-ask-btn", "Ask");
          askBtn.type = "button";
          askBtn.title = `Ask Genie about ${dish.name} from ${rest.name}`;
          askBtn.addEventListener("click", () => {
            switchTab("chat");
            const input = el("chat-input");
            input.value = `Tell me about ${dish.name} (${dish.dish_id}) from ${rest.name} (₹${dish.price}) — check my allergens, budget fit, and suggest a pairing.`;
            input.focus();
          });
          right.appendChild(askBtn);

          row.appendChild(left);
          row.appendChild(right);
          offerList.appendChild(row);
        }
      };

      let showingAll = false;
      renderOffers(INITIAL_OFFERS);
      body.appendChild(offerList);

      if (g.offers.length > INITIAL_OFFERS) {
        const toggleBtn = mk("button", "ghost-btn offer-toggle-btn", `Show all ${g.offers.length} restaurants & prices`);
        toggleBtn.type = "button";
        toggleBtn.addEventListener("click", () => {
          showingAll = !showingAll;
          renderOffers(showingAll ? g.offers.length : INITIAL_OFFERS);
          toggleBtn.textContent = showingAll ? "Show fewer" : `Show all ${g.offers.length} restaurants & prices`;
        });
        body.appendChild(toggleBtn);
      }

      card.appendChild(body);
      grid.appendChild(card);
    }
  }

  async function loadExploreMenu(loadAllMenus = false) {
    const grid = el("explore-grid");
    const cuisineSel = el("explore-cuisine");
    const citySel = el("explore-city");
    if (!grid || !state.profile) return;
    const oldMore = el("explore-load-more-wrap");
    if (oldMore) oldMore.remove();
    clear(grid);
    grid.appendChild(mk("p", "muted", loadAllMenus ? "Loading full menus for all matching kitchens (batched cleanly)…" : "Loading safe dishes for your profile…"));

    const chosenCity = (citySel && citySel.value) || state.profile.city;
    const citiesToFetch = chosenCity === "ALL" ? (state.validCities || [state.profile.city]) : [chosenCity];
    const q = el("explore-search").value.trim();
    const cuis = cuisineSel ? cuisineSel.value : "";
    const maxP = el("explore-max-price").value.trim();
    const openNow = el("explore-open-now").checked;

    try {
      const restResponses = await Promise.all(
        citiesToFetch.map((c) => {
          const params = new URLSearchParams();
          params.set("city", c);
          params.set("diet", state.profile.diet);
          for (const a of state.profile.allergens || []) params.append("exclude_allergens", a);
          if (q) params.set("query", q);
          if (cuis) params.set("cuisine", cuis);
          if (maxP) params.set("max_price", maxP);
          if (openNow) params.set("open_now", "true");
          params.set("limit", "20");
          return api(`/api/restaurants?${params.toString()}`).then((d) => d.restaurants || []);
        }),
      );
      const restaurants = restResponses.flat();
      if (cuisineSel && cuisineSel.options.length <= 1) {
        const cuisines = Array.from(new Set(restaurants.map((r) => r.cuisine).filter(Boolean))).sort();
        for (const c of cuisines) {
          const opt = mk("option", "", c);
          opt.value = c;
          cuisineSel.appendChild(opt);
        }
      }

      let cards = [];
      let hiddenSum = 0;
      if (loadAllMenus && restaurants.length) {
        const menuParams = new URLSearchParams();
        menuParams.set("diet", state.profile.diet);
        for (const a of state.profile.allergens || []) menuParams.append("exclude_allergens", a);
        if (q) menuParams.set("query", q);
        if (maxP) menuParams.set("max_price", maxP);
        const batchSize = 10;
        for (let i = 0; i < restaurants.length; i += batchSize) {
          const chunk = restaurants.slice(i, i + batchSize);
          const menuResults = await Promise.all(
            chunk.map((rest) =>
              api(`/api/restaurants/${encodeURIComponent(rest.id)}/menu?${menuParams.toString()}`)
                .then((m) => ({ rest: m.restaurant || rest, dishes: m.dishes || [], hidden: m.hidden_count || 0 }))
                .catch(() => ({ rest, dishes: rest.dishes || [], hidden: 0 })),
            ),
          );
          for (const entry of menuResults) {
            hiddenSum += entry.hidden;
            for (const dish of entry.dishes) cards.push({ rest: entry.rest, dish });
          }
          const summaryEl = el("explore-summary");
          if (summaryEl && restaurants.length > batchSize) {
            summaryEl.textContent = `Loading full menus… ${Math.min(i + batchSize, restaurants.length)} / ${restaurants.length} kitchens (${cards.length} safe dishes so far)`;
          }
        }
      } else {
        for (const rest of restaurants) {
          for (const dish of rest.dishes || []) cards.push({ rest, dish });
        }
      }
      const hiddenNote = hiddenSum > 0 ? ` ${hiddenSum} unsafe dish(es) hidden by safety rules.` : "";
      const cityLabel = chosenCity === "ALL" ? "all 6 cities" : chosenCity;
      renderExploreCards(cards, { fullMode: loadAllMenus, cityLabel, totalKitchens: restaurants.length, hiddenNote });
      state.exploreLoaded = true;
    } catch (err) {
      clear(grid);
      grid.appendChild(mk("p", "alert", err.message));
    }
  }

  function switchTab(target) {
    for (const b of document.querySelectorAll("[data-tab]")) {
      b.classList.toggle("active", b.getAttribute("data-tab") === target);
    }
    el("tab-chat").classList.toggle("hidden", target !== "chat");
    const exploreTab = el("tab-explore");
    if (exploreTab) exploreTab.classList.toggle("hidden", target !== "explore");
    const jankariTab = el("tab-jankari");
    if (jankariTab) jankariTab.classList.toggle("hidden", target !== "jankari");
    const ordersTab = el("tab-orders");
    if (ordersTab) ordersTab.classList.toggle("hidden", target !== "orders");
    const groupsTab = el("tab-groups");
    if (groupsTab) groupsTab.classList.toggle("hidden", target !== "groups");
    el("tab-profile").classList.toggle("hidden", target !== "profile");
    hideDishTooltip();
    if (target === "explore" && !state.exploreLoaded) loadExploreMenu();
    if (target === "jankari" && state.jankari) state.jankari.open();
    if (target === "orders") loadOrderHistory();
    if (target === "groups") loadGroups();
  }

  const exploreForm = el("explore-filter-form");
  if (exploreForm) {
    exploreForm.addEventListener("submit", (e) => {
      e.preventDefault();
      loadExploreMenu();
    });
  }
  const exploreRefreshBtn = el("explore-refresh-btn");
  if (exploreRefreshBtn) exploreRefreshBtn.addEventListener("click", () => loadExploreMenu(false));
  const exploreLoadAllBtn = el("explore-load-all-btn");
  if (exploreLoadAllBtn) exploreLoadAllBtn.addEventListener("click", () => loadExploreMenu(true));
  const exploreClearBtn = el("explore-clear-btn");
  if (exploreClearBtn) {
    exploreClearBtn.addEventListener("click", () => {
      el("explore-search").value = "";
      el("explore-cuisine").value = "";
      el("explore-max-price").value = "";
      el("explore-open-now").checked = false;
      if (state.profile) el("explore-city").value = state.profile.city;
      loadExploreMenu(false);
    });
  }
  const exploreCitySel = el("explore-city");
  if (exploreCitySel) {
    exploreCitySel.addEventListener("change", () => {
      const cuisineSel = el("explore-cuisine");
      if (cuisineSel) {
        clear(cuisineSel);
        const defOpt = mk("option", "", "All cuisines");
        defOpt.value = "";
        cuisineSel.appendChild(defOpt);
      }
      loadExploreMenu(false);
    });
  }

  async function loadGroups() {
    const list = el("group-list");
    if (!list) return;
    clear(list);
    try {
      const data = await api("/api/groups");
      const groups = data.groups || [];
      if (!groups.length) {
        list.appendChild(mk("p", "muted", "No group orders yet. Create a link above and share it with friends!"));
        return;
      }
      for (const g of groups) {
        const card = mk("div", "history-card");
        const head = mk("div", "history-head");
        const left = mk("div", "");
        left.appendChild(mk("div", "history-title", g.title));
        const restName = g.restaurant ? g.restaurant.name : "No restaurant picked yet";
        left.appendChild(mk("div", "history-meta", `${g.city} · ${restName} · ${g.item_count} item(s) · Total ₹${g.total}`));
        head.appendChild(left);
        head.appendChild(mk("span", g.status === "OPEN" ? "verdict-pill is-great" : "verdict-pill", g.status));
        card.appendChild(head);

        if (g.splits && g.splits.length) {
          const splitWrap = mk("div", "");
          for (const sp of g.splits) {
            const row = mk("div", "split-row");
            const allg = sp.allergens && sp.allergens.length ? ` · No ${sp.allergens.join(", ")}` : "";
            row.appendChild(mk("span", "", `${sp.participant_name} (${sp.diet.toUpperCase()}${allg}) · ${sp.items_count} item(s)`));
            row.appendChild(mk("strong", "", `₹${sp.total_due}`));
            splitWrap.appendChild(row);
          }
          card.appendChild(splitWrap);
        }

        if (g.status === "OPEN") {
          const actions = mk("div", "history-actions");
          if (g.item_count > 0) {
            const pullBtn = mk("button", "primary-btn", "Pull to My Cart & Preview");
            pullBtn.type = "button";
            pullBtn.addEventListener("click", async () => {
              pullBtn.disabled = true;
              try {
                const cart = await api(`/api/groups/${encodeURIComponent(g.group_id)}/import-to-cart`, { method: "POST" });
                renderCart(cart);
                switchTab("chat");
                const warnings = Array.isArray(cart.host_safety_warnings) ? cart.host_safety_warnings : [];
                if (warnings.length) {
                  appendMessage(
                    "assistant",
                    `Heads up — imported the group cart, but checkout will be blocked until conflicting items are removed:\n- ${warnings.join("\n- ")}`
                  );
                } else {
                  el("chat-input").value = "preview my cart";
                  el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
                }
              } catch (err) {
                appendMessage("assistant", err.message);
                switchTab("chat");
              } finally {
                pullBtn.disabled = false;
              }
            });
            actions.appendChild(pullBtn);
          }
          const closeBtn = mk("button", "ghost-btn", "Close link");
          closeBtn.type = "button";
          closeBtn.addEventListener("click", async () => {
            closeBtn.disabled = true;
            try {
              await api(`/api/groups/${encodeURIComponent(g.group_id)}/close`, { method: "POST" });
              await loadGroups();
            } catch (err) {
              const box = el("new-group-link-box");
              if (box) {
                clear(box);
                box.textContent = `Could not close group link: ${err.message}`;
                box.classList.remove("hidden");
              }
              closeBtn.disabled = false;
            }
          });
          actions.appendChild(closeBtn);
          card.appendChild(actions);
        }
        list.appendChild(card);
      }
    } catch (err) {
      list.appendChild(mk("p", "alert", err.message));
    }
  }

  const createGroupForm = el("create-group-form");
  if (createGroupForm) {
    createGroupForm.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const title = el("group-title-input").value.trim() || "Group Feast";
      const box = el("new-group-link-box");
      try {
        const created = await api("/api/groups", {
          method: "POST",
          body: JSON.stringify({ title, ttl_hours: 2 }),
        });
        const url = `${window.location.origin}${created.share_path}`;
        clear(box);
        const row = mk("div", "panel-actions");
        row.style.flexWrap = "wrap";
        row.appendChild(mk("span", "", "Share link (expires in 2h): "));
        const link = document.createElement("a");
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = url;
        link.style.color = "var(--accent-2, #38bdf8)";
        link.style.wordBreak = "break-all";
        row.appendChild(link);
        const copyBtn = mk("button", "ghost-btn", "Copy link");
        copyBtn.type = "button";
        copyBtn.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(url);
            copyBtn.textContent = "Copied!";
            window.setTimeout(() => { copyBtn.textContent = "Copy link"; }, 1400);
          } catch (_e) {
            copyBtn.textContent = "Copy failed";
            window.setTimeout(() => { copyBtn.textContent = "Copy link"; }, 1400);
          }
        });
        row.appendChild(copyBtn);
        box.appendChild(row);
        box.classList.remove("hidden");
        el("group-title-input").value = "";
        await loadGroups();
      } catch (err) {
        clear(box);
        box.textContent = `Could not create group link: ${err.message}`;
        box.classList.remove("hidden");
      }
    });
  }
  const refreshGroupsBtn = el("refresh-groups-btn");
  if (refreshGroupsBtn) refreshGroupsBtn.addEventListener("click", () => loadGroups());

  async function loadOrderHistory() {
    const list = el("order-history-list");
    if (!list) return;
    clear(list);
    try {
      const data = await api("/api/orders?limit=30");
      const orders = data.orders || [];
      if (!orders.length) {
        list.appendChild(mk("p", "muted", "No orders yet — once you place an order, you can rate it here!"));
        return;
      }
      for (const ord of orders) {
        const card = mk("div", "history-card");
        const head = mk("div", "history-head");
        const titleWrap = mk("div", "");
        titleWrap.appendChild(mk("div", "history-title", ord.restaurant_name || "Restaurant"));
        const placedStr = ord.placed_at ? new Date(ord.placed_at).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : "";
        titleWrap.appendChild(mk("div", "history-meta", `#${ord.order_id.slice(0, 8)} · ${ord.status} · ₹${ord.total} · ${placedStr}`));
        head.appendChild(titleWrap);

        let verdictText = "Not rated yet";
        let verdictCls = "verdict-pill";
        if (ord.user_rating >= 4) {
          verdictText = `${ord.user_rating}★ · Loved it · Reorder`;
          verdictCls = "verdict-pill is-great";
        } else if (ord.user_rating === 3) {
          verdictText = "3★ · Worth doing again";
          verdictCls = "verdict-pill is-ok";
        } else if (ord.user_rating && ord.user_rating <= 2) {
          verdictText = `${ord.user_rating}★ · Skip next time`;
          verdictCls = "verdict-pill is-skip";
        }
        head.appendChild(mk("span", verdictCls, verdictText));
        card.appendChild(head);

        const itemSummary = (ord.items || []).map((it) => `${it.quantity} × ${it.name} (${it.dish_id})`).join(", ");
        if (itemSummary) card.appendChild(mk("div", "history-items", itemSummary));

        if (ord.status !== "CANCELLED") {
          const ratingRow = mk("div", "rating-row");
          const stars = mk("div", "star-picker");
          let selected = ord.user_rating || 0;
          const starBtns = [];
          const paintStars = () => {
            starBtns.forEach((b, idx) => {
              b.classList.toggle("is-filled", idx < selected);
              b.setAttribute("aria-pressed", String(idx + 1 === selected));
            });
          };
          for (let i = 1; i <= 5; i += 1) {
            const sb = mk("button", "star-btn", "★");
            sb.type = "button";
            sb.title = `Rate ${i} star${i === 1 ? "" : "s"}`;
            sb.setAttribute("aria-label", `Rate ${i} star${i === 1 ? "" : "s"}`);
            sb.addEventListener("click", () => {
              selected = i;
              paintStars();
            });
            starBtns.push(sb);
            stars.appendChild(sb);
          }
          paintStars();

          const noteInput = mk("input", "rating-note-input");
          noteInput.type = "text";
          noteInput.maxLength = 280;
          noteInput.placeholder = "Short note (e.g. worth doing again, spicy!)";
          noteInput.value = ord.user_note || "";

          const saveBtn = mk("button", "ghost-btn", ord.user_rating ? "Update" : "Save rating");
          saveBtn.type = "button";
          const savedMsg = mk("span", "muted small-text", "");
          saveBtn.addEventListener("click", async () => {
            if (!selected) {
              savedMsg.textContent = "Pick 1–5 stars first.";
              return;
            }
            saveBtn.disabled = true;
            try {
              await api(`/api/orders/${encodeURIComponent(ord.order_id)}/rating`, {
                method: "POST",
                body: JSON.stringify({ rating: selected, note: noteInput.value.trim() }),
              });
              await loadFavorites();
              await loadOrderHistory();
            } catch (err) {
              savedMsg.textContent = err.message;
            } finally {
              saveBtn.disabled = false;
            }
          });

          ratingRow.appendChild(stars);
          ratingRow.appendChild(noteInput);
          ratingRow.appendChild(saveBtn);
          ratingRow.appendChild(savedMsg);
          card.appendChild(ratingRow);

          if ((ord.items || []).length) {
            const actions = mk("div", "history-actions");
            const reorderBtn = mk("button", "primary-btn", "Order again safely");
            reorderBtn.type = "button";
            reorderBtn.addEventListener("click", () => {
              const dishesText = ord.items.map((it) => `${it.quantity} ${it.name} (${it.dish_id})`).join(", ");
              switchTab("chat");
              el("chat-input").value = `order again safely from ${ord.restaurant_name}: ${dishesText}`;
              el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
            });
            actions.appendChild(reorderBtn);
            card.appendChild(actions);
          }
        }

        list.appendChild(card);
      }
    } catch (err) {
      list.appendChild(mk("p", "alert", err.message));
    }
  }

  for (const btn of document.querySelectorAll("[data-tab]")) {
    btn.addEventListener("click", () => switchTab(btn.getAttribute("data-tab")));
  }
  const refreshOrdersBtn = el("refresh-orders-btn");
  if (refreshOrdersBtn) refreshOrdersBtn.addEventListener("click", () => loadOrderHistory());

  el("new-chat-btn").addEventListener("click", () => startNewChat());
  const traceToggleBtn = el("toggle-trace-btn");
  if (traceToggleBtn) {
    traceToggleBtn.addEventListener("click", () => {
      state.showTrace = !state.showTrace;
      const panel = document.querySelector(".chat-panel");
      if (panel) panel.classList.toggle("show-trace", state.showTrace);
      traceToggleBtn.classList.toggle("active", state.showTrace);
      traceToggleBtn.textContent = state.showTrace ? "Dev trace: On" : "Dev trace: Off";
    });
  }

  el("chat-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const input = el("chat-input");
    const msg = input.value.trim();
    if (!msg || !state.sessionId) return;
    input.value = "";
    appendMessage("user", msg);
    const sendBtn = el("send-btn");
    sendBtn.disabled = true;
    state.pendingCartAction = null;

    const tone = window.ChefGenie && window.ChefGenie.detectTone ? window.ChefGenie.detectTone(msg) : null;
    if (state.chef) {
      if (tone === "happy") {
        state.chef.setState("happy", { immediate: true });
      } else if (tone === "scared") {
        state.chef.setState("scared", { immediate: true });
      } else {
        state.chef.setState("checking", { immediate: true, message: "Checking your order…" });
      }
    }

    const assistantBody = appendMessage("assistant", "");
    const badgesBar = mk("div", "safety-badges hidden");
    assistantBody.parentElement.insertBefore(badgesBar, assistantBody);
    assistantBody.appendChild(mk("span", "typing-shimmer", "Chef Genie is checking…"));
    const liveDetails = mk("details", "trace-box hidden");
    const liveSummary = mk("summary", "", "Tool trace (0)");
    liveDetails.appendChild(liveSummary);
    assistantBody.parentElement.appendChild(liveDetails);
    const liveTrace = [];
    let streamedText = "";
    let lastPreview = null;
    let sawDecline = false;

    const fromInterruption = Boolean(state.nextTurnInterrupted);
    state.nextTurnInterrupted = false;
    const explicitTurnGen = state.nextTurnGen;
    state.nextTurnGen = null;
    const activeVoiceLang = state.voice ? state.voice.getState().lang : "hinglish";
    if (state.chatAbortCtrl) {
      try {
        state.chatAbortCtrl.abort();
      } catch (_e) {
        /* ignore */
      }
    }
    const chatCtrl = new AbortController();
    state.chatAbortCtrl = chatCtrl;
    const myTurnGen =
      state.voice && typeof state.voice.beginTurn === "function"
        ? explicitTurnGen !== null
          ? explicitTurnGen
          : state.voice.beginTurn()
        : 0;
    if (state.voice && state.voice.getState().callActive) {
      state.voice.setCallState("thinking");
    }

    try {
      const res = await fetch(`/api/chat/sessions/${encodeURIComponent(state.sessionId)}/stream`, {
        method: "POST",
        credentials: "same-origin",
        headers: authHeaders({ "Content-Type": "application/json" }),
        signal: chatCtrl.signal,
        body: JSON.stringify({
          message: msg,
          voice_lang: activeVoiceLang,
          interrupted: fromInterruption,
        }),
      });
      if (res.status === 429) {
        const retryAfter = Number(res.headers.get("Retry-After")) || 12;
        assistantBody.textContent = "Too many requests to the model right now. Please wait a moment and retry.";
        renderRateLimitCard(assistantBody.parentElement, retryAfter, msg);
        if (state.chef) state.chef.setState("error", { message: "Rate limit hit — retry shortly." });
        return;
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buf = "";

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += decoder.decode(value, { stream: true });
        const blocks = buf.split("\n\n");
        buf = blocks.pop() || "";
        for (const block of blocks) {
          let eventName = "message";
          let dataRaw = "";
          for (const line of block.split("\n")) {
            if (line.startsWith("event:")) eventName = line.slice(6).trim();
            if (line.startsWith("data:")) dataRaw += line.slice(5).trim();
          }
          if (!dataRaw) continue;
          const payload = JSON.parse(dataRaw);
          if (eventName === "tool_start") {
            if (["search_restaurants", "get_menu", "add_to_cart"].includes(payload.name)) {
              addSafetyBadge(badgesBar, "checking", "Checking constraints");
            }
            if (state.chef) {
              if (payload.name === "search_restaurants" || payload.name === "get_menu") {
                state.chef.setState("checking");
              } else if (payload.name === "place_order") {
                state.chef.setState("sending");
              }
            }
          } else if (eventName === "dishes") {
            recordDishMeta(payload.dishes);
          } else if (eventName === "token") {
            streamedText += payload.text || "";
            renderSafeMarkdown(assistantBody, streamedText);
          } else if (eventName === "tool_call") {
            liveTrace.push(payload);
            liveDetails.classList.remove("hidden");
            liveSummary.textContent = `Tool trace (${liveTrace.length})`;
            const row = mk("div", "trace-item");
            row.appendChild(mk("div", "", `${payload.name}(${JSON.stringify(payload.arguments || {})})`));
            row.appendChild(mk("div", "muted", `${payload.is_error ? "ERROR: " : ""}${payload.result_summary} · ${payload.duration_ms}ms`));
            liveDetails.appendChild(row);

            if (payload.is_error) {
              if (BLOCKED_ERROR_CODES.has(payload.error_code)) {
                sawDecline = true;
                addSafetyBadge(badgesBar, "blocked", `Blocked: ${payload.error_code.replace(/_/g, " ").toLowerCase()}`);
                if (state.chef) state.chef.setState("declining", { message: payload.result_summary });
              } else if (state.chef) {
                state.chef.setState("error", { message: payload.result_summary });
              }
            } else if (payload.name === "search_restaurants" || payload.name === "get_menu") {
              addSafetyBadge(badgesBar, "safe", "Safe options checked");
            } else if (payload.name === "add_to_cart") {
              state.pendingCartAction = payload.action || "add";
              const isEdit = ["swap", "update", "remove"].includes(state.pendingCartAction);
              if (state.chef) {
                state.chef.setState(isEdit ? "correcting" : "writing", {
                  message: payload.result_summary,
                });
              }
            }
          } else if (eventName === "cart") {
            const isEdit = ["swap", "update", "remove"].includes(state.pendingCartAction);
            renderCart(payload, { showRemoved: isEdit });
            state.pendingCartAction = null;
          } else if (eventName === "preview") {
            lastPreview = payload;
            if (state.chef) {
              if (payload.requires_high_value_confirmation) {
                state.chef.setState("double_checking");
              } else {
                state.chef.setState("reading_back");
              }
            }
          } else if (eventName === "order") {
            appendLiveOrderCard(payload);
            renderCart(null);
            loadFavorites();
          } else if (eventName === "error") {
            const msg = payload.message || "Upstream model error.";
            if (payload.code === "LLM_RATE_LIMITED" || payload.status_code === 429) {
              renderRateLimitCard(assistantBody.parentElement, 20, msg);
            } else {
              assistantBody.textContent = `Error: ${msg}`;
            }
            if (state.chef) state.chef.setState("error", { message: msg });
          } else if (eventName === "done") {
            if (Array.isArray(payload.dishes)) recordDishMeta(payload.dishes);
            const finalReply = payload.reply || streamedText;
            renderSafeMarkdown(assistantBody, finalReply);
            if (!liveTrace.length && payload.trace && payload.trace.length) {
              liveDetails.classList.remove("hidden");
              liveSummary.textContent = `Tool trace (${payload.trace.length})`;
              for (const item of payload.trace) {
                const row = mk("div", "trace-item");
                row.appendChild(mk("div", "", `${item.name}(${JSON.stringify(item.arguments || {})})`));
                row.appendChild(mk("div", "muted", `${item.is_error ? "ERROR: " : ""}${item.result_summary} · ${item.duration_ms}ms`));
                liveDetails.appendChild(row);
              }
            }
            const activePreview = payload.preview || lastPreview;
            renderPreviewCard(activePreview, payload.state);
            const speechReply = payload.speech_text || finalReply;
            if (state.voice && speechReply) {
              state.voice.speak(speechReply, { turnGen: myTurnGen });
            }
            if (state.chef && !payload.order) {
              if (payload.state === "AWAITING_HIGH_VALUE") {
                state.chef.setState("double_checking");
              } else if (payload.state === "AWAITING_CONFIRM") {
                state.chef.setState("reading_back");
              } else if (!sawDecline && payload.state === "BROWSING" && /\?\s*$/.test(finalReply.trim())) {
                state.chef.setState("asking");
              } else if (!sawDecline && liveTrace.length === 0) {
                state.chef.setState("idle");
              }
            }
          }
        }
      }
      el("chat-messages").scrollTop = el("chat-messages").scrollHeight;
    } catch (err) {
      if (err && err.name === "AbortError") {
        assistantBody.textContent = streamedText
          ? `${streamedText} (interrupted)`
          : "(Interrupted — listening to your new request.)";
      } else {
        assistantBody.textContent = `Error: ${err.message}`;
        if (state.chef) state.chef.setState("error", { message: err.message });
      }
    } finally {
      if (state.chatAbortCtrl === chatCtrl) state.chatAbortCtrl = null;
      sendBtn.disabled = false;
      if (state.voice && state.voice.getState().callActive && !state.voice.getState().speaking) {
        if (typeof state.voice.resumeListeningIfCall === "function") {
          window.setTimeout(() => state.voice.resumeListeningIfCall(), 80);
        }
      }
    }
  });

  el("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const allergens = el("profile-allergens").value.split(",").map((s) => s.trim()).filter(Boolean);
    const budgetRaw = el("profile-budget").value.trim();
    const msgBox = el("profile-msg");
    try {
      const updated = await api("/api/profile", {
        method: "PUT",
        body: JSON.stringify({
          city: el("profile-city").value,
          diet: el("profile-diet").value,
          allergens,
          default_budget: budgetRaw ? Number(budgetRaw) : null,
          clear_default_budget: !budgetRaw,
          address: el("profile-address").value,
        }),
      });
      state.profile = updated;
      fillProfileForm(updated);
      msgBox.textContent = updated.untracked_warning || "Profile saved.";
      msgBox.classList.remove("hidden");
    } catch (err) {
      msgBox.textContent = err.message;
      msgBox.classList.remove("hidden");
    }
  });

  el("token-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const created = await api("/api/tokens", {
      method: "POST",
      body: JSON.stringify({ name: fd.get("name"), ttl_days: 30 }),
    });
    const box = el("new-token-box");
    box.textContent = `Copy now (shown once): ${created.token}`;
    box.classList.remove("hidden");
    await loadTokens();
  });

  // Mount shared Chef Genie head logo & stages
  const brandSlot = el("brand-chef-logo");
  if (brandSlot && window.ChefGenie) {
    brandSlot.appendChild(window.ChefGenie.createHeadLogo(40));
  }
  if (window.ChefGenie) {
    const authStage = el("auth-chef-stage");
    if (authStage) {
      state.authChef = window.ChefGenie.mount(authStage, { showNotepad: false });
      state.authChef.setState("greeting", { immediate: true, announce: false });
    }
    const chatStage = el("chef-stage");
    if (chatStage) {
      state.chef = window.ChefGenie.mount(chatStage, { compact: true, showNotepad: true });
      state.chef.setState("greeting", { immediate: true, announce: false });
    }
  }

  if (window.GenieSeJankari) {
    state.jankari = window.GenieSeJankari.create({
      apiFetch: api,
      pickPhoto: pickCategoryPhoto,
      onAddToCart: async (item) => {
        try {
          const cart = await api("/api/cart/items", {
            method: "POST",
            body: JSON.stringify({ dish_id: item.dish_id, quantity: 1, mode: "add" }),
          });
          renderCart(cart);
        } catch (err) {
          if (String(err && err.message).includes("OTHER_RESTAURANT_IN_CART")) {
            const ok = window.confirm(
              `Your cart has items from another restaurant. Replace it with ${item.name} from ${item.restaurant_name}?`
            );
            if (!ok) return;
            const cart = await api("/api/cart/items", {
              method: "POST",
              body: JSON.stringify({
                dish_id: item.dish_id,
                quantity: 1,
                mode: "add",
                clear_other_restaurant: true,
              }),
            });
            renderCart(cart);
          } else {
            throw err;
          }
        }
        const toast = el("jankari-toast");
        if (toast) {
          toast.textContent = `Added 1 × ${item.name} (₹${item.price}) to your cart. Review & confirm in Genie Studio — no order placed yet.`;
          toast.classList.remove("hidden");
        }
      },
    });
  }

  // Voice ordering setup (Web Speech API, en-IN / hi-IN, text fallback safe).
  // Voice strictly feeds #chat-form — NEVER bypasses preview or "yes" confirmation.
  if (window.TwiggyVoice) {
    const micBtn = el("mic-btn");
    const langBtn = el("voice-lang-btn");
    const replyBtn = el("voice-reply-btn");
    const stopBtn = el("voice-stop-btn");
    const voiceSendBtn = el("voice-send-btn");
    const voiceStatePill = el("voice-state-pill");
    const voiceStatus = el("voice-status");
    let wasVoiceListening = false;

    state.voice = window.TwiggyVoice.create({
      serverSpeak: async ({ text, lang, signal }) => {
        if (!state.profile && !state.evalToken) {
          throw new Error("Sign in to use server TTS.");
        }
        return fetch("/api/voice/speak", {
          method: "POST",
          credentials: "same-origin",
          headers: authHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ text, lang }),
          signal,
        });
      },
      onInterrupt: () => {
        if (state.chatAbortCtrl) {
          try {
            state.chatAbortCtrl.abort();
          } catch (_e) {
            /* ignore */
          }
          state.chatAbortCtrl = null;
        }
      },
      fallbackTranscribe: async ({ audioBase64, mimeType, lang, signal }) => {
        if (!state.profile && !state.evalToken) {
          throw new Error("Start Quick Try or log in first to use voice input.");
        }
        const resp = await fetch("/api/voice/transcribe", {
          method: "POST",
          headers: authHeaders({ "Content-Type": "application/json" }),
          credentials: "same-origin",
          signal,
          body: JSON.stringify({
            audio_base64: audioBase64,
            mime_type: mimeType,
            lang,
          }),
        });
        let data = {};
        try {
          data = await resp.json();
        } catch (_e) {
          data = {};
        }
        if (!resp.ok) {
          if (resp.status === 401 || resp.status === 403) {
            throw new Error("Session expired — log in or start Quick Try to use voice.");
          }
          if (resp.status === 429) {
            throw new Error("Voice transcription is busy right now — wait a moment or type below.");
          }
          if (resp.status === 413) {
            throw new Error("Recording was too long — keep it under 16 seconds.");
          }
          if (resp.status === 503) {
            throw new Error("Server voice transcription isn't configured — type below.");
          }
          throw new Error(
            (data && typeof data.detail === "string" && data.detail.replace(/^[A-Z_]+:\s*/, "")) ||
              "Could not transcribe audio — try again or type below."
          );
        }
        return data;
      },
      onFinal: (text, meta = {}) => {
        state.nextTurnInterrupted = Boolean(meta && meta.interrupted);
        state.nextTurnGen = meta && typeof meta.turnGen === "number" ? meta.turnGen : null;
        el("chat-input").value = text;
        if (voiceStatus) voiceStatus.textContent = `Heard: "${text}"`;
        el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
      },
      onStateChange: (vs) => {
        if (micBtn) {
          micBtn.classList.toggle("is-listening", Boolean(vs.callActive || vs.listening));
          micBtn.textContent = vs.callActive ? "End" : "Talk";
          micBtn.setAttribute("aria-pressed", String(Boolean(vs.callActive)));
          micBtn.disabled = !vs.sttSupported;
          if (!vs.sttSupported) micBtn.title = "Voice input not supported in this browser — type instead";
          else if (vs.callActive) micBtn.title = "End hands-free voice call (Esc)";
          else micBtn.title = "Start hands-free voice call (Hinglish / हिन्दी / English)";
        }
        if (voiceStatePill) {
          const st = vs.callState || "idle";
          voiceStatePill.classList.toggle("hidden", st === "idle");
          voiceStatePill.classList.toggle("is-listening", st === "listening");
          voiceStatePill.classList.toggle("is-thinking", st === "thinking");
          voiceStatePill.classList.toggle("is-speaking", st === "speaking");
          voiceStatePill.textContent =
            st === "listening" ? "Listening" : st === "thinking" ? "Thinking" : st === "speaking" ? "Speaking" : "Idle";
        }
        if (langBtn) langBtn.textContent = vs.langLabel || vs.lang;
        if (replyBtn) {
          replyBtn.classList.toggle("is-on", vs.replyEnabled);
          replyBtn.textContent = vs.replyEnabled ? "Voice reply: On" : "Voice reply: Off";
          replyBtn.setAttribute("aria-pressed", String(vs.replyEnabled));
          replyBtn.disabled = !vs.ttsSupported;
        }
        if (stopBtn) stopBtn.classList.toggle("hidden", !vs.speaking);
        if (voiceSendBtn) voiceSendBtn.classList.toggle("hidden", !vs.listening);
        if (voiceStatus) {
          if (vs.error) voiceStatus.textContent = vs.error;
          else if (vs.callState === "thinking" || vs.transcribing) {
            voiceStatus.textContent = vs.notice || "Thinking…";
          } else if (vs.speaking) voiceStatus.textContent = vs.notice || "Chef Genie is speaking… speak anytime to interrupt.";
          else if (vs.listening) {
            voiceStatus.textContent = vs.notice || `Listening (${vs.langLabel || vs.lang})…`;
          } else if (!vs.sttSupported) voiceStatus.textContent = "Voice input unavailable in this browser — type anytime.";
          else if (vs.notice) voiceStatus.textContent = vs.notice;
          else if (vs.error === null) voiceStatus.textContent = "";
        }
        if (state.chef) {
          if (vs.listening) {
            wasVoiceListening = true;
            state.chef.setState("listening", {
              immediate: true,
              message: `Listening (${vs.langLabel || vs.lang})…`,
            });
          } else if (wasVoiceListening) {
            wasVoiceListening = false;
            if (vs.error) {
              state.chef.setState("error", { immediate: true, message: vs.error });
            } else if (vs.callState === "thinking" || vs.transcribing) {
              state.chef.setState("checking", {
                immediate: true,
                message: vs.notice || "Thinking…",
              });
            } else if (vs.speaking) {
              state.chef.setState("reading_back", {
                immediate: true,
                message: vs.notice || "Speaking…",
              });
            } else {
              state.chef.setState("idle", { immediate: true, message: "Ready when you are." });
            }
          }
        }
      },
    });

    const initialVs = state.voice.getState();
    if (replyBtn) {
      replyBtn.classList.toggle("is-on", initialVs.replyEnabled);
      replyBtn.textContent = initialVs.replyEnabled ? "Voice reply: On" : "Voice reply: Off";
      replyBtn.setAttribute("aria-pressed", String(initialVs.replyEnabled));
      replyBtn.disabled = !initialVs.ttsSupported;
    }
    if (langBtn) langBtn.textContent = initialVs.langLabel || initialVs.lang;
    if (micBtn && !initialVs.sttSupported) {
      micBtn.disabled = true;
      if (voiceStatus) voiceStatus.textContent = "Voice input unavailable in this browser — type anytime.";
    }

    if (micBtn) micBtn.addEventListener("click", () => state.voice.toggleListening());
    if (langBtn) langBtn.addEventListener("click", () => state.voice.toggleLang());
    if (replyBtn) replyBtn.addEventListener("click", () => state.voice.toggleReply());
    if (stopBtn) stopBtn.addEventListener("click", () => state.voice.stopSpeaking());
    if (voiceSendBtn) {
      voiceSendBtn.addEventListener("click", () => {
        if (typeof state.voice.sendNow === "function") state.voice.sendNow();
        else state.voice.stopListening();
      });
    }
    document.addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") {
        if (typeof state.voice.cancelListening === "function") state.voice.cancelListening();
        else state.voice.stopListening();
        state.voice.stopSpeaking();
      }
    });
  }

  const nextQuoteBtn = el("quote-next-btn");
  if (nextQuoteBtn) {
    nextQuoteBtn.addEventListener("click", () => {
      quoteIdx = (quoteIdx + 1) % ORDER_QUOTES.length;
      showQuoteAt(quoteIdx, true);
    });
  }
  try {
    applyTheme(localStorage.getItem(THEME_KEY) || "dark");
  } catch (_e) {
    applyTheme("dark");
  }
  renderBorderPizzas();
  initSpotlight();
  bootstrapSession();
})();
