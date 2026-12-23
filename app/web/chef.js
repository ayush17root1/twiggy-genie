/* Chef Genie — original inline SVG chef-waiter with nested writing-arm joints,
 * pose queue, real cart-bound lined HTML notepad, and accessible live region.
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
  ];

  const STATE_LABELS = {
    greeting: "Greeting",
    idle: "At your service",
    listening: "Listening",
    checking: "Checking kitchen",
    writing: "Writing order",
    correcting: "Updating note",
    declining: "Safety block",
    asking: "Clarifying",
    reading_back: "Reading back",
    double_checking: "Double-checking",
    sending: "Sending ticket",
    confirmed: "Confirmed",
    tracking: "Tracking",
    cancelled: "Cancelled",
    error: "Oops",
  };

  const DEFAULT_LINES = {
    greeting: "What can I get you today?",
    idle: "Ready whenever you are.",
    listening: "Got you — taking that down...",
    checking: "Flipping through safe kitchens...",
    writing: "Noted on your order slip.",
    correcting: "Updated your slip cleanly.",
    declining: "Can't add that — keeping you safe.",
    asking: "One quick question before I write it down.",
    reading_back: "Here's your slip — shall I send it to the kitchen?",
    double_checking: "This is above ₹2,000. Confirm one more time?",
    sending: "Tearing off your ticket and ringing the bell!",
    confirmed: "Sent to the kitchen! Thumbs up.",
    tracking: "Keeping an eye on your order.",
    cancelled: "Ticket crossed out. Let's adjust it.",
    error: "Sorry — hit a tiny snag in the kitchen.",
  };

  const TRACKING_LINES = {
    PLACED: "Ticket is in the kitchen queue.",
    ACCEPTED: "Chef accepted your order!",
    PREPARING: "Tossing your dishes fresh on the flame.",
    OUT_FOR_DELIVERY: "Rider is on the way — waving them off!",
    DELIVERED: "Served hot! Enjoy your meal.",
    CANCELLED: "This order was cancelled.",
  };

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

  /* Reusable small chef-head emblem made from the exact same Chef Genie character */
  function createHeadLogo(size = 34, className = "chef-head-logo") {
    const wrap = h("span", className);
    wrap.setAttribute("aria-hidden", "true");
    const svg = s("svg", {
      viewBox: "56 18 108 102",
      width: size,
      height: size,
    });
    // Pleated original toque hat
    s("path", {
      d: "M78 62 C64 56, 66 36, 84 36 C88 22, 132 22, 136 36 C154 36, 156 56, 142 62 Z",
      fill: "#FFFDF9",
      stroke: "#1C1613",
      "stroke-width": 4,
      "stroke-linejoin": "round",
    }, svg);
    s("rect", {
      x: 78, y: 58, width: 64, height: 14, rx: 5,
      fill: "#F2EBE1", stroke: "#1C1613", "stroke-width": 3.5,
    }, svg);
    s("line", { x1: 96, y1: 36, x2: 96, y2: 54, stroke: "#E6D9C7", "stroke-width": 3, "stroke-linecap": "round" }, svg);
    s("line", { x1: 110, y1: 32, x2: 110, y2: 54, stroke: "#E6D9C7", "stroke-width": 3, "stroke-linecap": "round" }, svg);
    s("line", { x1: 124, y1: 36, x2: 124, y2: 54, stroke: "#E6D9C7", "stroke-width": 3, "stroke-linecap": "round" }, svg);
    // Warm face
    s("circle", {
      cx: 110, cy: 90, r: 28,
      fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 3.5,
    }, svg);
    // Saffron ears
    s("circle", { cx: 81, cy: 90, r: 6, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 3 }, svg);
    s("circle", { cx: 139, cy: 90, r: 6, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 3 }, svg);
    // Friendly eyes
    s("circle", { cx: 100, cy: 86, r: 3.4, fill: "#1C1613" }, svg);
    s("circle", { cx: 120, cy: 86, r: 3.4, fill: "#1C1613" }, svg);
    // Subtle cheek warmth
    s("ellipse", { cx: 92, cy: 95, rx: 4.5, ry: 2.6, fill: "#F29C84", opacity: 0.6 }, svg);
    s("ellipse", { cx: 128, cy: 95, rx: 4.5, ry: 2.6, fill: "#F29C84", opacity: 0.6 }, svg);
    // Signature handlebar mustache & smile
    s("path", {
      d: "M110 96 C103 93, 95 96, 94 102 C100 102, 106 100, 110 99 C114 100, 120 102, 126 102 C125 96, 117 93, 110 96 Z",
      fill: "#1C1613",
    }, svg);
    s("path", {
      d: "M103 106 Q110 112 117 106",
      fill: "none", stroke: "#1C1613", "stroke-width": 2.8, "stroke-linecap": "round",
    }, svg);
    wrap.appendChild(svg);
    return wrap;
  }

  function createAvatar(size = 24) {
    return createHeadLogo(size, "chef-avatar");
  }

  /* Full Chef Genie character SVG with strictly nested writing-arm joints */
  function buildChefSvg() {
    const svg = s("svg", {
      class: "chef-svg",
      viewBox: "0 0 220 232",
      "aria-hidden": "true",
      focusable: "false",
    });

    // Ground shadow
    s("ellipse", { cx: 110, cy: 214, rx: 56, ry: 9, fill: "rgba(28,22,19,0.08)" }, svg);

    const bodyRoot = s("g", { class: "cg-joint cg-body-root", "style": "transform-origin:110px 210px" }, svg);

    // Legs / trousers
    s("rect", { x: 86, y: 188, width: 18, height: 24, rx: 7, fill: "#2B2420", stroke: "#1C1613", "stroke-width": 3 }, bodyRoot);
    s("rect", { x: 116, y: 188, width: 18, height: 24, rx: 7, fill: "#2B2420", stroke: "#1C1613", "stroke-width": 3 }, bodyRoot);

    // Torso (cream chef coat + saffron apron)
    const torso = s("g", { class: "cg-torso" }, bodyRoot);
    s("path", {
      d: "M76 126 Q110 114 144 126 L148 192 Q110 202 72 192 Z",
      fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 3.2, "stroke-linejoin": "round",
    }, torso);
    // Double-breasted buttons
    s("circle", { cx: 100, cy: 146, r: 2.5, fill: "#1C1613" }, torso);
    s("circle", { cx: 120, cy: 146, r: 2.5, fill: "#1C1613" }, torso);
    // Apron front
    s("path", {
      d: "M82 158 L138 158 L142 195 Q110 203 78 195 Z",
      fill: "#E6511E", stroke: "#1C1613", "stroke-width": 3, "stroke-linejoin": "round",
    }, torso);
    // Apron pocket & waist tie
    s("rect", { x: 96, y: 170, width: 28, height: 15, rx: 5, fill: "#C43F12", stroke: "#1C1613", "stroke-width": 2.2 }, torso);
    s("path", { d: "M76 158 Q110 164 144 158", fill: "none", stroke: "#1C1613", "stroke-width": 3.5, "stroke-linecap": "round" }, torso);
    // Warm saffron neckerchief
    s("path", {
      d: "M90 120 Q110 132 130 120 L118 138 L110 132 L102 138 Z",
      fill: "#D99216", stroke: "#1C1613", "stroke-width": 2.5, "stroke-linejoin": "round",
    }, torso);

    // ===== LEFT SERVING ARM (shoulder -> elbow with crisp outer outline matching right arm) =====
    const leftShoulder = s("g", { class: "cg-joint cg-left-shoulder" }, bodyRoot);
    s("line", { x1: 84, y1: 134, x2: 60, y2: 154, stroke: "#1C1613", "stroke-width": 19, "stroke-linecap": "round" }, leftShoulder);
    s("line", { x1: 84, y1: 134, x2: 60, y2: 154, stroke: "#FFFDF9", "stroke-width": 13.5, "stroke-linecap": "round" }, leftShoulder);
    const leftElbow = s("g", { class: "cg-joint cg-left-elbow" }, leftShoulder);
    s("line", { x1: 60, y1: 154, x2: 46, y2: 136, stroke: "#1C1613", "stroke-width": 17, "stroke-linecap": "round" }, leftElbow);
    s("line", { x1: 60, y1: 154, x2: 46, y2: 136, stroke: "#FFFDF9", "stroke-width": 11.5, "stroke-linecap": "round" }, leftElbow);
    s("circle", { cx: 48, cy: 138, r: 6.2, fill: "#E6511E", opacity: 0.9 }, leftElbow);
    s("circle", { cx: 44, cy: 134, r: 8.5, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 2.8 }, leftElbow);

    // Thumbs-up prop (left hand)
    const thumbProp = s("g", { class: "cg-prop cg-prop-thumb" }, leftElbow);
    s("rect", { x: 40, y: 118, width: 7, height: 14, rx: 3.5, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 2.4 }, thumbProp);
    s("circle", { cx: 28, cy: 112, r: 8, fill: "#1B6B45" }, thumbProp);
    s("path", { d: "M24 112 L27 115 L32 109", fill: "none", stroke: "#FFF", "stroke-width": 2.2, "stroke-linecap": "round", "stroke-linejoin": "round" }, thumbProp);

    // Menu booklet prop (checking)
    const menuProp = s("g", { class: "cg-prop cg-prop-menu" }, bodyRoot);
    s("rect", { x: 26, y: 126, width: 32, height: 38, rx: 4, fill: "#1B6B45", stroke: "#1C1613", "stroke-width": 2.6 }, menuProp);
    s("rect", { class: "cg-menu-page", x: 32, y: 130, width: 22, height: 30, rx: 2, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 1.6 }, menuProp);
    s("line", { x1: 36, y1: 139, x2: 50, y2: 139, stroke: "#6C5E54", "stroke-width": 2 }, menuProp);
    s("line", { x1: 36, y1: 146, x2: 48, y2: 146, stroke: "#6C5E54", "stroke-width": 2 }, menuProp);

    // Bill slip prop (reading_back / double_checking)
    const billProp = s("g", { class: "cg-prop cg-prop-bill" }, bodyRoot);
    s("rect", { x: 20, y: 108, width: 38, height: 48, rx: 4, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2.5 }, billProp);
    s("line", { x1: 27, y1: 120, x2: 50, y2: 120, stroke: "#E6511E", "stroke-width": 2.6, "stroke-linecap": "round" }, billProp);
    s("line", { x1: 27, y1: 130, x2: 48, y2: 130, stroke: "#6C5E54", "stroke-width": 2 }, billProp);
    s("line", { x1: 27, y1: 138, x2: 44, y2: 138, stroke: "#6C5E54", "stroke-width": 2 }, billProp);
    s("line", { x1: 27, y1: 146, x2: 51, y2: 146, stroke: "#1C1613", "stroke-width": 2.4 }, billProp);

    // Pan tossing prop (PREPARING)
    const panProp = s("g", { class: "cg-prop cg-prop-pan" }, bodyRoot);
    s("line", { x1: 60, y1: 152, x2: 36, y2: 144, stroke: "#1C1613", "stroke-width": 5, "stroke-linecap": "round" }, panProp);
    s("path", { d: "M10 140 L40 140 L36 150 L14 150 Z", fill: "#2B2420", stroke: "#1C1613", "stroke-width": 2.2 }, panProp);
    s("path", { class: "cg-steam", d: "M20 134 Q16 126 22 120", fill: "none", stroke: "#D99216", "stroke-width": 2.4, "stroke-linecap": "round" }, panProp);
    s("path", { class: "cg-steam", d: "M30 133 Q26 125 32 119", fill: "none", stroke: "#E6511E", "stroke-width": 2.2, "stroke-linecap": "round" }, panProp);

    // Covered cloche plate (DELIVERED)
    const clocheProp = s("g", { class: "cg-prop cg-prop-cloche" }, bodyRoot);
    s("rect", { x: 10, y: 148, width: 52, height: 6, rx: 3, fill: "#D99216", stroke: "#1C1613", "stroke-width": 2.2 }, clocheProp);
    s("path", { d: "M15 148 A21 20 0 0 1 57 148 Z", fill: "#F2EBE1", stroke: "#1C1613", "stroke-width": 2.4 }, clocheProp);
    s("circle", { cx: 36, cy: 124, r: 4, fill: "#D99216", stroke: "#1C1613", "stroke-width": 2 }, clocheProp);
    s("path", { class: "cg-steam", d: "M24 120 Q20 112 25 106", fill: "none", stroke: "#1B6B45", "stroke-width": 2.2, "stroke-linecap": "round" }, clocheProp);

    // ===== RIGHT WRITING ARM — STRICTLY NESTED JOINTS (shoulder -> elbow -> wrist -> pencil) =====
    const armShoulder = s("g", { id: "cg-arm-shoulder", class: "cg-joint cg-arm-shoulder" }, bodyRoot);
    // Upper arm sleeve (136,134 -> 160,154)
    s("line", { x1: 136, y1: 134, x2: 160, y2: 154, stroke: "#1C1613", "stroke-width": 19, "stroke-linecap": "round" }, armShoulder);
    s("line", { x1: 136, y1: 134, x2: 160, y2: 154, stroke: "#FFFDF9", "stroke-width": 13.5, "stroke-linecap": "round" }, armShoulder);

    const armElbow = s("g", { id: "cg-arm-elbow", class: "cg-joint cg-arm-elbow" }, armShoulder);
    // Forearm sleeve (160,154 -> 176,136)
    s("line", { x1: 160, y1: 154, x2: 176, y2: 136, stroke: "#1C1613", "stroke-width": 17, "stroke-linecap": "round" }, armElbow);
    s("line", { x1: 160, y1: 154, x2: 176, y2: 136, stroke: "#FFFDF9", "stroke-width": 11.5, "stroke-linecap": "round" }, armElbow);
    // Cuff trim
    s("circle", { cx: 174, cy: 138, r: 6.5, fill: "#E6511E", opacity: 0.9 }, armElbow);

    const armWrist = s("g", { id: "cg-arm-wrist", class: "cg-joint cg-arm-wrist" }, armElbow);
    // Pencil gripped in hand (nested inside wrist so it NEVER detaches)
    const pencil = s("g", { id: "cg-pencil", class: "cg-joint cg-pencil" }, armWrist);
    s("rect", {
      x: 178, y: 120, width: 7, height: 28, rx: 2,
      transform: "rotate(28 181 134)",
      fill: "#E6A227", stroke: "#1C1613", "stroke-width": 2.1,
    }, pencil);
    s("polygon", {
      points: "172,147 179,144 172,155",
      fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 1.8, "stroke-linejoin": "round",
    }, pencil);
    s("circle", { cx: 172, cy: 155, r: 1.5, fill: "#1C1613" }, pencil);
    // Hand palm gripping pencil
    s("circle", { cx: 178, cy: 134, r: 8.5, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 2.8 }, armWrist);

    // ===== HEAD & PLEATED HAT =====
    const head = s("g", { class: "cg-joint cg-head" }, bodyRoot);
    const hat = s("g", { class: "cg-joint cg-hat" }, head);
    s("path", {
      d: "M78 62 C64 56, 66 35, 84 35 C88 20, 132 20, 136 35 C154 35, 156 56, 142 62 Z",
      fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 3.4, "stroke-linejoin": "round",
    }, hat);
    s("rect", {
      x: 78, y: 57, width: 64, height: 13, rx: 5,
      fill: "#F2EBE1", stroke: "#1C1613", "stroke-width": 3,
    }, hat);
    s("line", { x1: 96, y1: 35, x2: 96, y2: 53, stroke: "#E6D9C7", "stroke-width": 2.6, "stroke-linecap": "round" }, hat);
    s("line", { x1: 110, y1: 31, x2: 110, y2: 53, stroke: "#E6D9C7", "stroke-width": 2.6, "stroke-linecap": "round" }, hat);
    s("line", { x1: 124, y1: 35, x2: 124, y2: 53, stroke: "#E6D9C7", "stroke-width": 2.6, "stroke-linecap": "round" }, hat);

    // Ears & face
    s("circle", { cx: 81, cy: 90, r: 6.5, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 2.8 }, head);
    s("circle", { cx: 139, cy: 90, r: 6.5, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 2.8 }, head);
    s("circle", { cx: 110, cy: 90, r: 28, fill: "#F1C7A8", stroke: "#1C1613", "stroke-width": 3.2 }, head);

    // Articulated eyebrows
    const brows = s("g", { class: "cg-joint cg-brows" }, head);
    s("path", { d: "M93 79 Q100 75 106 79", fill: "none", stroke: "#1C1613", "stroke-width": 2.8, "stroke-linecap": "round" }, brows);
    s("path", { d: "M114 79 Q120 75 127 79", fill: "none", stroke: "#1C1613", "stroke-width": 2.8, "stroke-linecap": "round" }, brows);

    // Eyes + eyelids
    s("circle", { cx: 100, cy: 87, r: 3.4, fill: "#1C1613" }, head);
    s("circle", { cx: 120, cy: 87, r: 3.4, fill: "#1C1613" }, head);
    const lids = s("g", { class: "cg-eyelids" }, head);
    s("rect", { x: 95, y: 83, width: 10, height: 8, rx: 4, fill: "#F1C7A8" }, lids);
    s("rect", { x: 115, y: 83, width: 10, height: 8, rx: 4, fill: "#F1C7A8" }, lids);

    // Cheeks + mustache
    s("ellipse", { cx: 91, cy: 96, rx: 4.5, ry: 2.5, fill: "#F29C84", opacity: 0.65 }, head);
    s("ellipse", { cx: 129, cy: 96, rx: 4.5, ry: 2.5, fill: "#F29C84", opacity: 0.65 }, head);
    s("path", {
      d: "M110 96 C103 93, 95 96, 94 102 C100 102, 106 100, 110 99 C114 100, 120 102, 126 102 C125 96, 117 93, 110 96 Z",
      fill: "#1C1613",
    }, head);

    // Mouth variants
    s("path", { class: "cg-mouth-smile", d: "M102 106 Q110 113 118 106", fill: "none", stroke: "#1C1613", "stroke-width": 2.6, "stroke-linecap": "round" }, head);
    s("ellipse", { class: "cg-mouth-talk", cx: 110, cy: 108, rx: 4.6, ry: 3.2, fill: "#C43F12", stroke: "#1C1613", "stroke-width": 2 }, head);
    s("line", { class: "cg-mouth-flat", x1: 103, y1: 107, x2: 117, y2: 107, stroke: "#1C1613", "stroke-width": 2.6, "stroke-linecap": "round" }, head);
    s("circle", { class: "cg-mouth-wow", cx: 110, cy: 108, r: 4, fill: "#1C1613" }, head);

    // ===== FLOATING STATE PROPS =====
    // Question badge (asking / error)
    const qProp = s("g", { class: "cg-prop cg-prop-question" }, svg);
    s("circle", { cx: 170, cy: 52, r: 14, fill: "#D99216", stroke: "#1C1613", "stroke-width": 2.4 }, qProp);
    const qTxt = s("text", { x: 170, y: 58, "text-anchor": "middle", "font-size": 18, "font-weight": 800, fill: "#FFFDF9" }, qProp);
    qTxt.textContent = "?";

    // Shield badge (declining)
    const shProp = s("g", { class: "cg-prop cg-prop-shield" }, svg);
    s("path", { d: "M172 44 L188 50 V62 C188 72 180 78 172 82 C164 78 156 72 156 62 V50 Z", fill: "#1B6B45", stroke: "#1C1613", "stroke-width": 2.4 }, shProp);
    s("line", { x1: 165, y1: 56, x2: 179, y2: 70, stroke: "#FFFDF9", "stroke-width": 2.8, "stroke-linecap": "round" }, shProp);
    s("line", { x1: 179, y1: 56, x2: 165, y2: 70, stroke: "#FFFDF9", "stroke-width": 2.8, "stroke-linecap": "round" }, shProp);

    // High-value alert badge (double_checking)
    const alProp = s("g", { class: "cg-prop cg-prop-alert" }, svg);
    s("rect", { x: 148, y: 26, width: 62, height: 22, rx: 11, fill: "#E6511E", stroke: "#1C1613", "stroke-width": 2.2 }, alProp);
    const alTxt = s("text", { x: 179, y: 41, "text-anchor": "middle", "font-size": 11, "font-weight": 800, fill: "#FFFDF9" }, alProp);
    alTxt.textContent = ">₹2,000";

    // Kitchen bell & torn ticket (sending)
    const bellProp = s("g", { class: "cg-prop cg-prop-bell" }, svg);
    s("path", { d: "M170 102 A14 14 0 0 1 198 102 Z", fill: "#D99216", stroke: "#1C1613", "stroke-width": 2.4 }, bellProp);
    s("rect", { x: 167, y: 102, width: 34, height: 5, rx: 2.5, fill: "#1C1613" }, bellProp);
    s("circle", { cx: 184, cy: 86, r: 3, fill: "#1C1613" }, bellProp);

    const ticketProp = s("g", { class: "cg-prop cg-prop-ticket" }, svg);
    s("rect", { x: 162, y: 50, width: 26, height: 32, rx: 3, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2.2 }, ticketProp);
    s("line", { x1: 167, y1: 60, x2: 183, y2: 60, stroke: "#E6511E", "stroke-width": 2.2 }, ticketProp);
    s("line", { x1: 167, y1: 68, x2: 180, y2: 68, stroke: "#6C5E54", "stroke-width": 2 }, ticketProp);

    // Crossed-out ticket (cancelled)
    const cancelProp = s("g", { class: "cg-prop cg-prop-cancel" }, svg);
    s("rect", { x: 158, y: 44, width: 32, height: 38, rx: 4, fill: "#FFFDF9", stroke: "#1C1613", "stroke-width": 2.2 }, cancelProp);
    s("line", { x1: 162, y1: 48, x2: 186, y2: 78, stroke: "#E6511E", "stroke-width": 3.5, "stroke-linecap": "round" }, cancelProp);
    s("line", { x1: 186, y1: 48, x2: 162, y2: 78, stroke: "#E6511E", "stroke-width": 3.5, "stroke-linecap": "round" }, cancelProp);

    // Mini delivery scooter (OUT_FOR_DELIVERY)
    const scProp = s("g", { class: "cg-prop cg-prop-scooter" }, svg);
    s("circle", { cx: 154, cy: 196, r: 6, fill: "#1C1613" }, scProp);
    s("circle", { cx: 178, cy: 196, r: 6, fill: "#1C1613" }, scProp);
    s("path", { d: "M150 192 L162 192 L168 180 L176 180 L180 192", fill: "none", stroke: "#E6511E", "stroke-width": 3.5, "stroke-linecap": "round", "stroke-linejoin": "round" }, scProp);
    s("rect", { x: 146, y: 178, width: 12, height: 10, rx: 2, fill: "#D99216", stroke: "#1C1613", "stroke-width": 1.8 }, scProp);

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
    /* ignore storage errors */
  }

  function ensureAudio() {
    if (!soundEnabled) return null;
    const Ctx = window.AudioContext || window.webkitAudioContext;
    if (!Ctx) return null;
    if (!audioCtx) audioCtx = new Ctx();
    if (audioCtx.state === "suspended") {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function unlockAudioOnce() {
    ensureAudio();
  }
  document.addEventListener("pointerdown", unlockAudioOnce, { once: true, passive: true });
  document.addEventListener("keydown", unlockAudioOnce, { once: true, passive: true });

  function playTone(ctx, freq, startOffset, duration, gainPeak, type = "sine", endFreq = null) {
    const now = ctx.currentTime + startOffset;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    if (endFreq !== null) {
      osc.frequency.exponentialRampToValueAtTime(Math.max(40, endFreq), now + duration);
    }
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
      // Crisp metallic service bell "ding!"
      playTone(ctx, 1567.98, 0, 0.65, 0.08, "sine");
      playTone(ctx, 3135.96, 0, 0.42, 0.035, "sine");
      playTone(ctx, 4280.0, 0, 0.25, 0.018, "triangle");
    } else if (kind === "wave") {
      playTone(ctx, 523.25, 0, 0.16, 0.065, "triangle");
      playTone(ctx, 659.25, 0.12, 0.22, 0.07, "triangle");
    } else if (kind === "boop") {
      playTone(ctx, 320, 0, 0.18, 0.085, "sine", 680);
    } else if (kind === "salute") {
      playTone(ctx, 880, 0, 0.07, 0.06, "triangle");
      playTone(ctx, 1174.66, 0.09, 0.11, 0.065, "triangle");
    }
  }

  const TOUCH_REACTIONS = [
    { name: "bell", sound: "bell", text: "Ding! At your service — craving something tasty?" },
    { name: "wave", sound: "wave", text: "Namaste! Tell me what's on your mind today." },
    { name: "boop", sound: "boop", text: "Ooh, careful — my toque is ticklish!" },
    { name: "salute", sound: "salute", text: "Pencil ready! Just name the dish." },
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
    figWrap.title = "Hover or tap Chef Genie!";
    const svg = buildChefSvg();
    figWrap.appendChild(svg);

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
        /* ignore storage errors */
      }
      soundBtn.classList.toggle("is-on", soundEnabled);
      soundBtn.textContent = soundEnabled ? "Sound: On" : "Sound: Off";
      soundBtn.setAttribute("aria-pressed", String(soundEnabled));
      if (soundEnabled) playChefSound("wave");
    });

    speechRow.appendChild(leftMeta);
    speechRow.appendChild(soundBtn);

    const statusText = h("div", "chef-status-text", DEFAULT_LINES.greeting);

    // Lined-paper HTML notepad beside his writing hand (cart-backed ONLY, textContent ONLY)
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
    const padTotalLabel = h("span", "", "Total");
    const padTotalVal = h("span", "", "₹0");
    padTotal.appendChild(padTotalLabel);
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

    // Smooth 1-second pose queue so fast back-to-back events remain readable.
    // Cart / notepad text ALWAYS updates immediately without waiting for the queue.
    const reducedMotion = () =>
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const minPoseMs = reducedMotion() ? 0 : (options.minPoseMs ?? 1000);
    let currentState = "greeting";
    let lastPoseAt = 0;
    let queue = [];
    let timer = null;
    let lastCartSnapshot = new Map();

    // Cosmetic hover & touch reactions (NEVER alter cart, notepad, or safety rules)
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
      const hint = ["idle", "greeting"].includes(currentState)
        ? "Ooh, need a dish idea? Tap me!"
        : null;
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

      const label =
        safeName === "tracking" && data.status
          ? String(data.status).replaceAll("_", " ")
          : STATE_LABELS[safeName] || safeName;
      statePill.textContent = label;
      statePill.classList.toggle(
        "is-safe",
        ["confirmed", "declining", "tracking"].includes(safeName)
      );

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

    /* Update the lined HTML notepad strictly from real cart payloads (NEVER model text) */
    function updateCart(cart, opts = {}) {
      clear(padList);
      const items = (cart && Array.isArray(cart.items)) ? cart.items : [];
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
        padList.appendChild(
          h("div", "chef-pad-empty", opts.emptyText || "Waiting for your first dish...")
        );
        padTotal.classList.add("hidden");
        lastCartSnapshot = new Map();
        return;
      }

      const nextSnap = new Map();
      // Detect removed dishes to show a brief strike-through line on correcting.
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
    mount: createController,
    createHeadLogo,
    createAvatar,
  };
})();
