/* Twiggy + Genie plain vanilla JS frontend.
 * SECURITY: Always render untrusted server/dataset text with textContent — NEVER innerHTML.
 */
(() => {
  "use strict";

  const state = {
    profile: null,
    sessionId: null,
    orderStream: null,
  };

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

  function showAuth(message) {
    el("auth-view").classList.remove("hidden");
    el("app-view").classList.add("hidden");
    el("nav-bar").classList.add("hidden");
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

  function renderCart(cart) {
    const panel = el("cart-panel");
    clear(panel);
    if (!cart || !cart.items || cart.items.length === 0) {
      panel.appendChild(mk("p", "muted", "Cart is empty."));
      return;
    }
    if (cart.restaurant && cart.restaurant.name) {
      panel.appendChild(mk("div", "", `${cart.restaurant.name} (${cart.eta_minutes || 0} min ETA)`));
    }
    for (const item of cart.items) {
      const row = mk("div", "cart-item");
      row.appendChild(mk("span", "", `${item.quantity} × ${item.name} (${item.dish_id})`));
      row.appendChild(mk("span", "", `₹${item.line_total}`));
      panel.appendChild(row);
    }
    const totalRow = mk("div", "cart-item");
    totalRow.appendChild(mk("strong", "", "Total"));
    totalRow.appendChild(mk("strong", "", `₹${cart.total}`));
    panel.appendChild(totalRow);
  }

  function renderOrder(order, targetCard = null) {
    const panel = el("order-panel");
    clear(panel);
    if (!order) {
      panel.appendChild(mk("p", "muted", "No active order yet."));
      return;
    }
    panel.appendChild(mk("div", "", `Order: ${order.order_id.slice(0, 8)}…`));
    panel.appendChild(mk("strong", "", `Status: ${order.status}`));
    panel.appendChild(
      mk("div", "muted", `Total ₹${order.total} · ETA remaining ${order.eta_remaining_minutes ?? order.eta_minutes} min`)
    );
    if (order.timeline && order.timeline.length) {
      for (const step of order.timeline) {
        const cls = step.completed ? "timeline-row done" : "timeline-row";
        panel.appendChild(mk("div", cls, `${step.completed ? "✓" : "○"} ${step.status}`));
      }
    }
    if (["PLACED", "ACCEPTED"].includes(order.status)) {
      const cancelBtn = mk("button", "ghost-btn", "Cancel order");
      cancelBtn.type = "button";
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
      targetCard.appendChild(mk("strong", "", `Live Order ${order.order_id.slice(0, 8)}… — ${order.status}`));
      targetCard.appendChild(
        mk("div", "muted", `Total ₹${order.total} · ETA remaining ${order.eta_remaining_minutes ?? order.eta_minutes} min`)
      );
      if (order.timeline && order.timeline.length) {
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
      bar.appendChild(mk("span", "muted", "Your usuals:"));
      for (const fav of favs) {
        const chip = mk("button", "fav-chip", `${fav.dish_name} (${fav.times_ordered}×)`);
        chip.type = "button";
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
      : "Confirm your order";
    box.appendChild(mk("strong", "", heading));
    box.appendChild(mk("div", "muted", `Total ₹${preview.total} · ETA ${preview.eta_minutes} min`));
    const actions = mk("div", "preview-actions");
    const confirmBtn = mk("button", "primary-btn", "Confirm");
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
    const body = mk("div", "", text);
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
    appendMessage("assistant", "Hi! Tell me what you'd like to eat — I'll respect your diet and allergens automatically.");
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
  }

  async function bootstrapSession() {
    await loadCities();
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
    });
  }

  el("new-chat-btn").addEventListener("click", () => startNewChat());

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
            assistantBody.textContent = streamedText;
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
            assistantBody.textContent = payload.reply || streamedText;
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

  bootstrapSession();
})();
