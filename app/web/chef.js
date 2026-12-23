/* Chef Genie — refined editorial chef-waiter SVG with nested writing-arm joints,
 * compliment/harsh-tone emotional reactions, pose queue, real cart-bound lined HTML notepad,
 * Web Audio kitchen sounds, and accessible live region.
 *
 * SECURITY: Builds every SVG and HTML node via createElementNS / createElement + textContent.
 * NEVER uses innerHTML, outerHTML, or document.write.
 */
(() => {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  const STATES = [
    "greeting",
    "idle",
    "listening",
    "checking",
    "writing",
    "correcting",
    "declining",
    "asking",
    "reading_back",
    "double_checking",
    "sending",
    "confirmed",
    "tracking",
    "cancelled",
    "error",
    "happy",
    "scared",
  ];

  const STATE_LABELS = {
    greeting: "Greeting",
    idle: "At your service",
    listening: "Listening",
    checking: "Checking kitchen",
    writing: "Taking order",
    correcting: "Updating slip",
    declining: "Safety block",
    asking: "Clarifying",
    reading_back: "Reading back",
    double_checking: "Double-checking",
    sending: "Sending ticket",
    confirmed: "Confirmed",
    tracking: "Tracking",
    cancelled: "Cancelled",
    error: "Oops",
    happy: "Appreciated",
    scared: "Whoa, easy!",
  };

  const DEFAULT_LINES = {
    greeting: "Good evening. What may I prepare for you today?",
    idle: "Standing by at your table.",
    listening: "Listening carefully — go right ahead.",
    checking: "Reviewing safe kitchens and live menus…",
    writing: "Noting that neatly on your order slip.",
    correcting: "Crossing out the old line and updating your slip.",
    declining: "Cannot add that — keeping your rules intact.",
    asking: "One quick detail before I write it down.",
    reading_back: "Here is your slip. Shall I send it to the kitchen?",
    double_checking: "This total exceeds ₹2,000. Please confirm once more.",
    sending: "Tearing the ticket and ringing the kitchen bell.",
    confirmed: "Ticket sent! The kitchen is on it.",
    tracking: "Keeping an eye on your order.",
    cancelled: "Order slip crossed out. Tell me what to adjust.",
    error: "Apologies — we hit a snag in the kitchen.",
    happy: "Thank you kindly! Always a pleasure serving you.",
    scared: "Easy there! Apologies — tell me how to make it right.",
  };

  const TRACKING_LINES = {
    PLACED: "Ticket received in the kitchen queue.",
    ACCEPTED: "Chef accepted your order.",
    PREPARING: "Finishing your dishes on the flame.",
    OUT_FOR_DELIVERY: "Handed off to your rider — on the way.",
    DELIVERED: "Served warm. Enjoy your meal!",
    CANCELLED: "This order was cancelled.",
  };

  /* Lightweight client-side tone detection strictly for cosmetic facial reactions */
  const COMPLIMENT_RE =
    /\b(thank(s|\s+you)|awesome|amazing|great|good\s+(job|bot|chef|work)|nice|love(\s+it|\s+this|\s+you)?|brilliant|perfect|best|superb|well\s+done|chef'?s?\s*kiss|shukriya|dhanyawad|badhiya|mast|shabash|zabardast|kamaal)\b/i;
  const HARSH_RE =
    /\b(stupid|idiot|dumb|useless|worst|terrible|horrible|trash|garbage|pathetic|hate|shut\s*up|wtf|bakwas|bekar|pagal|ghatiya|badtameez|gussa|angry|furious|ridiculous)\b/i;

  function detectTone(text) {
    const clean = String(text || "").trim();
    if (!clean) return null;
    if (HARSH_RE.test(clean)) return "scared";
    const letters = clean.replace(/[^A-Za-z]/g, "");
    const upperRatio = letters.length >= 6 ? clean.replace(/[^A-Z]/g, "").length / letters.length : 0;
    if (upperRatio > 0.72 && (clean.includes("!") || letters.length >= 8)) return "scared";
    if (COMPLIMENT_RE.test(clean)) return "happy";
    return null;
  }

  function s(tag, attrs = {}, parent = null) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) {
      node.setAttribute(k, String(v));
    }
    if (parent) parent.appendChild(node);
    return node;
  }

  function h(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  /* Refined reusable chef-head emblem (editorial proportions) */
  function createHeadLogo(size = 34, className = "chef-head-logo") {
    const wrap = h("span", className);
    wrap.setAttribute("aria-hidden", "true");
    const svg = s("svg", {
      viewBox: "62 12 96 96",
      width: size,
      height: size,
    });
    // Tailored pleated toque
    s("path", {
      d: "M82 54 C69 49, 71 27, 88 26 C92 15, 128 15, 132 26 C149 27, 151 49, 138 54 Z",
      fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 3.4, "stroke-linejoin": "round",
    }, svg);
    s("rect", {
      x: 82, y: 49, width: 56, height: 11, rx: 3,
      fill: "#F2EBE1", stroke: "#1C1613", "stroke-width": 3,
    }, svg);
    s("line", { x1: 98, y1: 27, x2: 98, y2: 46, stroke: "#DED2C1", "stroke-width": 2.4, "stroke-linecap": "round" }, svg);
    s("line", { x1: 110, y1: 24, x2: 110, y2: 46, stroke: "#DED2C1", "stroke-width": 2.4, "stroke-linecap": "round" }, svg);
    s("line", { x1: 122, y1: 27, x2: 122, y2: 46, stroke: "#DED2C1", "stroke-width": 2.4, "stroke-linecap": "round" }, svg);
    // Sculpted face & subtle jaw
    s("path", {
      d: "M86 60 H134 V78 C134 94, 123 102, 110 102 C97 102, 86 94, 86 78 Z",
      fill: "#ECC09D", stroke: "#1C1613", "stroke-width": 3, "stroke-linejoin": "round",
    }, svg);
    // Clean eyes & brows
    s("path", { d: "M94 71 Q100 68 105 71", fill: "none", stroke: "#1C1613", "stroke-width": 2.2, "stroke-linecap": "round" }, svg);
    s("path", { d: "M115 71 Q120 68 126 71", fill: "none", stroke: "#1C1613", "stroke-width": 2.2, "stroke-linecap": "round" }, svg);
    s("circle", { cx: 100, cy: 76, r: 2.5, fill: "#1C1613" }, svg);
    s("circle", { cx: 120, cy: 76, r: 2.5, fill: "#1C1613" }, svg);
    // Neat mustache & warm smile
    s("path", {
      d: "M110 85 C103 82, 95 85, 95 90 C101 90, 106 88, 110 87 C114 88, 119 90, 125 90 C125 85, 117 82, 110 85 Z",
      fill: "#1C1613",
    }, svg);
    s("path", {
      d: "M104 94 Q110 98 116 94",
      fill: "none", stroke: "#1C1613", "stroke-width": 2.2, "stroke-linecap": "round",
    }, svg);
    wrap.appendChild(svg);
    return wrap;
  }

  function createAvatar(size = 24) {
    return createHeadLogo(size, "chef-avatar");
  }

  /* Sleek editorial full-figure Chef Genie SVG with strictly nested writing-arm joints */
  function buildChefSvg() {
    const svg = s("svg", {
      class: "chef-svg",
      viewBox: "0 0 220 242",
      "aria-hidden": "true",
      focusable: "false",
    });

    // Subtle soft elliptical shadow
    s("ellipse", { cx: 110, cy: 228, rx: 52, ry: 7.5, fill: "rgba(28,22,19,0.09)" }, svg);

    const bodyRoot = s("g", { class: "cg-joint cg-body-root", style: "transform-origin:110px 222px" }, svg);

    // Tailored dark trousers & polished shoes
    s("path", { d: "M90 190 L88 220 H105 L108 190 Z", fill: "#221D1A", stroke: "#1C1613", "stroke-width": 2.6, "stroke-linejoin": "round" }, bodyRoot);
    s("path", { d: "M112 190 L115 220 H132 L130 190 Z", fill: "#221D1A", stroke: "#1C1613", "stroke-width": 2.6, "stroke-linejoin": "round" }, bodyRoot);
    s("ellipse", { cx: 94, cy: 222, rx: 11, ry: 4.5, fill: "#1C1613" }, bodyRoot);
    s("ellipse", { cx: 126, cy: 222, rx: 11, ry: 4.5, fill: "#1C1613" }, bodyRoot);

    // Tailored double-breasted chef jacket & long bistro apron
    const torso = s("g", { class: "cg-torso" }, bodyRoot);
    s("path", {
      d: "M74 118 Q110 106 146 118 L142 178 Q110 184 78 178 Z",
      fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2.8, "stroke-linejoin": "round",
    }, torso);
    // Crisp collar lapel V-seam
    s("path", { d: "M92 114 L110 144 L128 114", fill: "none", stroke: "#1C1613", "stroke-width": 2.2, "stroke-linejoin": "round" }, torso);
    // Refined saffron cravat / neckerchief
    s("path", { d: "M98 114 L110 132 L122 114 Z", fill: "#E6511E", stroke: "#1C1613", "stroke-width": 2 }, torso);
    // Tailored brass buttons
    for (const [cx, cy] of [[101, 138], [119, 138], [101, 150], [119, 150]]) {
      s("circle", { cx, cy, r: 2.3, fill: "#D99216", stroke: "#1C1613", "stroke-width": 1.1 }, torso);
    }
    // Pocket square accent
    s("polygon", { points: "126,133 135,133 134,127 129,129", fill: "#1B6B45" }, torso);
    s("line", { x1: 124, y1: 134, x2: 136, y2: 134, stroke: "#1C1613", "stroke-width": 1.8, "stroke-linecap": "round" }, torso);

    // Long charcoal bistro waist apron
    s("path", {
      d: "M80 158 H140 L143 206 Q110 212 77 206 Z",
      fill: "#2A231F", stroke: "#1C1613", "stroke-width": 2.6, "stroke-linejoin": "round",
    }, torso);
    // Saffron apron waistband & stitching
    s("rect", { x: 78, y: 155, width: 64, height: 7, rx: 3, fill: "#E6511E", stroke: "#1C1613", "stroke-width": 2 }, torso);
    s("rect", { x: 96, y: 171, width: 28, height: 17, rx: 3, fill: "#1C1613", opacity: 0.42 }, torso);
    s("line", { x1: 98, y1: 175, x2: 122, y2: 175, stroke: "#D99216", "stroke-width": 1.6, "stroke-linecap": "round", opacity: 0.8 }, torso);

    // Neck
    s("rect", { x: 102, y: 100, width: 16, height: 16, rx: 5, fill: "#E3B38F", stroke: "#1C1613", "stroke-width": 2.2 }, bodyRoot);

    // ===== LEFT SERVING ARM (shoulder -> elbow with crisp dark outline) =====
    const leftShoulder = s("g", { class: "cg-joint cg-left-shoulder" }, bodyRoot);
    s("line", { x1: 80, y1: 124, x2: 58, y2: 148, stroke: "#1C1613", "stroke-width": 17, "stroke-linecap": "round" }, leftShoulder);
    s("line", { x1: 80, y1: 124, x2: 58, y2: 148, stroke: "#FFFDF9", "stroke-width": 11.8, "stroke-linecap": "round" }, leftShoulder);
    const leftElbow = s("g", { class: "cg-joint cg-left-elbow" }, leftShoulder);
    s("line", { x1: 58, y1: 148, x2: 46, y2: 132, stroke: "#1C1613", "stroke-width": 15, "stroke-linecap": "round" }, leftElbow);
    s("line", { x1: 58, y1: 148, x2: 46, y2: 132, stroke: "#FFFDF9", "stroke-width": 10.2, "stroke-linecap": "round" }, leftElbow);
    s("circle", { cx: 48, cy: 134, r: 5.5, fill: "#E6511E", stroke: "#1C1613", "stroke-width": 1.6 }, leftElbow);
    s("circle", { cx: 43, cy: 129, r: 7.5, fill: "#ECC09D", stroke: "#1C1613", "stroke-width": 2.4 }, leftElbow);

    // Thumbs-up & check prop (confirmed / ACCEPTED)
    const thumbProp = s("g", { class: "cg-prop cg-prop-thumb" }, leftElbow);
    s("rect", { x: 40, y: 112, width: 6.5, height: 14, rx: 3.2, fill: "#ECC09D", stroke: "#1C1613", "stroke-width": 2 }, thumbProp);
    s("circle", { cx: 26, cy: 108, r: 8.5, fill: "#1B6B45", stroke: "#1C1613", "stroke-width": 1.8 }, thumbProp);
    s("path", { d: "M22 108 L25.5 111.5 L31 105", fill: "none", stroke: "#FFF", "stroke-width": 2.2, "stroke-linecap": "round", "stroke-linejoin": "round" }, thumbProp);

    // Leather-bound menu booklet (checking)
    const menuProp = s("g", { class: "cg-prop cg-prop-menu" }, bodyRoot);
    s("rect", { x: 24, y: 122, width: 30, height: 38, rx: 3.5, fill: "#1B6B45", stroke: "#1C1613", "stroke-width": 2.4 }, menuProp);
    s("rect", { class: "cg-menu-page", x: 30, y: 126, width: 20, height: 30, rx: 2, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 1.4 }, menuProp);
    s("line", { x1: 34, y1: 135, x2: 46, y2: 135, stroke: "#6C5E54", "stroke-width": 1.8 }, menuProp);
    s("line", { x1: 34, y1: 143, x2: 45, y2: 143, stroke: "#6C5E54", "stroke-width": 1.8 }, menuProp);

    // Guest bill / check presenter (reading_back / double_checking)
    const billProp = s("g", { class: "cg-prop cg-prop-bill" }, bodyRoot);
    s("rect", { x: 18, y: 104, width: 36, height: 48, rx: 3, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2.2 }, billProp);
    s("line", { x1: 24, y1: 116, x2: 48, y2: 116, stroke: "#E6511E", "stroke-width": 2.4, "stroke-linecap": "round" }, billProp);
    s("line", { x1: 24, y1: 126, x2: 46, y2: 126, stroke: "#6C5E54", "stroke-width": 1.8 }, billProp);
    s("line", { x1: 24, y1: 134, x2: 42, y2: 134, stroke: "#6C5E54", "stroke-width": 1.8 }, billProp);
    s("line", { x1: 24, y1: 143, x2: 48, y2: 143, stroke: "#1C1613", "stroke-width": 2.2 }, billProp);

    // Saute pan tossing (PREPARING)
    const panProp = s("g", { class: "cg-prop cg-prop-pan" }, bodyRoot);
    s("line", { x1: 58, y1: 148, x2: 34, y2: 140, stroke: "#1C1613", "stroke-width": 4.5, "stroke-linecap": "round" }, panProp);
    s("path", { d: "M8 136 L38 136 L34 146 L12 146 Z", fill: "#2A231F", stroke: "#1C1613", "stroke-width": 2 }, panProp);
    s("path", { class: "cg-steam", d: "M18 130 Q14 122 20 116", fill: "none", stroke: "#D99216", "stroke-width": 2.2, "stroke-linecap": "round" }, panProp);
    s("path", { class: "cg-steam", d: "M28 129 Q24 121 30 115", fill: "none", stroke: "#E6511E", "stroke-width": 2, "stroke-linecap": "round" }, panProp);

    // Silver cloche serving platter (DELIVERED)
    const clocheProp = s("g", { class: "cg-prop cg-prop-cloche" }, bodyRoot);
    s("rect", { x: 8, y: 146, width: 52, height: 5.5, rx: 2.5, fill: "#D99216", stroke: "#1C1613", "stroke-width": 2 }, clocheProp);
    s("path", { d: "M13 146 A21 19 0 0 1 55 146 Z", fill: "#F2EBE1", stroke: "#1C1613", "stroke-width": 2.2 }, clocheProp);
    s("circle", { cx: 34, cy: 123, r: 3.5, fill: "#D99216", stroke: "#1C1613", "stroke-width": 1.8 }, clocheProp);
    s("path", { class: "cg-steam", d: "M24 118 Q20 110 25 104", fill: "none", stroke: "#1B6B45", "stroke-width": 2, "stroke-linecap": "round" }, clocheProp);

    // Tiny pocket notepad drawn right under his writing hand (visible during writing/correcting)
    const padProp = s("g", { class: "cg-prop cg-prop-pad" }, bodyRoot);
    s("rect", { x: 162, y: 142, width: 38, height: 48, rx: 4, fill: "#FFFDF8", stroke: "#1C1613", "stroke-width": 2.2 }, padProp);
    s("line", { x1: 168, y1: 152, x2: 194, y2: 152, stroke: "#E6511E", "stroke-width": 2 }, padProp);
    s("path", { class: "cg-stroke-draw cg-ink-1", d: "M168 161 H193", fill: "none", stroke: "#1C1613", "stroke-width": 2, "stroke-linecap": "round" }, padProp);
    s("path", { class: "cg-stroke-draw cg-ink-2", d: "M168 170 H190", fill: "none", stroke: "#1C1613", "stroke-width": 2, "stroke-linecap": "round" }, padProp);
    s("path", { class: "cg-stroke-draw cg-ink-3", d: "M168 179 H187", fill: "none", stroke: "#1B6B45", "stroke-width": 2, "stroke-linecap": "round" }, padProp);

    // ===== RIGHT WRITING ARM — STRICTLY NESTED JOINTS (shoulder -> elbow -> wrist -> pencil) =====
    const armShoulder = s("g", { id: "cg-arm-shoulder", class: "cg-joint cg-arm-shoulder" }, bodyRoot);
    s("line", { x1: 140, y1: 124, x2: 162, y2: 148, stroke: "#1C1613", "stroke-width": 17, "stroke-linecap": "round" }, armShoulder);
    s("line", { x1: 140, y1: 124, x2: 162, y2: 148, stroke: "#FFFDF9", "stroke-width": 11.8, "stroke-linecap": "round" }, armShoulder);

    const armElbow = s("g", { id: "cg-arm-elbow", class: "cg-joint cg-arm-elbow" }, armShoulder);
    s("line", { x1: 162, y1: 148, x2: 178, y2: 132, stroke: "#1C1613", "stroke-width": 15, "stroke-linecap": "round" }, armElbow);
    s("line", { x1: 162, y1: 148, x2: 178, y2: 132, stroke: "#FFFDF9", "stroke-width": 10.2, "stroke-linecap": "round" }, armElbow);
    s("circle", { cx: 176, cy: 134, r: 5.5, fill: "#E6511E", stroke: "#1C1613", "stroke-width": 1.6 }, armElbow);

    const armWrist = s("g", { id: "cg-arm-wrist", class: "cg-joint cg-arm-wrist" }, armElbow);
    const pencil = s("g", { id: "cg-pencil", class: "cg-joint cg-pencil" }, armWrist);
    s("rect", {
      x: 179, y: 118, width: 6, height: 27, rx: 1.5,
      transform: "rotate(26 182 132)",
      fill: "#D99216", stroke: "#1C1613", "stroke-width": 1.9,
    }, pencil);
    s("polygon", {
      points: "174,144 180,141 173,152",
      fill: "#ECC09D", stroke: "#1C1613", "stroke-width": 1.6, "stroke-linejoin": "round",
    }, pencil);
    s("circle", { cx: 173, cy: 152, r: 1.3, fill: "#1C1613" }, pencil);
    s("circle", { cx: 180, cy: 131, r: 7.5, fill: "#ECC09D", stroke: "#1C1613", "stroke-width": 2.4 }, armWrist);

    // ===== REFINED HEAD, TAILORED JAW, EXPRESSIVE BROWS & HAT =====
    const head = s("g", { class: "cg-joint cg-head" }, bodyRoot);
    const hat = s("g", { class: "cg-joint cg-hat" }, head);
    s("path", {
      d: "M82 54 C69 49, 71 27, 88 26 C92 14, 128 14, 132 26 C149 27, 151 49, 138 54 Z",
      fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 3, "stroke-linejoin": "round",
    }, hat);
    s("rect", { x: 82, y: 49, width: 56, height: 11, rx: 3, fill: "#F2EBE1", stroke: "#1C1613", "stroke-width": 2.6 }, hat);
    s("line", { x1: 98, y1: 27, x2: 98, y2: 46, stroke: "#DED2C1", "stroke-width": 2.2, "stroke-linecap": "round" }, hat);
    s("line", { x1: 110, y1: 24, x2: 110, y2: 46, stroke: "#DED2C1", "stroke-width": 2.2, "stroke-linecap": "round" }, hat);
    s("line", { x1: 122, y1: 27, x2: 122, y2: 46, stroke: "#DED2C1", "stroke-width": 2.2, "stroke-linecap": "round" }, hat);

    // Hair sideburns & ears
    s("path", { d: "M84 60 L82 76 L88 76 L88 60 Z", fill: "#2A231F" }, head);
    s("path", { d: "M136 60 L138 76 L132 76 L132 60 Z", fill: "#2A231F" }, head);
    s("ellipse", { cx: 83, cy: 79, rx: 4.5, ry: 6.5, fill: "#E3B38F", stroke: "#1C1613", "stroke-width": 2.2 }, head);
    s("ellipse", { cx: 137, cy: 79, rx: 4.5, ry: 6.5, fill: "#E3B38F", stroke: "#1C1613", "stroke-width": 2.2 }, head);

    // Sculpted adult face shape
    s("path", {
      d: "M86 60 H134 V78 C134 95, 123 105, 110 105 C97 105, 86 95, 86 78 Z",
      fill: "#ECC09D", stroke: "#1C1613", "stroke-width": 2.8, "stroke-linejoin": "round",
    }, head);
    // Subtle nose bridge
    s("path", { d: "M110 76 L108 84 Q110 86 112 84", fill: "none", stroke: "#C99672", "stroke-width": 1.8, "stroke-linecap": "round" }, head);

    // Articulated eyebrows
    const brows = s("g", { class: "cg-joint cg-brows" }, head);
    s("path", { d: "M93 70 Q100 66 105 70", fill: "none", stroke: "#1C1613", "stroke-width": 2.4, "stroke-linecap": "round" }, brows);
    s("path", { d: "M115 70 Q120 66 127 70", fill: "none", stroke: "#1C1613", "stroke-width": 2.4, "stroke-linecap": "round" }, brows);

    // Eye variants: normal, happy squinted arcs, scared wide whites
    const eyesNorm = s("g", { class: "cg-eyes-norm" }, head);
    s("circle", { cx: 100, cy: 77, r: 2.8, fill: "#1C1613" }, eyesNorm);
    s("circle", { cx: 120, cy: 77, r: 2.8, fill: "#1C1613" }, eyesNorm);

    const eyesHappy = s("g", { class: "cg-eyes-happy" }, head);
    s("path", { d: "M95 77 Q100 72 105 77", fill: "none", stroke: "#1C1613", "stroke-width": 2.4, "stroke-linecap": "round" }, eyesHappy);
    s("path", { d: "M115 77 Q120 72 125 77", fill: "none", stroke: "#1C1613", "stroke-width": 2.4, "stroke-linecap": "round" }, eyesHappy);

    const eyesScared = s("g", { class: "cg-eyes-scared" }, head);
    s("circle", { cx: 100, cy: 77, r: 5, fill: "#FFF", stroke: "#1C1613", "stroke-width": 1.8 }, eyesScared);
    s("circle", { cx: 120, cy: 77, r: 5, fill: "#FFF", stroke: "#1C1613", "stroke-width": 1.8 }, eyesScared);
    s("circle", { cx: 100, cy: 77, r: 1.8, fill: "#1C1613" }, eyesScared);
    s("circle", { cx: 120, cy: 77, r: 1.8, fill: "#1C1613" }, eyesScared);

    const lids = s("g", { class: "cg-eyelids" }, head);
    s("rect", { x: 95, y: 73, width: 10, height: 8, rx: 4, fill: "#ECC09D" }, lids);
    s("rect", { x: 115, y: 73, width: 10, height: 8, rx: 4, fill: "#ECC09D" }, lids);

    // Subtle cheek blush + tailored handlebar mustache
    s("ellipse", { cx: 92, cy: 84, rx: 4.5, ry: 2.3, fill: "#E58B73", opacity: 0.42 }, head);
    s("ellipse", { cx: 128, cy: 84, rx: 4.5, ry: 2.3, fill: "#E58B73", opacity: 0.42 }, head);
    s("path", {
      d: "M110 87 C103 84, 95 86, 94 92 C100 92, 106 90, 110 89 C114 90, 120 92, 126 92 C125 86, 117 84, 110 87 Z",
      fill: "#1C1613",
    }, head);

    // Mouth variants
    s("path", { class: "cg-mouth-smile", d: "M103 95 Q110 100 117 95", fill: "none", stroke: "#1C1613", "stroke-width": 2.2, "stroke-linecap": "round" }, head);
    s("path", { class: "cg-mouth-beam", d: "M100 94 Q110 104 120 94 Z", fill: "#FFF", stroke: "#1C1613", "stroke-width": 2, "stroke-linejoin": "round" }, head);
    s("ellipse", { class: "cg-mouth-talk", cx: 110, cy: 96, rx: 4.2, ry: 2.8, fill: "#C43F12", stroke: "#1C1613", "stroke-width": 1.8 }, head);
    s("line", { class: "cg-mouth-flat", x1: 103, y1: 96, x2: 117, y2: 96, stroke: "#1C1613", "stroke-width": 2.2, "stroke-linecap": "round" }, head);
    s("circle", { class: "cg-mouth-wow", cx: 110, cy: 96, r: 3.8, fill: "#1C1613" }, head);
    s("path", { class: "cg-mouth-scared", d: "M101 97 Q105.5 93 110 97 Q114.5 101 119 97", fill: "none", stroke: "#1C1613", "stroke-width": 2.1, "stroke-linecap": "round" }, head);

    // ===== FLOATING STATE PROPS =====
    const qProp = s("g", { class: "cg-prop cg-prop-question" }, svg);
    s("circle", { cx: 170, cy: 48, r: 13, fill: "#D99216", stroke: "#1C1613", "stroke-width": 2.2 }, qProp);
    const qTxt = s("text", { x: 170, y: 54, "text-anchor": "middle", "font-size": 17, "font-weight": 800, fill: "#FFFDF9" }, qProp);
    qTxt.textContent = "?";

    // Compliment sparkles (happy)
    const spProp = s("g", { class: "cg-prop cg-prop-sparkle" }, svg);
    s("path", { d: "M164 40 L167 48 L175 51 L167 54 L164 62 L161 54 L153 51 L161 48 Z", fill: "#D99216", stroke: "#1C1613", "stroke-width": 1.6 }, spProp);
    s("path", { d: "M56 36 L58 42 L64 44 L58 46 L56 52 L54 46 L48 44 L54 42 Z", fill: "#E6511E" }, spProp);

    // Nervous sweat drop (scared)
    const swProp = s("g", { class: "cg-prop cg-prop-sweat" }, svg);
    s("path", { d: "M145 50 C145 50 139 60 139 65 A6 6 0 0 0 151 65 C151 60 145 50 145 50 Z", fill: "#8AC7E8", stroke: "#1C1613", "stroke-width": 1.8 }, swProp);

    const shProp = s("g", { class: "cg-prop cg-prop-shield" }, svg);
    s("path", { d: "M172 40 L188 46 V58 C188 68 180 74 172 78 C164 74 156 68 156 58 V46 Z", fill: "#1B6B45", stroke: "#1C1613", "stroke-width": 2.2 }, shProp);
    s("line", { x1: 165, y1: 52, x2: 179, y2: 66, stroke: "#FFFDF9", "stroke-width": 2.5, "stroke-linecap": "round" }, shProp);
    s("line", { x1: 179, y1: 52, x2: 165, y2: 66, stroke: "#FFFDF9", "stroke-width": 2.5, "stroke-linecap": "round" }, shProp);

    const alProp = s("g", { class: "cg-prop cg-prop-alert" }, svg);
    s("rect", { x: 148, y: 24, width: 62, height: 22, rx: 11, fill: "#E6511E", stroke: "#1C1613", "stroke-width": 2 }, alProp);
    const alTxt = s("text", { x: 179, y: 39, "text-anchor": "middle", "font-size": 11, "font-weight": 800, fill: "#FFFDF9" }, alProp);
    alTxt.textContent = ">₹2,000";

    const bellProp = s("g", { class: "cg-prop cg-prop-bell" }, svg);
    s("path", { d: "M170 98 A14 14 0 0 1 198 98 Z", fill: "#D99216", stroke: "#1C1613", "stroke-width": 2.2 }, bellProp);
    s("rect", { x: 167, y: 98, width: 34, height: 5, rx: 2.5, fill: "#1C1613" }, bellProp);
    s("circle", { cx: 184, cy: 82, r: 3, fill: "#1C1613" }, bellProp);

    const ticketProp = s("g", { class: "cg-prop cg-prop-ticket" }, svg);
    s("rect", { x: 162, y: 46, width: 26, height: 32, rx: 3, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2 }, ticketProp);
    s("line", { x1: 167, y1: 56, x2: 183, y2: 56, stroke: "#E6511E", "stroke-width": 2 }, ticketProp);
    s("line", { x1: 167, y1: 64, x2: 180, y2: 64, stroke: "#6C5E54", "stroke-width": 1.8 }, ticketProp);

    const cancelProp = s("g", { class: "cg-prop cg-prop-cancel" }, svg);
    s("rect", { x: 158, y: 42, width: 32, height: 38, rx: 4, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2.2 }, cancelProp);
    s("line", { x1: 162, y1: 46, x2: 186, y2: 76, stroke: "#E6511E", "stroke-width": 3.2, "stroke-linecap": "round" }, cancelProp);
    s("line", { x1: 186, y1: 46, x2: 162, y2: 76, stroke: "#E6511E", "stroke-width": 3.2, "stroke-linecap": "round" }, cancelProp);

    const scProp = s("g", { class: "cg-prop cg-prop-scooter" }, svg);
    s("circle", { cx: 154, cy: 206, r: 6, fill: "#1C1613" }, scProp);
    s("circle", { cx: 178, cy: 206, r: 6, fill: "#1C1613" }, scProp);
    s("path", { d: "M150 202 L162 202 L168 190 L176 190 L180 202", fill: "none", stroke: "#E6511E", "stroke-width": 3.2, "stroke-linecap": "round", "stroke-linejoin": "round" }, scProp);
    s("rect", { x: 146, y: 188, width: 12, height: 10, rx: 2, fill: "#D99216", stroke: "#1C1613", "stroke-width": 1.8 }, scProp);

    return svg;
  }

  /* Built-in Web Audio API kitchen sound synth (ZERO remote audio files or CDN) */
  const SOUND_KEY = "twiggy_chef_sound";
  let audioCtx = null;
  let lastHoverSoundAt = 0;
  let soundEnabled = true;
  try {
    const saved = window.localStorage.getItem(SOUND_KEY);
    if (saved === "off") soundEnabled = false;
  } catch (_e) {
    /* ignore */
  }

  function ensureAudio() {
    if (!soundEnabled) return null;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!audioCtx) audioCtx = new Ctx();
    if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
    return audioCtx;
  }

  document.addEventListener("pointerdown", () => ensureAudio(), { once: true, passive: true });
  document.addEventListener("keydown", () => ensureAudio(), { once: true, passive: true });

  function playTone(ctx, freq, startOffset, duration, gainPeak, type = "sine", endFreq = null) {
    const now = ctx.currentTime + startOffset;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    if (endFreq !== null) osc.frequency.exponentialRampToValueAtTime(Math.max(40, endFreq), now + duration);
    gain.gain.setValueAtTime(0.0001, now);
    gain.gain.linearRampToValueAtTime(gainPeak, now + 0.012);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + duration + 0.02);
  }

  function playChefSound(kind) {
    const ctx = ensureAudio();
    if (!ctx || ctx.state !== "running") return;
    if (kind === "hover") {
      const now = Date.now();
      if (now - lastHoverSoundAt < 850) return;
      lastHoverSoundAt = now;
      playTone(ctx, 523.25, 0, 0.14, 0.055, "triangle", 659.25);
    } else if (kind === "bell") {
      playTone(ctx, 1567.98, 0, 0.62, 0.075, "sine");
      playTone(ctx, 3135.96, 0, 0.4, 0.032, "sine");
    } else if (kind === "wave" || kind === "happy") {
      playTone(ctx, 523.25, 0, 0.14, 0.06, "triangle");
      playTone(ctx, 659.25, 0.1, 0.16, 0.065, "triangle");
      playTone(ctx, 783.99, 0.21, 0.26, 0.07, "triangle");
    } else if (kind === "scared") {
      playTone(ctx, 380, 0, 0.18, 0.06, "sawtooth", 210);
    } else if (kind === "boop") {
      playTone(ctx, 320, 0, 0.18, 0.08, "sine", 680);
    } else if (kind === "salute") {
      playTone(ctx, 880, 0, 0.07, 0.06, "triangle");
      playTone(ctx, 1174.66, 0.09, 0.11, 0.065, "triangle");
    }
  }

  const TOUCH_REACTIONS = [
    { name: "bell", sound: "bell", text: "Ding! At your service — craving something refined?" },
    { name: "wave", sound: "wave", text: "Good evening! Tell me what you feel like eating." },
    { name: "boop", sound: "boop", text: "Pardon my toque — right back to your order!" },
    { name: "salute", sound: "salute", text: "Pencil poised. Ready to take your order!" },
  ];

  function createController(container, options = {}) {
    clear(container);
    container.classList.add("chef-stage");
    if (options.compact) container.classList.add("chef-stage-compact");
    container.setAttribute("data-state", "greeting");

    const liveRegion = h("div", "chef-sr-only");
    liveRegion.setAttribute("role", "status");
    liveRegion.setAttribute("aria-live", "polite");

    const figWrap = h("div", "chef-figure-wrap");
    figWrap.tabIndex = 0;
    figWrap.setAttribute("role", "button");
    figWrap.setAttribute("aria-label", "Interact with Chef Genie");
    figWrap.title = "Hover or tap Chef Genie";
    figWrap.appendChild(buildChefSvg());

    const desk = h("div", "chef-desk");
    const speechRow = h("div", "chef-speech-row");
    const leftMeta = h("div", "");
    leftMeta.style.display = "flex";
    leftMeta.style.alignItems = "center";
    leftMeta.style.gap = "0.45rem";
    const statePill = h("span", "chef-state-pill", STATE_LABELS.greeting);
    const orderBadge = h("span", "chef-order-badge hidden");
    leftMeta.appendChild(statePill);
    leftMeta.appendChild(orderBadge);

    const soundBtn = h("button", soundEnabled ? "chef-sound-btn is-on" : "chef-sound-btn", soundEnabled ? "Sound: On" : "Sound: Off");
    soundBtn.type = "button";
    soundBtn.setAttribute("aria-pressed", String(soundEnabled));
    soundBtn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      soundEnabled = !soundEnabled;
      try {
        window.localStorage.setItem(SOUND_KEY, soundEnabled ? "on" : "off");
      } catch (_e) {
        /* ignore */
      }
      soundBtn.classList.toggle("is-on", soundEnabled);
      soundBtn.textContent = soundEnabled ? "Sound: On" : "Sound: Off";
      soundBtn.setAttribute("aria-pressed", String(soundEnabled));
      if (soundEnabled) playChefSound("wave");
    });

    speechRow.appendChild(leftMeta);
    speechRow.appendChild(soundBtn);

    const statusText = h("div", "chef-status-text", DEFAULT_LINES.greeting);

    const notepad = h("div", "chef-notepad");
    notepad.setAttribute("aria-label", "Order notepad");
    const padHead = h("div", "chef-notepad-head");
    const padTitle = h("span", "", "Order Slip");
    const padMeta = h("span", "", "0 items");
    padHead.appendChild(padTitle);
    padHead.appendChild(padMeta);

    const padList = h("div", "chef-notepad-list");
    padList.appendChild(h("div", "chef-pad-empty", "Waiting for your first dish..."));
    const padTotal = h("div", "chef-pad-total hidden");
    padTotal.appendChild(h("span", "", "Total"));
    const padTotalVal = h("span", "", "₹0");
    padTotal.appendChild(padTotalVal);

    notepad.appendChild(padHead);
    notepad.appendChild(padList);
    notepad.appendChild(padTotal);

    desk.appendChild(speechRow);
    desk.appendChild(statusText);
    if (options.showNotepad !== false) desk.appendChild(notepad);

    container.appendChild(liveRegion);
    container.appendChild(figWrap);
    container.appendChild(desk);

    const reducedMotion = () =>
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const minPoseMs = reducedMotion() ? 0 : (options.minPoseMs ?? 1000);
    let currentState = "greeting";
    let lastPoseAt = 0;
    let queue = [];
    let timer = null;
    let lastCartSnapshot = new Map();
    let reactTimer = null;
    let reactIdx = 0;
    let lastRealMsg = DEFAULT_LINES.greeting;

    function triggerReaction(reactName, soundKind, tempText, durationMs = 1100) {
      if (reactTimer) {
        clearTimeout(reactTimer);
        reactTimer = null;
      }
      container.setAttribute("data-react", reactName);
      playChefSound(soundKind);
      if (tempText) {
        statusText.textContent = tempText;
        liveRegion.textContent = tempText;
      }
      reactTimer = setTimeout(() => {
        reactTimer = null;
        container.removeAttribute("data-react");
        if (tempText) statusText.textContent = lastRealMsg;
      }, durationMs);
    }

    figWrap.addEventListener("pointerenter", () => {
      if (reactTimer) return;
      const hint = ["idle", "greeting"].includes(currentState) ? "At your service — tap me!" : null;
      triggerReaction("peek", "hover", hint, 680);
    });
    figWrap.addEventListener("pointerleave", () => {
      if (container.getAttribute("data-react") === "peek") {
        if (reactTimer) {
          clearTimeout(reactTimer);
          reactTimer = null;
        }
        container.removeAttribute("data-react");
        statusText.textContent = lastRealMsg;
      }
    });
    const handleTap = () => {
      const r = TOUCH_REACTIONS[reactIdx % TOUCH_REACTIONS.length];
      reactIdx += 1;
      triggerReaction(r.name, r.sound, r.text, 1450);
    };
    figWrap.addEventListener("click", handleTap);
    figWrap.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        handleTap();
      }
    });

    function applyPose(name, data = {}) {
      const safeName = STATES.includes(name) ? name : "idle";
      currentState = safeName;
      lastPoseAt = Date.now();
      container.setAttribute("data-state", safeName);
      if (safeName === "tracking" && data.status) {
        container.setAttribute("data-substate", String(data.status).toUpperCase());
      } else {
        container.removeAttribute("data-substate");
      }

      if (safeName === "happy") playChefSound("happy");
      else if (safeName === "scared") playChefSound("scared");

      const label =
        safeName === "tracking" && data.status
          ? String(data.status).replaceAll("_", " ")
          : STATE_LABELS[safeName] || safeName;
      statePill.textContent = label;
      statePill.classList.toggle("is-safe", ["confirmed", "declining", "tracking", "happy"].includes(safeName));
      statePill.classList.toggle("is-alert", safeName === "scared");

      let msg = data.message;
      if (!msg) {
        if (safeName === "tracking" && data.status) {
          msg = TRACKING_LINES[String(data.status).toUpperCase()] || DEFAULT_LINES.tracking;
        } else {
          msg = DEFAULT_LINES[safeName] || "";
        }
      }
      lastRealMsg = msg;
      statusText.textContent = msg;

      if (data.orderId) {
        orderBadge.textContent = `Order #${String(data.orderId).slice(0, 8)}`;
        orderBadge.classList.remove("hidden");
      } else if (safeName === "greeting" || safeName === "cancelled") {
        orderBadge.classList.add("hidden");
      }

      if (data.announce !== false) {
        liveRegion.textContent = data.announcement || `${label}: ${msg}`;
      }
    }

    function drainQueue() {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (!queue.length) return;
      const elapsed = Date.now() - lastPoseAt;
      const wait = Math.max(0, minPoseMs - elapsed);
      if (wait > 0) {
        timer = setTimeout(() => {
          timer = null;
          const next = queue.shift();
          if (next) applyPose(next.name, next.data);
          drainQueue();
        }, wait);
        return;
      }
      const next = queue.shift();
      if (next) applyPose(next.name, next.data);
      drainQueue();
    }

    function setState(name, data = {}) {
      if (data.immediate || reducedMotion() || currentState === name) {
        queue = [];
        if (timer) {
          clearTimeout(timer);
          timer = null;
        }
        applyPose(name, data);
        return;
      }
      const elapsed = Date.now() - lastPoseAt;
      if (!queue.length && elapsed >= minPoseMs) {
        applyPose(name, data);
      } else {
        queue.push({ name, data });
        if (queue.length > 6) queue.splice(0, queue.length - 6);
        drainQueue();
      }
    }

    function updateCart(cart, opts = {}) {
      clear(padList);
      const items = cart && Array.isArray(cart.items) ? cart.items : [];
      const totalQty = items.reduce((acc, it) => acc + Number(it.quantity || 0), 0);
      padTitle.textContent =
        cart && cart.restaurant && cart.restaurant.name ? cart.restaurant.name : "Order Slip";
      padMeta.textContent = `${totalQty} item${totalQty === 1 ? "" : "s"}`;

      if (opts.struckText) {
        const struck = h("div", "chef-pad-line is-strike");
        struck.appendChild(h("span", "", opts.struckText));
        struck.appendChild(h("span", "chef-pad-price", "edited"));
        padList.appendChild(struck);
      }

      if (!items.length) {
        padList.appendChild(h("div", "chef-pad-empty", opts.emptyText || "Waiting for your first dish..."));
        padTotal.classList.add("hidden");
        lastCartSnapshot = new Map();
        return;
      }

      const nextSnap = new Map();
      if (opts.showRemoved) {
        for (const [oldId, oldItem] of lastCartSnapshot.entries()) {
          if (!items.some((it) => it.dish_id === oldId)) {
            const struck = h("div", "chef-pad-line is-strike");
            struck.appendChild(h("span", "", `${oldItem.quantity} × ${oldItem.name}`));
            struck.appendChild(h("span", "chef-pad-price", `₹${oldItem.line_total}`));
            padList.appendChild(struck);
          }
        }
      }

      for (const item of items) {
        const prev = lastCartSnapshot.get(item.dish_id);
        const changed = !prev || prev.quantity !== item.quantity;
        const row = h("div", changed ? "chef-pad-line is-new" : "chef-pad-line");
        row.appendChild(h("span", "", `${item.quantity} × ${item.name}`));
        row.appendChild(h("span", "chef-pad-price", `₹${item.line_total}`));
        padList.appendChild(row);
        nextSnap.set(item.dish_id, { ...item });
      }
      lastCartSnapshot = nextSnap;

      padTotalVal.textContent = `₹${cart.total ?? 0}`;
      padTotal.classList.remove("hidden");
    }

    return { setState, updateCart, getState: () => currentState };
  }

  window.ChefGenie = {
    STATES,
    detectTone,
    mount: createController,
    createHeadLogo,
    createAvatar,
  };
})();
