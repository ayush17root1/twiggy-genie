/* Genie Se Jankari — standalone tab controller (zero AI/voice required, textContent-only DOM).
 * Includes original blue Chef Genie full-screen greeting, IST time-of-day chips,
 * Calorie-based picks, Open-Meteo Weather picks, and animated Spin-the-Wheel.
 */
(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const WHEEL_COLORS = [
    "#0284c7",
    "#ea580c",
    "#16a34a",
    "#9333ea",
    "#db2777",
    "#d97706",
    "#0891b2",
    "#4f46e5",
  ];

  function el(id) {
    return document.getElementById(id);
  }

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function mk(tag, cls, text) {
    const node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function mkSvg(tag, attrs = {}, parent = null) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    if (parent) parent.appendChild(node);
    return node;
  }

  function buildBlueChefGenieSvg() {
    const svg = mkSvg("svg", {
      viewBox: "0 0 360 360",
      class: "jankari-intro-svg",
      "aria-hidden": "true",
    });

    const defs = mkSvg("defs", {}, svg);
    const skinGrad = mkSvg("radialGradient", { id: "jgSkin", cx: "45%", cy: "35%", r: "65%" }, defs);
    mkSvg("stop", { offset: "0%", "stop-color": "#7dd3fc" }, skinGrad);
    mkSvg("stop", { offset: "55%", "stop-color": "#0ea5e9" }, skinGrad);
    mkSvg("stop", { offset: "100%", "stop-color": "#0369a1" }, skinGrad);

    const potGrad = mkSvg("linearGradient", { id: "jgPot", x1: "0%", y1: "0%", x2: "0%", y2: "100%" }, defs);
    mkSvg("stop", { offset: "0%", "stop-color": "#334155" }, potGrad);
    mkSvg("stop", { offset: "100%", "stop-color": "#0f172a" }, potGrad);

    const smokeGrad = mkSvg("linearGradient", { id: "jgSmoke", x1: "0%", y1: "100%", x2: "0%", y2: "0%" }, defs);
    mkSvg("stop", { offset: "0%", "stop-color": "#38bdf8", "stop-opacity": "0.95" }, smokeGrad);
    mkSvg("stop", { offset: "55%", "stop-color": "#bae6fd", "stop-opacity": "0.85" }, smokeGrad);
    mkSvg("stop", { offset: "100%", "stop-color": "#f0f9ff", "stop-opacity": "0.7" }, smokeGrad);

    // Subtle sparkles around the genie
    const sp1 = mkSvg("path", {
      d: "M58 92 l4 -12 4 12 12 4 -12 4 -4 12 -4 -12 -12 -4 z",
      fill: "#fde047",
      class: "jg-sparkle",
    }, svg);
    void sp1;
    mkSvg("path", {
      d: "M304 114 l3 -10 3 10 10 3 -10 3 -3 10 -3 -10 -10 -3 z",
      fill: "#bae6fd",
      class: "jg-sparkle is-delay",
    }, svg);
    mkSvg("circle", { cx: "76", cy: "178", r: "5", fill: "#7dd3fc", class: "jg-sparkle is-delay" }, svg);
    mkSvg("circle", { cx: "292", cy: "194", r: "4", fill: "#fde047", class: "jg-sparkle" }, svg);

    // Swirling smoke rising from the cooking pot
    const smokeG = mkSvg("g", { class: "jg-smoke-puff" }, svg);
    mkSvg("path", {
      d: "M156 300 C130 282, 138 258, 180 250 C222 258, 230 282, 204 300 Z",
      fill: "url(#jgSmoke)",
    }, smokeG);
    mkSvg("ellipse", { cx: "180", cy: "268", rx: "48", ry: "18", fill: "#e0f2fe", opacity: "0.75" }, smokeG);
    mkSvg("ellipse", { cx: "148", cy: "282", rx: "22", ry: "12", fill: "#bae6fd", opacity: "0.8" }, smokeG);
    mkSvg("ellipse", { cx: "212", cy: "282", rx: "22", ry: "12", fill: "#bae6fd", opacity: "0.8" }, smokeG);

    // Dark handi cooking pot with warm brass rim
    const potG = mkSvg("g", {}, svg);
    mkSvg("ellipse", { cx: "180", cy: "338", rx: "56", ry: "9", fill: "rgba(0,0,0,0.42)" }, potG);
    mkSvg("path", {
      d: "M126 304 Q118 338 180 340 Q242 338 234 304 Z",
      fill: "url(#jgPot)",
      stroke: "#d97706",
      "stroke-width": "2.5",
    }, potG);
    mkSvg("ellipse", { cx: "180", cy: "304", rx: "54", ry: "10", fill: "#1e293b", stroke: "#f59e0b", "stroke-width": "3" }, potG);
    mkSvg("rect", { x: "110", y: "302", width: "16", height: "7", rx: "3.5", fill: "#d97706" }, potG);
    mkSvg("rect", { x: "234", y: "302", width: "16", height: "7", rx: "3.5", fill: "#d97706" }, potG);

    // Original bobbing Blue Chef Genie body
    const bodyG = mkSvg("g", { class: "jg-float-body" }, svg);

    // Lower tapering smoke-tail into the cloud
    mkSvg("path", {
      d: "M142 232 C142 256, 160 272, 180 272 C200 272, 218 256, 218 232 Z",
      fill: "url(#jgSkin)",
    }, bodyG);

    // Left waving arm
    const waveArm = mkSvg("g", { class: "jg-wave-arm" }, bodyG);
    mkSvg("path", {
      d: "M128 190 Q96 178 86 150",
      stroke: "#ffffff",
      "stroke-width": "24",
      "stroke-linecap": "round",
      fill: "none",
    }, waveArm);
    mkSvg("circle", { cx: "82", cy: "146", r: "14", fill: "url(#jgSkin)" }, waveArm);
    mkSvg("path", {
      d: "M74 138 Q82 128 91 138",
      stroke: "#0369a1",
      "stroke-width": "2",
      fill: "none",
    }, waveArm);

    // Right arm holding gleaming ladle
    const ladleArm = mkSvg("g", { class: "jg-ladle-arm" }, bodyG);
    mkSvg("path", {
      d: "M232 190 Q264 180 274 156",
      stroke: "#ffffff",
      "stroke-width": "24",
      "stroke-linecap": "round",
      fill: "none",
    }, ladleArm);
    // Steel ladle shaft & bowl
    mkSvg("line", { x1: "276", y1: "160", x2: "296", y2: "96", stroke: "#cbd5e1", "stroke-width": "6", "stroke-linecap": "round" }, ladleArm);
    mkSvg("ellipse", { cx: "297", cy: "94", rx: "18", ry: "10", fill: "#94a3b8", stroke: "#e2e8f0", "stroke-width": "2" }, ladleArm);
    mkSvg("ellipse", { cx: "297", cy: "92", rx: "12", ry: "5", fill: "#f59e0b" }, ladleArm);
    mkSvg("circle", { cx: "275", cy: "152", r: "14", fill: "url(#jgSkin)" }, ladleArm);

    // White double-breasted chef's coat
    mkSvg("path", {
      d: "M122 178 Q180 162 238 178 L226 244 Q180 256 134 244 Z",
      fill: "#f8fafc",
      stroke: "#cbd5e1",
      "stroke-width": "2.5",
    }, bodyG);
    // Coat fold & terracotta buttons
    mkSvg("path", { d: "M162 174 L162 246", stroke: "#e2e8f0", "stroke-width": "2" }, bodyG);
    mkSvg("path", { d: "M198 174 L198 246", stroke: "#e2e8f0", "stroke-width": "2" }, bodyG);
    for (const cy of [196, 214, 232]) {
      mkSvg("circle", { cx: "162", cy, r: "4", fill: "#e6511e" }, bodyG);
      mkSvg("circle", { cx: "198", cy, r: "4", fill: "#e6511e" }, bodyG);
    }
    // Saffron chef neckerchief
    mkSvg("path", {
      d: "M150 170 Q180 186 210 170 L180 198 Z",
      fill: "#f59e0b",
      stroke: "#d97706",
      "stroke-width": "1.5",
    }, bodyG);

    // Friendly round blue head & rounded ears
    mkSvg("circle", { cx: "130", cy: "126", r: "13", fill: "url(#jgSkin)" }, bodyG);
    mkSvg("circle", { cx: "230", cy: "126", r: "13", fill: "url(#jgSkin)" }, bodyG);
    mkSvg("ellipse", { cx: "180", cy: "126", rx: "48", ry: "46", fill: "url(#jgSkin)" }, bodyG);
    // Rosy warm cheeks
    mkSvg("ellipse", { cx: "152", cy: "136", rx: "9", ry: "6", fill: "#fb7185", opacity: "0.45" }, bodyG);
    mkSvg("ellipse", { cx: "208", cy: "136", rx: "9", ry: "6", fill: "#fb7185", opacity: "0.45" }, bodyG);
    // Sparkling friendly eyes & eyebrows
    mkSvg("path", { d: "M154 110 Q164 103 172 109", stroke: "#0c4a6e", "stroke-width": "3.5", "stroke-linecap": "round", fill: "none" }, bodyG);
    mkSvg("path", { d: "M188 109 Q196 103 206 110", stroke: "#0c4a6e", "stroke-width": "3.5", "stroke-linecap": "round", fill: "none" }, bodyG);
    mkSvg("circle", { cx: "163", cy: "123", r: "6.5", fill: "#0f172a" }, bodyG);
    mkSvg("circle", { cx: "197", cy: "123", r: "6.5", fill: "#0f172a" }, bodyG);
    mkSvg("circle", { cx: "165.5", cy: "120.5", r: "2.3", fill: "#ffffff" }, bodyG);
    mkSvg("circle", { cx: "199.5", cy: "120.5", r: "2.3", fill: "#ffffff" }, bodyG);
    // Cute nose & big friendly smile
    mkSvg("path", { d: "M177 128 Q180 135 184 128", stroke: "#0369a1", "stroke-width": "2.4", "stroke-linecap": "round", fill: "none" }, bodyG);
    mkSvg("path", { d: "M160 143 Q180 162 200 143 Q180 148 160 143 Z", fill: "#ffffff", stroke: "#0c4a6e", "stroke-width": "2" }, bodyG);

    // Tall pleated white chef's toque hat
    const hatG = mkSvg("g", {}, bodyG);
    mkSvg("circle", { cx: "148", cy: "62", r: "24", fill: "#ffffff" }, hatG);
    mkSvg("circle", { cx: "180", cy: "50", r: "29", fill: "#ffffff" }, hatG);
    mkSvg("circle", { cx: "212", cy: "62", r: "24", fill: "#ffffff" }, hatG);
    mkSvg("rect", {
      x: "140",
      y: "66",
      width: "80",
      height: "28",
      rx: "6",
      fill: "#f8fafc",
      stroke: "#cbd5e1",
      "stroke-width": "2",
    }, hatG);
    mkSvg("line", { x1: "162", y1: "70", x2: "162", y2: "90", stroke: "#e2e8f0", "stroke-width": "2" }, hatG);
    mkSvg("line", { x1: "180", y1: "70", x2: "180", y2: "90", stroke: "#e2e8f0", "stroke-width": "2" }, hatG);
    mkSvg("line", { x1: "198", y1: "70", x2: "198", y2: "90", stroke: "#e2e8f0", "stroke-width": "2" }, hatG);

    return svg;
  }

  function createController(deps = {}) {
    const apiFetch = deps.apiFetch;
    const pickPhoto = deps.pickPhoto || (() => null);
    const onAddToCart = deps.onAddToCart;

    let activeSlot = "evening";
    let metaCache = null;
    let calorieLimit = 500;
    let calorieBudget = "";
    let wheelVegOnly = false;
    let wheelBudget = "";
    let wheelItems = [];
    let wheelExcludeIds = [];
    let wheelRotation = 0;
    let wheelSpinning = false;
    let lastWheelWinner = null;
    let lastWeatherQuery = { city: "", lat: null, lng: null };
    let wired = false;

    function showIntro(meta) {
      const existing = el("jankari-intro-overlay");
      if (existing) existing.remove();

      const overlay = mk("div", "jankari-intro");
      overlay.id = "jankari-intro-overlay";
      overlay.setAttribute("role", "dialog");
      overlay.setAttribute("aria-modal", "true");
      overlay.setAttribute("aria-label", "Genie Se Jankari greeting");

      const badge = mk("div", "jankari-intro-badge", `Genie Se Jankari · ${meta.ist_time || "IST"}`);
      overlay.appendChild(badge);

      const svgWrap = mk("div", "jankari-intro-svg-wrap");
      svgWrap.appendChild(buildBlueChefGenieSvg());
      overlay.appendChild(svgWrap);

      const slotMeta = (meta.slots || []).find((s) => s.id === activeSlot);
      const greeting = (slotMeta && slotMeta.greeting) || meta.greeting || "Good evening! Kya khaana hai aaj?";
      overlay.appendChild(mk("h2", "jankari-intro-title", greeting));
      overlay.appendChild(
        mk(
          "p",
          "jankari-intro-sub",
          "Calorie picks, live weather craving ideas & a lucky food wheel — zero waiting, real menu items."
        )
      );
      const cta = mk("button", "jankari-intro-cta", "Tap to continue");
      cta.type = "button";
      overlay.appendChild(cta);

      const dismiss = () => {
        if (overlay.classList.contains("is-closing")) return;
        overlay.classList.add("is-closing");
        window.setTimeout(() => overlay.remove(), 260);
      };
      cta.addEventListener("click", (ev) => {
        ev.stopPropagation();
        dismiss();
      });
      overlay.addEventListener("click", dismiss);
      document.body.appendChild(overlay);
      cta.focus();
    }

    function renderDishRow(item, opts = {}) {
      const row = mk("div", "jankari-dish-row");
      const img = document.createElement("img");
      img.className = "jankari-dish-img";
      img.alt = item.name;
      const src = pickPhoto(item.name, item.cuisine);
      if (src) img.src = src;
      row.appendChild(img);

      const info = mk("div", "");
      info.appendChild(mk("div", "jankari-dish-name", item.name));
      const nutrText =
        item.nutrition_status === "estimated"
          ? `~${item.calories_est} kcal · ~${item.protein_g_est}g protein (est.)`
          : "Nutrition unavailable";
      const isClosedPreview = item.is_open_now === false;
      const openNote = isClosedPreview && item.open_hours ? ` · Opens ${item.open_hours}` : "";
      const metaLine = opts.showNutrition
        ? `₹${item.price} · ${nutrText} · ${item.restaurant_name}${openNote}`
        : `₹${item.price} · ${item.restaurant_name} · ${item.eta_minutes} min${openNote}`;
      info.appendChild(mk("div", "jankari-dish-meta", metaLine));
      if (opts.showWhy && item.why) {
        info.appendChild(mk("div", "jankari-dish-why", item.why));
      }
      row.appendChild(info);

      const btn = mk("button", "jankari-add-btn", isClosedPreview ? "Opens later" : "Add to cart");
      btn.type = "button";
      if (isClosedPreview) {
        btn.disabled = true;
        btn.title = item.open_hours ? `Kitchen open hours: ${item.open_hours} IST` : "Kitchen is closed right now";
      } else {
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          btn.textContent = "Adding…";
          try {
            await onAddToCart(item);
            btn.textContent = "Added!";
            window.setTimeout(() => {
              btn.textContent = "Add to cart";
              btn.disabled = false;
            }, 1200);
          } catch (err) {
            btn.textContent = "Add to cart";
            btn.disabled = false;
            const statusEl = el("jankari-toast");
            if (statusEl) {
              statusEl.textContent = err && err.message ? err.message : "Could not add to cart.";
              statusEl.classList.remove("hidden");
            }
          }
        });
      }
      row.appendChild(btn);
      return row;
    }

    function renderChips() {
      const host = el("jankari-time-chips");
      if (!host || !metaCache) return;
      clear(host);
      for (const s of metaCache.slots || []) {
        const btn = mk("button", `jankari-chip${s.id === activeSlot ? " is-active" : ""}`);
        btn.type = "button";
        btn.setAttribute("aria-pressed", String(s.id === activeSlot));
        btn.appendChild(mk("span", "", s.label));
        btn.appendChild(mk("span", "jankari-chip-hours", `(${s.hours})`));
        btn.addEventListener("click", () => {
          activeSlot = s.id;
          renderChips();
          loadAllCards();
        });
        host.appendChild(btn);
      }
    }

    async function loadCalories() {
      const host = el("jankari-cal-list");
      const msgHost = el("jankari-cal-msg");
      if (!host) return;
      clear(host);
      if (msgHost) msgHost.textContent = "Finding matching dishes…";
      const qs = new URLSearchParams({
        calorie_limit: String(Math.max(50, Number(calorieLimit) || 500)),
        time_slot: activeSlot,
      });
      if (String(calorieBudget).trim() !== "" && Number(calorieBudget) > 0) {
        qs.set("budget", String(Number(calorieBudget)));
      }
      try {
        const data = await apiFetch(`/api/jankari/calories?${qs.toString()}`);
        clear(host);
        if (msgHost) {
          msgHost.textContent = data.message || data.disclaimer || "";
          msgHost.classList.toggle("is-warn", Boolean(data.preview_only) || !data.items || !data.items.length);
        }
        for (const item of data.items || []) {
          host.appendChild(renderDishRow(item, { showNutrition: true }));
        }
      } catch (err) {
        if (msgHost) {
          msgHost.textContent = err.message || "Could not load calorie suggestions.";
          msgHost.classList.add("is-warn");
        }
      }
    }

    async function loadWeather(override = null) {
      const host = el("jankari-wx-list");
      const pill = el("jankari-wx-summary");
      const msgHost = el("jankari-wx-msg");
      if (!host) return;
      if (override) lastWeatherQuery = override;

      clear(host);
      if (msgHost) msgHost.textContent = "Checking weather…";

      const qs = new URLSearchParams({ time_slot: activeSlot });
      if (lastWeatherQuery.lat !== null && lastWeatherQuery.lng !== null) {
        qs.set("lat", String(lastWeatherQuery.lat));
        qs.set("lng", String(lastWeatherQuery.lng));
      } else if (lastWeatherQuery.city && lastWeatherQuery.city.trim()) {
        qs.set("city", lastWeatherQuery.city.trim());
      }

      try {
        const data = await apiFetch(`/api/jankari/weather?${qs.toString()}`);
        if (pill) {
          clear(pill);
          const wx = data.weather || {};
          if (wx.ok) {
            pill.classList.remove("hidden");
            const left = mk("div", "");
            left.appendChild(mk("strong", "", wx.city_label || "Your area"));
            left.appendChild(mk("div", "muted small-text", wx.condition || ""));
            pill.appendChild(left);
            pill.appendChild(mk("div", "jankari-temp", `${wx.temp_c}°C`));
          } else {
            pill.classList.add("hidden");
          }
        }
        if (msgHost) {
          msgHost.textContent = data.notice || data.message || "";
          msgHost.classList.toggle(
            "is-warn",
            Boolean(data.preview_only) ||
              Boolean(data.weather && data.weather.fallback_used && data.notice)
          );
        }
        clear(host);
        for (const item of data.items || []) {
          host.appendChild(renderDishRow(item, { showWhy: true }));
        }
      } catch (err) {
        if (msgHost) {
          msgHost.textContent = err.message || "Could not load weather suggestions.";
          msgHost.classList.add("is-warn");
        }
      }
    }

    function drawWheel(items) {
      const svg = el("jankari-wheel-svg");
      if (!svg) return;
      clear(svg);
      if (!items || !items.length) {
        mkSvg("circle", { cx: "150", cy: "150", r: "140", fill: "#1e293b", stroke: "#334155", "stroke-width": "4" }, svg);
        const t = mkSvg("text", { x: "150", y: "154", "text-anchor": "middle", fill: "#94a3b8", "font-size": "14" }, svg);
        t.textContent = "No items";
        return;
      }

      const cx = 150;
      const cy = 150;
      const r = 142;
      const n = items.length;
      const sliceDeg = 360 / n;

      items.forEach((item, idx) => {
        const startRad = ((idx * sliceDeg - 90) * Math.PI) / 180;
        const endRad = (((idx + 1) * sliceDeg - 90) * Math.PI) / 180;
        const x1 = cx + r * Math.cos(startRad);
        const y1 = cy + r * Math.sin(startRad);
        const x2 = cx + r * Math.cos(endRad);
        const y2 = cy + r * Math.sin(endRad);
        const largeArc = sliceDeg > 180 ? 1 : 0;
        const pathD = `M ${cx} ${cy} L ${x1} ${y1} A ${r} ${r} 0 ${largeArc} 1 ${x2} ${y2} Z`;
        mkSvg("path", {
          d: pathD,
          fill: WHEEL_COLORS[idx % WHEEL_COLORS.length],
          stroke: "#0f172a",
          "stroke-width": "2.5",
        }, svg);

        const midDeg = idx * sliceDeg + sliceDeg / 2;
        const label = item.base_name.length > 15 ? `${item.base_name.slice(0, 14)}…` : item.base_name;
        const txt = mkSvg("text", {
          x: cx + 92,
          y: cy + 4,
          fill: "#ffffff",
          "font-size": "10.5",
          "font-weight": "700",
          "text-anchor": "middle",
          transform: `rotate(${midDeg - 90} ${cx} ${cy})`,
        }, svg);
        txt.textContent = label;
      });

      mkSvg("circle", { cx, cy, r: "22", fill: "#f8fafc", stroke: "#f59e0b", "stroke-width": "5" }, svg);
      const hubTxt = mkSvg("text", {
        x: cx,
        y: cy + 4,
        "text-anchor": "middle",
        fill: "#0f172a",
        "font-size": "9",
        "font-weight": "800",
      }, svg);
      hubTxt.textContent = "SPIN";
    }

    function renderWheelResult(item) {
      const box = el("jankari-wheel-result");
      if (!box) return;
      clear(box);
      if (!item) {
        box.classList.add("hidden");
        return;
      }
      box.classList.remove("hidden");
      box.appendChild(mk("div", "small-text muted", "The wheel picked:"));
      box.appendChild(renderDishRow(item, { showNutrition: true }));
    }

    async function loadWheel({ autoSpin = false } = {}) {
      const msgHost = el("jankari-wheel-msg");
      const spinBtn = el("jankari-spin-btn");
      const qs = new URLSearchParams({
        time_slot: activeSlot,
        veg_only: String(wheelVegOnly),
      });
      if (String(wheelBudget).trim() !== "" && Number(wheelBudget) > 0) {
        qs.set("budget", String(Number(wheelBudget)));
      }
      for (const id of wheelExcludeIds.slice(-6)) qs.append("exclude_ids", id);

      try {
        const data = await apiFetch(`/api/jankari/wheel?${qs.toString()}`);
        wheelItems = data.items || [];
        if (!wheelItems.length && wheelExcludeIds.length) {
          wheelExcludeIds = [];
          return loadWheel({ autoSpin });
        }
        drawWheel(wheelItems);
        if (msgHost) {
          msgHost.textContent = data.message || `${wheelItems.length} real safe dishes on the wheel.`;
          msgHost.classList.toggle("is-warn", Boolean(data.preview_only) || !wheelItems.length);
        }
        if (spinBtn) spinBtn.disabled = !wheelItems.length;
        if (!wheelItems.length) renderWheelResult(null);
        else if (autoSpin) spinWheel();
      } catch (err) {
        if (msgHost) {
          msgHost.textContent = err.message || "Could not load wheel items.";
          msgHost.classList.add("is-warn");
        }
      }
    }

    function spinWheel() {
      const svg = el("jankari-wheel-svg");
      const spinBtn = el("jankari-spin-btn");
      if (!svg || !wheelItems.length || wheelSpinning) return;

      wheelSpinning = true;
      if (spinBtn) spinBtn.disabled = true;

      let chosenIdx = Math.floor(Math.random() * wheelItems.length);
      if (lastWheelWinner && wheelItems.length > 1 && wheelItems[chosenIdx].dish_id === lastWheelWinner.dish_id) {
        chosenIdx = (chosenIdx + 1) % wheelItems.length;
      }
      const n = wheelItems.length;
      const sliceDeg = 360 / n;
      const targetAngle = 360 - (chosenIdx * sliceDeg + sliceDeg / 2);
      const currentMod = ((wheelRotation % 360) + 360) % 360;
      const delta = ((targetAngle - currentMod) + 360) % 360;
      wheelRotation += 5 * 360 + delta;
      svg.style.transform = `rotate(${wheelRotation}deg)`;

      window.setTimeout(() => {
        wheelSpinning = false;
        if (spinBtn) spinBtn.disabled = false;
        const winner = wheelItems[chosenIdx];
        lastWheelWinner = winner;
        wheelExcludeIds.push(winner.dish_id);
        renderWheelResult(winner);
      }, 3250);
    }

    function loadAllCards() {
      loadCalories();
      loadWeather();
      loadWheel({ autoSpin: false });
    }

    function wireControlsOnce() {
      if (wired) return;
      wired = true;

      // Calorie presets & custom form
      document.querySelectorAll("[data-cal-preset]").forEach((btn) => {
        btn.addEventListener("click", () => {
          calorieLimit = Number(btn.getAttribute("data-cal-preset")) || 500;
          const customInput = el("jankari-cal-custom");
          if (customInput) customInput.value = String(calorieLimit);
          document.querySelectorAll("[data-cal-preset]").forEach((b) => b.classList.toggle("is-active", b === btn));
          loadCalories();
        });
      });
      const calForm = el("jankari-cal-form");
      if (calForm) {
        calForm.addEventListener("submit", (e) => {
          e.preventDefault();
          const cVal = Number(el("jankari-cal-custom").value);
          if (cVal >= 50) calorieLimit = cVal;
          calorieBudget = el("jankari-cal-budget").value.trim();
          document.querySelectorAll("[data-cal-preset]").forEach((b) => {
            b.classList.toggle("is-active", Number(b.getAttribute("data-cal-preset")) === calorieLimit);
          });
          loadCalories();
        });
      }

      // Weather city form & location button
      const wxForm = el("jankari-wx-form");
      if (wxForm) {
        wxForm.addEventListener("submit", (e) => {
          e.preventDefault();
          const cityVal = el("jankari-wx-city").value.trim();
          loadWeather({ city: cityVal, lat: null, lng: null });
        });
      }
      const locBtn = el("jankari-wx-loc-btn");
      if (locBtn) {
        locBtn.addEventListener("click", () => {
          const msgHost = el("jankari-wx-msg");
          if (!navigator.geolocation) {
            if (msgHost) {
              msgHost.textContent = "Location isn't supported here — type a city or use time-of-day picks.";
              msgHost.classList.add("is-warn");
            }
            loadWeather({ city: "", lat: null, lng: null });
            return;
          }
          if (msgHost) msgHost.textContent = "Requesting location permission…";
          navigator.geolocation.getCurrentPosition(
            (pos) => {
              loadWeather({
                city: "",
                lat: pos.coords.latitude,
                lng: pos.coords.longitude,
              });
            },
            () => {
              if (msgHost) {
                msgHost.textContent = "Location permission denied — falling back to time-of-day suggestions.";
                msgHost.classList.add("is-warn");
              }
              loadWeather({ city: "", lat: null, lng: null });
            },
            { timeout: 8000 }
          );
        });
      }

      // Spin wheel controls
      const vegChk = el("jankari-wheel-veg");
      if (vegChk) {
        vegChk.addEventListener("change", () => {
          wheelVegOnly = Boolean(vegChk.checked);
          wheelExcludeIds = [];
          loadWheel({ autoSpin: false });
        });
      }
      const wheelBudgetInput = el("jankari-wheel-budget");
      const refreshWheelBtn = el("jankari-wheel-refresh");
      if (refreshWheelBtn) {
        refreshWheelBtn.addEventListener("click", () => {
          wheelBudget = wheelBudgetInput ? wheelBudgetInput.value.trim() : "";
          wheelExcludeIds = [];
          loadWheel({ autoSpin: false });
        });
      }
      const spinBtn = el("jankari-spin-btn");
      if (spinBtn) spinBtn.addEventListener("click", () => spinWheel());
      const spinAgainBtn = el("jankari-spin-again-btn");
      if (spinAgainBtn) {
        spinAgainBtn.addEventListener("click", () => {
          if (wheelItems.length > 1) spinWheel();
          else loadWheel({ autoSpin: true });
        });
      }
      const replayIntroBtn = el("jankari-replay-intro-btn");
      if (replayIntroBtn) {
        replayIntroBtn.addEventListener("click", () => {
          if (metaCache) showIntro(metaCache);
        });
      }
    }

    async function open() {
      wireControlsOnce();
      try {
        metaCache = await apiFetch("/api/jankari/meta");
      } catch (_e) {
        metaCache = {
          current_slot: "evening",
          ist_time: "IST",
          greeting: "Good evening! Kya khaana hai aaj?",
          slots: [
            { id: "morning", label: "Morning", hours: "5–11", greeting: "Good morning! Nashte mein kya khaana hai aaj?" },
            { id: "lunch", label: "Lunch", hours: "11–16", greeting: "Good afternoon! Dopahar ke lunch mein kya laaun?" },
            { id: "evening", label: "Evening", hours: "16–22", greeting: "Good evening! Kya khaana hai aaj?" },
            { id: "late_night", label: "Late night", hours: "22–5", greeting: "Late night cravings? Chaliye kuch mast khate hain!" },
          ],
          missing_dataset_fields: [],
        };
      }
      activeSlot = metaCache.current_slot || "evening";
      showIntro(metaCache);
      renderChips();
      const istEl = el("jankari-ist-clock");
      if (istEl) istEl.textContent = metaCache.ist_time || "";
      const auditEl = el("jankari-audit-note");
      if (auditEl && metaCache.missing_dataset_fields && metaCache.missing_dataset_fields.length) {
        auditEl.textContent = `Dataset note — fields absent from twiggy_genie_v1 (not invented): ${metaCache.missing_dataset_fields.join(" · ")}.`;
        auditEl.classList.remove("hidden");
      }
      loadAllCards();
    }

    return { open };
  }

  window.GenieSeJankari = { create: createController };
})();
