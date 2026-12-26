"""Tests for Chef Genie UI invariants, /dev/chef prod gating, and SSE helper events."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.genie.agent import _cart_action_kind, _extract_dish_meta, _extract_error_code
from app.main import create_app

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = PROJECT_ROOT / "app" / "web"


def test_no_food_images_or_unsafe_dom_in_web_files() -> None:
    assert not (WEB_DIR / "assets").exists()
    for fname in (
        "index.html",
        "styles.css",
        "app.js",
        "chef.js",
        "chef.css",
        "voice.js",
        "group.html",
        "group.js",
        "dev_chef.html",
        "welcome.js",
        "welcome.css",
    ):
        text = (WEB_DIR / fname).read_text(encoding="utf-8")
        assert "/static/assets/" not in text, fname
        assert "DISH_ART" not in text, fname
        assert "pickDishArt" not in text, fname
        if fname.endswith((".js", ".html")):
            code_only = "\n".join(
                line for line in text.splitlines() if not line.strip().startswith(("*", "/*", "//"))
            )
            assert "innerHTML" not in code_only, fname
            assert "outerHTML" not in code_only, fname
            assert "document.write" not in code_only, fname


def test_chef_js_has_nested_joints_and_all_states() -> None:
    chef_js = (WEB_DIR / "chef.js").read_text(encoding="utf-8")
    for required in (
        "cg-arm-shoulder",
        "cg-arm-elbow",
        "cg-arm-wrist",
        "cg-pencil",
        "aria-live",
        "aria-hidden",
        "chef-notepad",
        "setState",
        "updateCart",
        "createHeadLogo",
        "createAvatar",
    ):
        assert required in chef_js, required
    for st in (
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
    ):
        assert f'"{st}"' in chef_js, st
    assert "detectTone" in chef_js
    app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")
    assert "mini-waiter" in app_js


def test_dev_chef_route_enabled_in_dev_and_disabled_in_prod() -> None:
    dev_app = create_app(settings=Settings(_env_file=None, app_env="development"))
    with TestClient(dev_app) as client:
        resp = client.get("/dev/chef")
        assert resp.status_code == 200
        assert "Chef Genie" in resp.text

    prod_app = create_app(settings=Settings(_env_file=None, app_env="production"))
    with TestClient(prod_app) as client:
        resp = client.get("/dev/chef")
        assert resp.status_code == 404


def test_agent_chef_event_helpers() -> None:
    assert _cart_action_kind("add_to_cart", {"dish_id": "D0001", "quantity": 1}) == "add"
    assert (
        _cart_action_kind("add_to_cart", {"dish_id": "D0001", "mode": "set", "quantity": 2})
        == "update"
    )
    assert (
        _cart_action_kind("add_to_cart", {"dish_id": "D0001", "mode": "set", "quantity": 0})
        == "remove"
    )
    assert (
        _cart_action_kind("add_to_cart", {"dish_id": "D0002", "replaces_dish_id": "D0001"})
        == "swap"
    )
    assert _extract_error_code({"message": "ALLERGEN_BLOCKED: contains peanut"}) == (
        "ALLERGEN_BLOCKED"
    )
    assert _extract_error_code({"code": "RESTAURANT_CLOSED"}) == "RESTAURANT_CLOSED"
    meta = _extract_dish_meta(
        "search_restaurants",
        {
            "restaurants": [
                {
                    "id": "R001",
                    "dishes": [
                        {
                            "dish_id": "D0001",
                            "name": "Dal Tadka",
                            "price": 180,
                            "veg_type": "veg",
                            "jain_friendly": True,
                            "spice_level": 2,
                            "allergens": ["dairy"],
                        }
                    ],
                }
            ]
        },
    )
    assert len(meta) == 1
    assert meta[0]["dish_id"] == "D0001"
    assert meta[0]["allergens"] == ["dairy"]
    assert meta[0]["jain_friendly"] is True


def test_voice_module_supports_en_in_hi_in_and_safe_fallback() -> None:
    voice_js = (WEB_DIR / "voice.js").read_text(encoding="utf-8")
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    for required in (
        "SpeechRecognition",
        "webkitSpeechRecognition",
        "speechSynthesis",
        "en-IN",
        "hi-IN",
        "cleanForSpeech",
    ):
        assert required in voice_js, required
    for elem_id in (
        "mic-btn",
        "voice-lang-btn",
        "voice-reply-btn",
        "voice-stop-btn",
        "voice-status",
    ):
        assert elem_id in index_html, elem_id
    assert "/static/voice.js" in index_html


def test_login_welcome_animation_invariants() -> None:
    welcome_js = (WEB_DIR / "welcome.js").read_text(encoding="utf-8")
    welcome_css = (WEB_DIR / "welcome.css").read_text(encoding="utf-8")
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    # All 7 requested multilingual greetings and exact closing quote.
    for greeting in (
        "Hello!",
        "Namaste!",
        "Kem Cho!",
        "Sat Sri Akal!",
        "Assalamualaikum!",
        "Vanakkam!",
        "Nomoshkar!",
    ):
        assert greeting in welcome_js, greeting
    assert "Welcome to solving problems, the mini way." in welcome_js
    assert "Twiggy + Genie" in welcome_js

    # Zero autoplay audio, safe DOM, skip/escape, reduced motion, once-per-login storage.
    for forbidden in ("new Audio", "AudioContext", "speechSynthesis"):
        assert forbidden not in welcome_js
    assert "sessionStorage" in welcome_js
    assert "Escape" in welcome_js
    assert "Skip" in welcome_js
    assert "prefers-reduced-motion" in welcome_js
    assert "prefers-reduced-motion" in welcome_css
    assert "wg-poof-ring" in welcome_css
    assert "wg-hat" in welcome_css
    assert "wg-snap-burst" in welcome_css

    # Wired into index.html and login/signup/guest/logout hooks in app.js.
    assert "welcome.css" in index_html
    assert "welcome.js" in index_html
    assert app_js.count("triggerLoginWelcome()") == 4  # 1 def + login + signup + guest
    assert "resetLoginWelcome()" in app_js
