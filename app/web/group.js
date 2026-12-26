/* Standalone Safe Group Order guest page (textContent only — ZERO innerHTML). */
(() => {
  "use strict";

  const token = window.location.pathname.split("/").filter(Boolean).pop() || "";
  const el = (id) => document.getElementById(id);
  const mk = (tag, cls, text) => {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  };
  const clear = (n) => {
    while (n.firstChild) n.removeChild(n.firstChild);
  };

  function showMsg(text, isOk = false) {
    const box = el("guest-msg");
    if (!box) return;
    if (!text) {
      box.classList.add("hidden");
      return;
    }
    box.textContent = text;
    box.className = isOk ? "alert ok" : "alert";
  }

  function renderGroup(group) {
    el("group-title").textContent = group.title;
    const restText = group.restaurant ? ` · ${group.restaurant.name}` : " · First friend picks restaurant";
    el("group-meta").textContent = `${group.city}${restText} · ${group.item_count} item(s) · Total ₹${group.total}`;
    el("group-status-pill").textContent = group.status;

    const itemsBox = el("guest-items");
    clear(itemsBox);
    if (!group.items || !group.items.length) {
      itemsBox.appendChild(mk("p", "muted", "No dishes added yet."));
    } else {
      for (const it of group.items) {
        const row = mk("div", "split-row");
        const left = mk("div", "");
        left.appendChild(mk("strong", "", `${it.participant_name}: ${it.quantity} × ${it.dish_name}`));
        const allg = it.participant_allergens && it.participant_allergens.length
          ? ` · No ${it.participant_allergens.join(", ")}`
          : "";
        left.appendChild(mk("div", "muted small-text", `${it.participant_diet.toUpperCase()}${allg}`));
        row.appendChild(left);
        row.appendChild(mk("span", "cart-item-price", `₹${it.line_total}`));
        itemsBox.appendChild(row);
      }
    }

    const splitBox = el("guest-splits");
    clear(splitBox);
    if (!group.splits || !group.splits.length) {
      splitBox.appendChild(mk("p", "muted", "Splits appear once dishes are added."));
    } else {
      for (const sp of group.splits) {
        const row = mk("div", "split-row");
        row.appendChild(mk("span", "", `${sp.participant_name} (${sp.items_count})`));
        row.appendChild(mk("strong", "", `₹${sp.total_due}`));
        splitBox.appendChild(row);
      }
      const tot = mk("div", "cart-total-row");
      tot.appendChild(mk("span", "", "Group Total"));
      tot.appendChild(mk("span", "", `₹${group.total}`));
      splitBox.appendChild(tot);
    }
  }

  async function refreshGroup() {
    const res = await fetch(`/api/group/${encodeURIComponent(token)}`);
    const data = await res.json();
    if (!res.ok) {
      showMsg((data && data.detail) || (data && data.error && data.error.message) || "Group link unavailable.");
      return;
    }
    renderGroup(data);
  }

  async function searchSafe() {
    const name = el("g-name").value.trim();
    const diet = el("g-diet").value;
    const allergens = el("g-allergens").value.split(",").map((s) => s.trim()).filter(Boolean);
    const query = el("g-query").value.trim();

    const params = new URLSearchParams({ diet });
    if (query) params.set("query", query);
    for (const a of allergens) params.append("exclude_allergens", a);

    const box = el("guest-results");
    clear(box);
    showMsg("");
    box.appendChild(mk("p", "muted", "Checking safe dishes for your diet & allergies…"));
    try {
      const res = await fetch(`/api/group/${encodeURIComponent(token)}/restaurants?${params.toString()}`);
      const data = await res.json();
      clear(box);
      if (!res.ok) {
        showMsg((data && data.error && data.error.message) || "Could not load dishes.");
        return;
      }
      if (data.locked_restaurant_id) {
        box.appendChild(
          mk("p", "muted small-text", "Showing all matching safe dishes from this group's restaurant.")
        );
      }
      const rests = data.restaurants || [];
      if (!rests.length) {
        box.appendChild(mk("p", "muted", "No open restaurants matched your diet & allergen filters."));
        return;
      }
      for (const rest of rests) {
        const card = mk("div", "history-card");
        card.appendChild(mk("div", "history-title", `${rest.name} (${rest.cuisine})`));
        const etaPart = rest.eta_minutes !== null && rest.eta_minutes !== undefined ? ` · ETA ${rest.eta_minutes} min` : "";
        card.appendChild(mk("div", "history-meta", `Rating ${rest.rating}${etaPart}`));
        for (const dish of rest.dishes || []) {
          const row = mk("div", "split-row");
          const info = mk("div", "");
          info.appendChild(mk("strong", "", dish.name));
          const meta = `${String(dish.veg_type).toUpperCase()}${dish.jain_friendly ? " · Jain" : ""} · Spice ${dish.spice_level}/5 · ₹${dish.price}`;
          info.appendChild(mk("div", "muted small-text", meta));
          const addBtn = mk("button", "primary-btn", "Add mine");
          addBtn.type = "button";
          addBtn.addEventListener("click", async () => {
            if (!name) {
              showMsg("Please enter your name first.");
              el("g-name").focus();
              return;
            }
            addBtn.disabled = true;
            try {
              const resp = await fetch(`/api/group/${encodeURIComponent(token)}/items`, {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                  participant_name: name,
                  participant_diet: diet,
                  participant_allergens: allergens,
                  dish_id: dish.dish_id,
                  quantity: 1,
                }),
              });
              const body = await resp.json();
              if (!resp.ok) {
                showMsg((body && body.error && body.error.message) || "Blocked by safety rules.");
              } else {
                showMsg(`Added ${dish.name} for ${name}!`, true);
                renderGroup(body);
              }
            } catch (_err) {
              showMsg("Network error while adding dish. Please try again.");
            } finally {
              addBtn.disabled = false;
            }
          });
          row.appendChild(info);
          row.appendChild(addBtn);
          card.appendChild(row);
        }
        box.appendChild(card);
      }
    } catch (_err) {
      clear(box);
      showMsg("Network error while loading safe dishes. Please try again.");
    }
  }

  const logoHost = el("guest-chef-logo");
  if (logoHost && window.ChefGenie) logoHost.appendChild(window.ChefGenie.createHeadLogo(36));

  el("guest-profile-form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    searchSafe();
  });

  refreshGroup();
  setInterval(refreshGroup, 10000);
})();
