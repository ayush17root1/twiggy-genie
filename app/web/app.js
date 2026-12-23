/* Twiggy + Genie plain vanilla JS frontend (Creative Editorial Edition).
 * SECURITY: Always render untrusted server/dataset text with textContent — NEVER innerHTML.
 */
(() => {
  "use strict";

  const state = {
    profile: null,
    sessionId: null,
    orderStream: null,
    lastCartCount: 0,
    showTrace: false,
  };

  const DISH_ART = {
    biryani: {
      img: "/static/assets/biryani.jpg",
      tag: "Royal Rice",
      title: "Hyderabadi Biryani",
      sub: "Fragrant saffron basmati · Spice 3–4/5",
      badge: "Spicy 4/5",
      prompt: "Find flavorful biryani under ₹300 that arrives quickly",
    },
    kathi: {
      img: "/static/assets/kathi-roll.jpg",
      tag: "Street Classic",
      title: "Kolkata Kathi Roll",
      sub: "Flaky wrap, mint chutney · Fast prep",
      badge: "Quick Bite",
      prompt: "Show me affordable kathi rolls or wraps under ₹200",
    },
    dosa: {
      img: "/static/assets/dosa.jpg",
      tag: "South Indian",
      title: "Crispy Masala Dosa",
      sub: "Golden crepe, sambar & chutneys",
      badge: "Light & Veg",
      prompt: "Order a crisp dosa or idli under ₹250",
    },
    paneer: {
      img: "/static/assets/paneer-curry.jpg",
      tag: "Rich Curry",
      title: "Paneer & Garlic Naan",
      sub: "Slow-simmered gravy · Comfort dinner",
      badge: "Crowd Fav",
      prompt: "Something creamy like paneer curry or dal under ₹350",
    },
    noodles: {
      img: "/static/assets/noodles.jpg",
      tag: "Wok & Dumplings",
      title: "Chili Noodles & Momos",
      sub: "High-heat toss · Spicy & bold",
      badge: "Late Night",
      prompt: "I want spicy noodles or momos under ₹280",
    },
    chai: {
      img: "/static/assets/dessert-chai.jpg",
      tag: "Sweet Finish",
      title: "Chai & Gulab Jamun",
      sub: "Warm cardamom tea & syrup sweets",
      badge: "Under ₹150",
      prompt: "Suggest a sweet dessert or chai snack under ₹150",
    },
  };

  const CRAVING_KEYS = ["biryani", "kathi", "dosa", "paneer", "noodles", "chai"];
  const QUICK_PROMPTS = [
    "kuch sasta khilao",
    "spicy veg under ₹300 in 30 min",
    "no peanuts, light dinner",
    "show me something sweet",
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

  function pickDishArt(label = "") {
    const s = String(label).toLowerCase();
    if (/biryani|pulao|rice|khichdi|fried rice/.test(s)) return DISH_ART.biryani;
    if (/roll|wrap|kathi|dabeli|burger|sandwich|taco|frankie/.test(s)) return DISH_ART.kathi;
    if (/dosa|idli|upma|vada|uttapam|south|pongal/.test(s)) return DISH_ART.dosa;
    if (/noodle|momo|hakka|manchurian|chinese|ramen|soup|pasta|pizza/.test(s)) return DISH_ART.noodles;
    if (/chai|tea|coffee|dessert|sweet|gulab|jamun|cake|halwa|brownie|ice|kulfi|lassi/.test(s)) return DISH_ART.chai;
    return DISH_ART.paneer;
  }

  /* ================= Cursor-reactive effects ================= */
  const hoverBox = el("hover-preview");
  const hoverImg = el("hover-preview-img");
  const hoverTag = el("hover-preview-tag");
  const hoverTitle = el("hover-preview-title");
  const hoverSub = el("hover-preview-sub");
  let pointerX = -300;
  let pointerY = -300;
  let previewX = -300;
  let previewY = -300;
  let previewActive = false;

  function showHoverPreview(art, customTitle, customSub) {
    if (!hoverBox || !art) return;
    hoverImg.src = art.img;
    hoverImg.alt = customTitle || art.title;
    hoverTag.textContent = art.tag;
    hoverTitle.textContent = customTitle || art.title;
    hoverSub.textContent = customSub || art.sub;
    previewActive = true;
    hoverBox.classList.remove("hidden");
    hoverBox.classList.add("visible");
  }

  function hideHoverPreview() {
    previewActive = false;
    if (hoverBox) hoverBox.classList.remove("visible");
  }

  function attachHoverArt(node, art, customTitle, customSub) {
    node.addEventListener("pointerenter", () => showHoverPreview(art, customTitle, customSub));
    node.addEventListener("pointerleave", hideHoverPreview);
  }

  function bindTiltCard(card) {
    card.addEventListener("pointermove", (ev) => {
      const r = card.getBoundingClientRect();
      const nx = (ev.clientX - r.left) / Math.max(r.width, 1) - 0.5;
      const ny = (ev.clientY - r.top) / Math.max(r.height, 1) - 0.5;
      card.style.setProperty("--ry", `${(nx * 14).toFixed(2)}deg`);
      card.style.setProperty("--rx", `${(-ny * 12).toFixed(2)}deg`);
    });
    card.addEventListener("pointerleave", () => {
      card.style.setProperty("--ry", "0deg");
      card.style.setProperty("--rx", "0deg");
    });
  }

  function initMotionEngine() {
    document.addEventListener("pointermove", (ev) => {
      pointerX = ev.clientX;
      pointerY = ev.clientY;
      document.documentElement.style.setProperty("--cursor-x", `${pointerX}px`);
      document.documentElement.style.setProperty("--cursor-y", `${pointerY}px`);

      // Parallax floating dishes on auth hero
      const collage = el("hero-collage");
      if (collage && !el("auth-view").classList.contains("hidden")) {
        const cx = ev.clientX / Math.max(window.innerWidth, 1) - 0.5;
        const cy = ev.clientY / Math.max(window.innerHeight, 1) - 0.5;
        for (const dish of collage.querySelectorAll(".float-dish")) {
          const depth = Number(dish.getAttribute("data-depth") || 18);
          dish.style.setProperty("--px", `${(cx * depth).toFixed(1)}px`);
          dish.style.setProperty("--py", `${(cy * depth).toFixed(1)}px`);
        }
      }

      // Spotlight glow inside cards
      const spot = ev.target && ev.target.closest ? ev.target.closest(".spotlight-card") : null;
      if (spot) {
        const r = spot.getBoundingClientRect();
        spot.style.setProperty("--mx", `${ev.clientX - r.left}px`);
        spot.style.setProperty("--my", `${ev.clientY - r.top}px`);
      }
    });

    // Smooth spring follow loop for cursor food preview card
    const tick = () => {
      if (previewActive && hoverBox) {
        const targetX = Math.min(pointerX + 22, window.innerWidth - 230);
        const targetY = Math.min(pointerY + 18, window.innerHeight - 280);
        previewX += (targetX - previewX) * 0.22;
        previewY += (targetY - previewY) * 0.22;
        hoverBox.style.transform = `translate3d(${previewX.toFixed(1)}px, ${previewY.toFixed(1)}px, 0) scale(1)`;
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);

    // Clicking a hero dish gently focuses the login email input with a subtle highlight.
    // The cursor-following #hover-preview card activates on craving tiles, chat dish mentions,
    // cart items, and usuals chips so it never duplicates the already-large hero card directly beneath.
    for (const fig of document.querySelectorAll(".float-dish[data-dish]")) {
      fig.addEventListener("click", () => {
        const emailInput = document.querySelector('#login-form input[name="email"]');
        if (emailInput) emailInput.focus();
      });
    }
  }

  function renderCravingDeck() {
    const rail = el("craving-rail");
    if (!rail) return;
    clear(rail);
    for (const key of CRAVING_KEYS) {
      const art = DISH_ART[key];
      const card = mk("button", "craving-card");
      card.type = "button";

      const media = mk("div", "craving-card-media");
      const img = mk("img");
      img.src = art.img;
      img.alt = art.title;
      media.appendChild(img);
      media.appendChild(mk("span", "craving-badge", art.badge));

      card.appendChild(media);
      card.appendChild(mk("div", "craving-title", art.title));
      card.appendChild(mk("div", "craving-sub", art.tag));
      card.appendChild(mk("div", "craving-action", "Ask Genie →"));

      bindTiltCard(card);
      attachHoverArt(card, art, art.title, `Click to ask: "${art.prompt}"`);
      card.addEventListener("click", () => {
        el("chat-input").value = art.prompt;
        el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
      });
      rail.appendChild(card);
    }

    const qp = el("quick-prompts");
    if (qp) {
      clear(qp);
      for (const text of QUICK_PROMPTS) {
        const chip = mk("button", "prompt-chip", text);
        chip.type = "button";
        chip.addEventListener("click", () => {
          el("chat-input").value = text;
          el("chat-form").dispatchEvent(new Event("submit", { cancelable: true }));
        });
        qp.appendChild(chip);
      }
    }
  }

  /* ================= Safe Markdown Renderer (ZERO innerHTML) ================= */
  function appendInlineSafe(parent, text, rowContext) {
    // Tokenizes **bold**, `code`, and *italic* into DOM nodes safely.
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
          attachHoverArt(
            codeEl,
            pickDishArt(rowContext || codeText),
            codeText,
            "Matched dish illustration preview"
          );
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
        container.appendChild(mk("div", "md-note", `🛡 ${cleanNote}`));
        continue;
      }
      if (/^[-*•]\s+/.test(line)) {
        const content = line.replace(/^[-*•]\s+/, "");
        if (/^(Allergens?|Price|Spice|Prep|ETA|Rating|Note)\s*:/i.test(content)) {
          const metaRow = mk("div", "md-meta-line");
          appendInlineSafe(metaRow, content, content);
          container.appendChild(metaRow);
          continue;
        }
        if (!listEl) {
          listEl = mk("div", "md-list");
          container.appendChild(listEl);
        }
        const row = mk("div", "md-dish-row");
        appendInlineSafe(row, content, content);
        const art = pickDishArt(content);
        attachHoverArt(row, art, content.replace(/\*|`/g, "").split("|")[0].trim().slice(0, 42), "Hover dish preview · Ask Genie to add");
        listEl.appendChild(row);
        continue;
      }
      listEl = null;
      if (/^\*\*[^*]+\*\*/.test(line) && line.length < 100) {
        const heading = mk("div", "md-heading");
        appendInlineSafe(heading, line, line);
        container.appendChild(heading);
        continue;
      }
      const p = mk("p", "md-para");
      appendInlineSafe(p, line, line);
      container.appendChild(p);
    }
  }

  /* ================= API & Auth ================= */
  async function api(path, options = {}) {
    const res = await fetch(path, {
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    const isJson = (res.headers.get("content-type") || "").includes("application/json");
    const data = isJson ? await res.json() : await res.text();
    if (!res.ok) {
      const msg = (data && data.detail) || (data && data.error && data.error.message) || `HTTP ${res.status}`;
      throw new Error(msg);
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
    hideHoverPreview();
  }

  async function loadCities() {
    const data = await api("/api/cities");
    for (const selectId of ["signup-city", "profile-city"]) {
      const select = el(selectId);
      clear(select);
      for (const city of data.valid_cities || []) {
        const opt = mk("option", "", city);
        opt.value = city;
        select.appendChild(opt);
      }
    }
  }

  /* ================= Cart & Order UI ================= */
  function renderCart(cart) {
    const panel = el("cart-panel");
    const badge = el("cart-count-badge");
    clear(panel);
    if (!cart || !cart.items || cart.items.length === 0) {
      panel.appendChild(mk("p", "muted", "Cart is empty. Hover any dish above to start ordering!"));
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
      const art = pickDishArt(item.name);
      const row = mk("div", "cart-item");
      const thumb = mk("img", "cart-thumb");
      thumb.src = art.img;
      thumb.alt = item.name;
      const info = mk("div", "cart-item-info");
      info.appendChild(mk("div", "cart-item-name", `${item.quantity} × ${item.name}`));
      info.appendChild(mk("div", "cart-item-sub", item.dish_id));
      row.appendChild(thumb);
      row.appendChild(info);
      row.appendChild(mk("span", "cart-item-price", `₹${item.line_total}`));
      attachHoverArt(row, art, item.name, `${item.quantity} × ₹${item.line_total / Math.max(item.quantity, 1)} · ${item.dish_id}`);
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

  function renderOrder(order, targetCard = null) {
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
          renderOrder(updated, targetCard);
        } catch (err) {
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
        renderOrder(JSON.parse(ev.data), targetCard);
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
    renderOrder(order, card);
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
        const chip = mk("button", "fav-chip", `${fav.dish_name} (${fav.times_ordered}×)`);
        chip.type = "button";
        attachHoverArt(chip, pickDishArt(fav.dish_name), fav.dish_name, `From ${fav.restaurant_name} · Ordered ${fav.times_ordered}×`);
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
      : "Ready to place your order?";
    box.appendChild(mk("strong", "", heading));
    box.appendChild(mk("div", "muted small-text", `Total ₹${preview.total} · ETA ${preview.eta_minutes} min · 5-min locked confirmation`));
    const actions = mk("div", "preview-actions");
    const confirmBtn = mk("button", "primary-btn", "Confirm & Place");
    confirmBtn.type = "button";
    confirmBtn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/chat/sessions/${state.sessionId}/confirm`, { method: "POST" });
        appendMessage("assistant", res.reply, res.trace);
        renderPreviewCard(preview, res.state);
        if (res.order) {
          appendLiveOrderCard(res.order);
          renderCart(null);
          loadFavorites();
        }
      } catch (err) {
        appendMessage("assistant", err.message);
      }
    });
    const cancelBtn = mk("button", "ghost-btn", "Cancel");
    cancelBtn.type = "button";
    cancelBtn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/chat/sessions/${state.sessionId}/cancel`, { method: "POST" });
        appendMessage("assistant", res.reply);
        renderPreviewCard(null, res.state);
      } catch (err) {
        appendMessage("assistant", err.message);
      }
    });
    actions.appendChild(confirmBtn);
    actions.appendChild(cancelBtn);
    box.appendChild(actions);
  }

  function appendMessage(role, text, trace = []) {
    const container = el("chat-messages");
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
        const row = mk("div", "trace-item");
        row.appendChild(mk("div", "", `${item.name}(${JSON.stringify(item.arguments || {})})`));
        row.appendChild(mk("div", "muted", `${item.is_error ? "ERROR: " : ""}${item.result_summary} · ${item.duration_ms}ms`));
        details.appendChild(row);
      }
      wrap.appendChild(details);
    }
    container.appendChild(wrap);
    container.scrollTop = container.scrollHeight;
    return body;
  }

  async function startNewChat() {
    const data = await api("/api/chat/sessions", { method: "POST" });
    state.sessionId = data.session_id;
    clear(el("chat-messages"));
    renderPreviewCard(null, "BROWSING");
    appendMessage("assistant", "Hi! Tell me what you're craving — or hover & click any illustrated dish above. I enforce your diet and allergen rules automatically.");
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
    renderProfilePills(p);
  }

  async function bootstrapSession() {
    await loadCities();
    renderCravingDeck();
    try {
      const profile = await api("/api/profile");
      state.profile = profile;
      fillProfileForm(profile);
      showApp();
      renderCart(await api("/api/cart"));
      const orders = await api("/api/orders?limit=1");
      if (orders.orders && orders.orders.length) {
        renderOrder(orders.orders[0]);
        if (!["DELIVERED", "CANCELLED"].includes(orders.orders[0].status)) {
          watchOrder(orders.orders[0].order_id);
        }
      }
      await loadTokens();
      await loadFavorites();
      await startNewChat();
    } catch (_err) {
      showAuth();
    }
  }

  // Event wiring
  el("show-login-btn").addEventListener("click", () => {
    el("login-form").classList.remove("hidden");
    el("signup-form").classList.add("hidden");
    el("show-login-btn").classList.add("active");
    el("show-signup-btn").classList.remove("active");
  });
  el("show-signup-btn").addEventListener("click", () => {
    el("signup-form").classList.remove("hidden");
    el("login-form").classList.add("hidden");
    el("show-signup-btn").classList.add("active");
    el("show-login-btn").classList.remove("active");
  });

  el("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await api("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ email: fd.get("email"), password: fd.get("password") }),
      });
      await bootstrapSession();
    } catch (err) {
      showAuth(err.message);
    }
  });

  el("signup-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const allergens = String(fd.get("allergens") || "").split(",").map((s) => s.trim()).filter(Boolean);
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
      await bootstrapSession();
    } catch (err) {
      showAuth(err.message);
    }
  });

  el("logout-btn").addEventListener("click", async () => {
    await api("/api/auth/logout", { method: "POST" });
    if (state.orderStream) state.orderStream.close();
    showAuth();
  });

  for (const btn of document.querySelectorAll("[data-tab]")) {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-tab");
      for (const b of document.querySelectorAll("[data-tab]")) b.classList.remove("active");
      btn.classList.add("active");
      el("tab-chat").classList.toggle("hidden", target !== "chat");
      el("tab-profile").classList.toggle("hidden", target !== "profile");
      hideHoverPreview();
    });
  }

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

    const assistantBody = appendMessage("assistant", "");
    assistantBody.appendChild(mk("span", "typing-shimmer", "Searching safe kitchens…"));
    const liveDetails = mk("details", "trace-box hidden");
    const liveSummary = mk("summary", "", "Tool trace (0)");
    liveDetails.appendChild(liveSummary);
    assistantBody.parentElement.appendChild(liveDetails);
    const liveTrace = [];
    let streamedText = "";
    let lastPreview = null;

    try {
      const res = await fetch(`/api/chat/sessions/${encodeURIComponent(state.sessionId)}/stream`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: msg }),
      });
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
          if (eventName === "token") {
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
          } else if (eventName === "cart") {
            renderCart(payload);
          } else if (eventName === "preview") {
            lastPreview = payload;
          } else if (eventName === "order") {
            appendLiveOrderCard(payload);
            renderCart(null);
            loadFavorites();
          } else if (eventName === "done") {
            renderSafeMarkdown(assistantBody, payload.reply || streamedText);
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
            renderPreviewCard(payload.preview || lastPreview, payload.state);
          }
        }
      }
      el("chat-messages").scrollTop = el("chat-messages").scrollHeight;
    } catch (err) {
      assistantBody.textContent = `Error: ${err.message}`;
    } finally {
      sendBtn.disabled = false;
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

  initMotionEngine();
  bootstrapSession();
})();
