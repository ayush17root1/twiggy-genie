/* Post-login full-screen animated Blue Chef Genie welcome (UI only).
 * Strict rules:
 * - Shows once per login / sign-up / guest trial (not on refresh).
 * - Skip button + Escape key always work immediately.
 * - Zero autoplay audio, zero innerHTML/outerHTML/document.write.
 * - Full prefers-reduced-motion static mode + complete try/catch fail-safe.
 */
(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const STORAGE_KEY = "twiggy_welcome_shown";

  const GREETINGS = [
    { text: "Hello!", icon: "🍽️", color: "#0284c7", tilt: "-3deg", expr: "grin" },
    { text: "Namaste!", icon: "🍛", color: "#ea580c", tilt: "2deg", expr: "warm" },
    { text: "Kem Cho!", icon: "🫓", color: "#16a34a", tilt: "-2deg", expr: "wink" },
    { text: "Sat Sri Akal!", icon: "🥘", color: "#d97706", tilt: "3deg", expr: "excited" },
    { text: "Assalamualaikum!", icon: "🍚", color: "#0d9488", tilt: "-2deg", expr: "warm" },
    { text: "Vanakkam!", icon: "🥞", color: "#db2777", tilt: "2deg", expr: "wink" },
    { text: "Nomoshkar!", icon: "🍬", color: "#7c3aed", tilt: "-3deg", expr: "grin" },
  ];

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

  function hasBeenShown() {
    try {
      return window.sessionStorage.getItem(STORAGE_KEY) === "1";
    } catch (_e) {
      return false;
    }
  }

  function markShown() {
    try {
      window.sessionStorage.setItem(STORAGE_KEY, "1");
    } catch (_e) {
      // ignore storage errors
    }
  }

  function resetFlag() {
    try {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } catch (_e) {
      // ignore storage errors
    }
  }

  function prefersReducedMotion() {
    try {
      return Boolean(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    } catch (_e) {
      return false;
    }
  }

  function buildWelcomeGenieSvg() {
    const svg = mkSvg("svg", {
      viewBox: "0 0 360 355",
      class: "wg-svg",
      "aria-hidden": "true",
    });

    const defs = mkSvg("defs", {}, svg);
    const skinGrad = mkSvg("radialGradient", { id: "wgSkin", cx: "45%", cy: "35%", r: "65%" }, defs);
    mkSvg("stop", { offset: "0%", "stop-color": "#7dd3fc" }, skinGrad);
    mkSvg("stop", { offset: "55%", "stop-color": "#0ea5e9" }, skinGrad);
    mkSvg("stop", { offset: "100%", "stop-color": "#0369a1" }, skinGrad);

    const potGrad = mkSvg("linearGradient", { id: "wgPot", x1: "0%", y1: "0%", x2: "0%", y2: "100%" }, defs);
    mkSvg("stop", { offset: "0%", "stop-color": "#334155" }, potGrad);
    mkSvg("stop", { offset: "100%", "stop-color": "#0f172a" }, potGrad);

    const smokeGrad = mkSvg("linearGradient", { id: "wgSmoke", x1: "0%", y1: "100%", x2: "0%", y2: "0%" }, defs);
    mkSvg("stop", { offset: "0%", "stop-color": "#38bdf8", "stop-opacity": "0.95" }, smokeGrad);
    mkSvg("stop", { offset: "55%", "stop-color": "#bae6fd", "stop-opacity": "0.85" }, smokeGrad);
    mkSvg("stop", { offset: "100%", "stop-color": "#f0f9ff", "stop-opacity": "0.65" }, smokeGrad);

    // Sparkles
    mkSvg("path", {
      d: "M56 88 l4 -12 4 12 12 4 -12 4 -4 12 -4 -12 -12 -4 z",
      fill: "#fde047",
      class: "wg-sparkle",
    }, svg);
    mkSvg("path", {
      d: "M304 108 l3 -10 3 10 10 3 -10 3 -3 10 -3 -10 -10 -3 z",
      fill: "#bae6fd",
      class: "wg-sparkle is-delay",
    }, svg);
    mkSvg("circle", { cx: "76", cy: "176", r: "4.5", fill: "#7dd3fc", class: "wg-sparkle is-delay" }, svg);
    mkSvg("circle", { cx: "294", cy: "194", r: "4", fill: "#fde047", class: "wg-sparkle" }, svg);

    // Swirling steam from pot
    const steamG = mkSvg("g", { class: "wg-steam" }, svg);
    mkSvg("path", {
      d: "M154 298 C126 278, 136 254, 180 246 C224 254, 234 278, 206 298 Z",
      fill: "url(#wgSmoke)",
    }, steamG);
    mkSvg("ellipse", { cx: "180", cy: "266", rx: "48", ry: "18", fill: "#e0f2fe", opacity: "0.75" }, steamG);
    mkSvg("ellipse", { cx: "146", cy: "281", rx: "22", ry: "11", fill: "#bae6fd", opacity: "0.8" }, steamG);
    mkSvg("ellipse", { cx: "214", cy: "281", rx: "22", ry: "11", fill: "#bae6fd", opacity: "0.8" }, steamG);

    // Handi cooking pot
    const potG = mkSvg("g", {}, svg);
    mkSvg("ellipse", { cx: "180", cy: "336", rx: "56", ry: "9", fill: "rgba(0,0,0,0.42)" }, potG);
    mkSvg("path", {
      d: "M126 302 Q118 336 180 338 Q242 336 234 302 Z",
      fill: "url(#wgPot)",
      stroke: "#d97706",
      "stroke-width": "2.5",
    }, potG);
    mkSvg("ellipse", { cx: "180", cy: "302", rx: "54", ry: "10", fill: "#1e293b", stroke: "#f59e0b", "stroke-width": "3" }, potG);
    mkSvg("rect", { x: "110", y: "300", width: "16", height: "7", rx: "3.5", fill: "#d97706" }, potG);
    mkSvg("rect", { x: "234", y: "300", width: "16", height: "7", rx: "3.5", fill: "#d97706" }, potG);

    // Genie body (animated swirl/bounce)
    const bodyG = mkSvg("g", { class: "wg-genie-body" }, svg);

    // Tapering tail into smoke
    mkSvg("path", {
      d: "M142 230 C142 254, 160 270, 180 270 C200 270, 218 254, 218 230 Z",
      fill: "url(#wgSkin)",
    }, bodyG);

    // Left arm (snaps fingers at finale)
    const snapArm = mkSvg("g", { class: "wg-snap-arm" }, bodyG);
    mkSvg("path", {
      d: "M128 190 Q96 176 84 146",
      stroke: "#ffffff",
      "stroke-width": "23",
      "stroke-linecap": "round",
      fill: "none",
    }, snapArm);
    mkSvg("circle", { cx: "81", cy: "142", r: "13.5", fill: "url(#wgSkin)" }, snapArm);
    // Finger-snap starburst
    const burst = mkSvg("g", { class: "wg-snap-burst" }, snapArm);
    mkSvg("circle", { cx: "76", cy: "124", r: "18", fill: "none", stroke: "#fde047", "stroke-width": "3.2" }, burst);
    mkSvg("path", {
      d: "M76 96 L79 112 L94 106 L84 119 L99 124 L84 129 L92 142 L79 135 L76 151 L73 135 L59 142 L68 129 L53 124 L68 119 L58 106 L73 112 Z",
      fill: "#fef08a",
    }, burst);

    // Right arm holding mini frying pan (tosses on each greeting)
    const panArm = mkSvg("g", { class: "wg-pan-arm", id: "wg-pan-arm" }, bodyG);
    mkSvg("path", {
      d: "M232 190 Q262 182 274 156",
      stroke: "#ffffff",
      "stroke-width": "23",
      "stroke-linecap": "round",
      fill: "none",
    }, panArm);
    // Pan handle + skillet bowl + sizzling spice dots
    mkSvg("line", { x1: "272", y1: "152", x2: "300", y2: "132", stroke: "#475569", "stroke-width": "6", "stroke-linecap": "round" }, panArm);
    mkSvg("ellipse", { cx: "312", cy: "124", rx: "21", ry: "9.5", fill: "#1e293b", stroke: "#94a3b8", "stroke-width": "2.4" }, panArm);
    mkSvg("ellipse", { cx: "312", cy: "122", rx: "15", ry: "5", fill: "#f59e0b" }, panArm);
    mkSvg("circle", { cx: "274", cy: "152", r: "13.5", fill: "url(#wgSkin)" }, panArm);

    // Double-breasted white chef coat
    mkSvg("path", {
      d: "M122 178 Q180 162 238 178 L226 244 Q180 256 134 244 Z",
      fill: "#f8fafc",
      stroke: "#cbd5e1",
      "stroke-width": "2.5",
    }, bodyG);
    mkSvg("path", { d: "M162 174 L162 246", stroke: "#e2e8f0", "stroke-width": "2" }, bodyG);
    mkSvg("path", { d: "M198 174 L198 246", stroke: "#e2e8f0", "stroke-width": "2" }, bodyG);
    for (const cy of [196, 214, 232]) {
      mkSvg("circle", { cx: "162", cy, r: "4", fill: "#e6511e" }, bodyG);
      mkSvg("circle", { cx: "198", cy, r: "4", fill: "#e6511e" }, bodyG);
    }
    mkSvg("path", {
      d: "M150 170 Q180 186 210 170 L180 198 Z",
      fill: "#f59e0b",
      stroke: "#d97706",
      "stroke-width": "1.5",
    }, bodyG);

    // Blue head & ears
    mkSvg("circle", { cx: "130", cy: "126", r: "13", fill: "url(#wgSkin)" }, bodyG);
    mkSvg("circle", { cx: "230", cy: "126", r: "13", fill: "url(#wgSkin)" }, bodyG);
    mkSvg("ellipse", { cx: "180", cy: "126", rx: "48", ry: "46", fill: "url(#wgSkin)" }, bodyG);
    mkSvg("ellipse", { cx: "152", cy: "136", rx: "9", ry: "6", fill: "#fb7185", opacity: "0.45" }, bodyG);
    mkSvg("ellipse", { cx: "208", cy: "136", rx: "9", ry: "6", fill: "#fb7185", opacity: "0.45" }, bodyG);

    // Expressive eyebrows
    const leftBrow = mkSvg("path", {
      d: "M154 110 Q164 103 172 109",
      stroke: "#0c4a6e",
      "stroke-width": "3.5",
      "stroke-linecap": "round",
      fill: "none",
    }, bodyG);
    const rightBrow = mkSvg("path", {
      d: "M188 109 Q196 103 206 110",
      stroke: "#0c4a6e",
      "stroke-width": "3.5",
      "stroke-linecap": "round",
      fill: "none",
    }, bodyG);

    // Eyes (right eye can wink!)
    mkSvg("circle", { cx: "163", cy: "123", r: "6.5", fill: "#0f172a" }, bodyG);
    mkSvg("circle", { cx: "165.5", cy: "120.5", r: "2.2", fill: "#ffffff" }, bodyG);
    const rEyeOpen = mkSvg("g", {}, bodyG);
    mkSvg("circle", { cx: "197", cy: "123", r: "6.5", fill: "#0f172a" }, rEyeOpen);
    mkSvg("circle", { cx: "199.5", cy: "120.5", r: "2.2", fill: "#ffffff" }, rEyeOpen);
    const rEyeWink = mkSvg("path", {
      d: "M190 123 Q197 117 204 123",
      stroke: "#0f172a",
      "stroke-width": "3.4",
      "stroke-linecap": "round",
      fill: "none",
      opacity: "0",
    }, bodyG);

    // Nose & dynamic mouth
    mkSvg("path", {
      d: "M177 128 Q180 135 184 128",
      stroke: "#0369a1",
      "stroke-width": "2.4",
      "stroke-linecap": "round",
      fill: "none",
    }, bodyG);
    const mouth = mkSvg("path", {
      d: "M160 143 Q180 162 200 143 Q180 148 160 143 Z",
      fill: "#ffffff",
      stroke: "#0c4a6e",
      "stroke-width": "2",
    }, bodyG);

    // Tall pleated white chef hat (tips on arrival)
    const hatG = mkSvg("g", { class: "wg-hat" }, bodyG);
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

    function setExpression(expr) {
      if (expr === "wink") {
        rEyeOpen.setAttribute("opacity", "0");
        rEyeWink.setAttribute("opacity", "1");
        leftBrow.setAttribute("d", "M154 108 Q164 100 172 108");
        rightBrow.setAttribute("d", "M188 111 Q196 105 206 111");
        mouth.setAttribute("d", "M162 143 Q182 164 202 141 Q182 147 162 143 Z");
      } else if (expr === "excited") {
        rEyeOpen.setAttribute("opacity", "1");
        rEyeWink.setAttribute("opacity", "0");
        leftBrow.setAttribute("d", "M153 105 Q163 96 173 105");
        rightBrow.setAttribute("d", "M187 105 Q197 96 207 105");
        mouth.setAttribute("d", "M159 141 Q180 169 201 141 Q180 146 159 141 Z");
      } else if (expr === "warm") {
        rEyeOpen.setAttribute("opacity", "1");
        rEyeWink.setAttribute("opacity", "0");
        leftBrow.setAttribute("d", "M154 111 Q164 105 172 110");
        rightBrow.setAttribute("d", "M188 110 Q196 105 206 111");
        mouth.setAttribute("d", "M163 144 Q180 158 197 144");
      } else {
        // default big grin
        rEyeOpen.setAttribute("opacity", "1");
        rEyeWink.setAttribute("opacity", "0");
        leftBrow.setAttribute("d", "M154 110 Q164 103 172 109");
        rightBrow.setAttribute("d", "M188 109 Q196 103 206 110");
        mouth.setAttribute("d", "M160 143 Q180 162 200 143 Q180 148 160 143 Z");
      }
    }

    return { svg, panArm, setExpression };
  }

  function showOnce() {
    try {
      if (hasBeenShown()) return;
      if (document.getElementById("wg-welcome-overlay")) return;
      markShown();

      const reduced = prefersReducedMotion();
      const overlay = mk("div", "wg-overlay");
      overlay.id = "wg-welcome-overlay";
      overlay.setAttribute("role", "dialog");
      overlay.setAttribute("aria-modal", "true");
      overlay.setAttribute("aria-label", "Welcome to Twiggy + Genie");

      const poof = mk("div", "wg-poof-ring");
      poof.setAttribute("aria-hidden", "true");
      overlay.appendChild(poof);

      const skipBtn = mk("button", "wg-skip-btn", reduced ? "Continue" : "Skip");
      skipBtn.type = "button";
      skipBtn.setAttribute("aria-label", "Skip welcome animation");
      overlay.appendChild(skipBtn);

      const stage = mk("div", "wg-stage");
      const bubblesHost = mk("div", "wg-bubbles");
      const bubbleNodes = GREETINGS.map((g) => {
        const b = mk("div", "wg-bubble");
        b.style.setProperty("--wg-color", g.color);
        b.style.setProperty("--wg-tilt", g.tilt);
        b.appendChild(mk("span", "wg-bubble-icon", g.icon));
        b.appendChild(mk("span", "", g.text));
        bubblesHost.appendChild(b);
        return b;
      });
      stage.appendChild(bubblesHost);

      const svgWrap = mk("div", "wg-svg-wrap");
      const genie = buildWelcomeGenieSvg();
      svgWrap.appendChild(genie.svg);
      stage.appendChild(svgWrap);

      const quoteWrap = mk("div", "wg-quote-wrap");
      quoteWrap.appendChild(mk("p", "wg-quote-text", "“Welcome to solving problems, the mini way.”"));
      quoteWrap.appendChild(mk("p", "wg-quote-brand", "Twiggy + Genie"));
      stage.appendChild(quoteWrap);

      overlay.appendChild(stage);
      document.body.appendChild(overlay);
      skipBtn.focus();

      const timers = [];
      let closed = false;

      const schedule = (fn, ms) => {
        const id = window.setTimeout(() => {
          if (!closed) fn();
        }, ms);
        timers.push(id);
      };

      const onKeyDown = (ev) => {
        if (ev.key === "Escape") closeNow(false);
      };

      const closeNow = (withPoof) => {
        if (closed) return;
        closed = true;
        for (const id of timers) window.clearTimeout(id);
        document.removeEventListener("keydown", onKeyDown);
        if (withPoof && !reduced) {
          overlay.classList.add("is-poofing");
          window.setTimeout(() => overlay.remove(), 480);
        } else {
          overlay.remove();
        }
      };

      skipBtn.addEventListener("click", (ev) => {
        ev.stopPropagation();
        closeNow(false);
      });
      document.addEventListener("keydown", onKeyDown);

      if (reduced) {
        bubbleNodes.forEach((b) => b.classList.add("is-visible"));
        overlay.classList.add("is-quote-shown");
        overlay.addEventListener("click", () => closeNow(false));
        schedule(() => closeNow(false), 5500);
        return;
      }

      // ~6-second choreographed welcome sequence
      overlay.classList.add("is-entering");

      // Tip chef hat after swirl-out lands
      schedule(() => {
        overlay.classList.remove("is-entering");
        overlay.classList.add("is-bobbing", "is-hat-tip");
      }, 900);

      // Toss 7 multilingual greetings one at a time (~380ms apart)
      GREETINGS.forEach((g, idx) => {
        const atMs = 1120 + idx * 380;
        schedule(() => {
          bubbleNodes[idx].classList.add("is-visible");
          genie.setExpression(g.expr);
          genie.panArm.classList.remove("is-tossing");
          // Force reflow so rapid consecutive pan tosses always replay cleanly
          void genie.panArm.getBoundingClientRect();
          genie.panArm.classList.add("is-tossing");
          overlay.classList.toggle("is-pose-alt", idx % 2 === 1);
        }, atMs);
      });

      // Reveal stylish closing quote
      schedule(() => {
        overlay.classList.remove("is-pose-alt");
        genie.setExpression("excited");
        overlay.classList.add("is-quote-shown");
      }, 3900);

      // Finger snap starburst
      schedule(() => {
        overlay.classList.add("is-snapping");
      }, 5250);

      // Dissolve with smoke poof into the app (~6.0s total)
      schedule(() => {
        closeNow(true);
      }, 5620);
    } catch (_err) {
      // Fail-safe: never block the user from reaching the app
      const leftover = document.getElementById("wg-welcome-overlay");
      if (leftover) leftover.remove();
    }
  }

  window.ChefGenieWelcome = { showOnce, resetFlag };
})();
