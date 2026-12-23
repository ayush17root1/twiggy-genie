/* Twiggy + Genie Voice Ordering (Web Speech API, en-IN / hi-IN).
 * Speech-in feeds the exact same chat form — NEVER skips preview or "yes" confirmation.
 * Zero external APIs, zero libraries, zero innerHTML.
 */
(() => {
  "use strict";

  const TTS_KEY = "twiggy_voice_reply";
  const LANG_KEY = "twiggy_voice_lang";

  function cleanForSpeech(rawText) {
    return String(rawText || "")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/`D\d{4}`/g, "")
      .replace(/\bD\d{4}\b/g, "")
      .replace(/₹\s*(\d+)/g, "$1 rupees")
      .replace(/\bRs\.?\s*(\d+)/gi, "$1 rupees")
      .replace(/[*_~`#]/g, "")
      .replace(/\|/g, ", ")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 600);
  }

  function createVoiceController(opts = {}) {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition || null;
    const synth = window.speechSynthesis || null;

    let lang = "en-IN";
    let replyEnabled = false;
    try {
      const savedLang = window.localStorage.getItem(LANG_KEY);
      if (savedLang === "hi-IN" || savedLang === "en-IN") lang = savedLang;
      const savedTts = window.localStorage.getItem(TTS_KEY);
      if (savedTts === "on") replyEnabled = true;
    } catch (_e) {
      /* ignore storage errors */
    }

    let recognition = null;
    let listening = false;
    let speaking = false;

    const onInterim = typeof opts.onInterim === "function" ? opts.onInterim : () => {};
    const onFinal = typeof opts.onFinal === "function" ? opts.onFinal : () => {};
    const onStateChange = typeof opts.onStateChange === "function" ? opts.onStateChange : () => {};

    function emitState(extra = {}) {
      onStateChange({
        listening,
        speaking,
        lang,
        replyEnabled,
        sttSupported: Boolean(SpeechRec),
        ttsSupported: Boolean(synth),
        ...extra,
      });
    }

    function stopSpeaking() {
      if (synth) {
        try {
          synth.cancel();
        } catch (_e) {
          /* ignore */
        }
      }
      speaking = false;
      emitState();
    }

    function pickVoice(targetLang) {
      if (!synth || typeof synth.getVoices !== "function") return null;
      const voices = synth.getVoices() || [];
      if (!voices.length) return null;
      return (
        voices.find((v) => v.lang && v.lang.toLowerCase() === targetLang.toLowerCase()) ||
        voices.find((v) => v.lang && v.lang.toLowerCase().startsWith(targetLang.slice(0, 2).toLowerCase())) ||
        voices[0]
      );
    }

    function speak(text, force = false) {
      if (!synth || (!replyEnabled && !force)) return false;
      const spoken = cleanForSpeech(text);
      if (!spoken) return false;
      stopSpeaking();
      const utter = new SpeechSynthesisUtterance(spoken);
      utter.lang = lang;
      utter.rate = 1.02;
      const voice = pickVoice(lang);
      if (voice) utter.voice = voice;
      utter.onstart = () => {
        speaking = true;
        emitState();
      };
      utter.onend = () => {
        speaking = false;
        emitState();
      };
      utter.onerror = () => {
        speaking = false;
        emitState();
      };
      try {
        synth.speak(utter);
        return true;
      } catch (_e) {
        speaking = false;
        emitState({ error: "Voice reply could not start." });
        return false;
      }
    }

    function stopListening() {
      if (recognition && listening) {
        try {
          recognition.stop();
        } catch (_e) {
          /* ignore */
        }
      }
      listening = false;
      emitState();
    }

    function startListening() {
      if (!SpeechRec) {
        emitState({ error: "Voice input isn't supported in this browser — please type below." });
        return false;
      }
      stopSpeaking();
      if (listening) {
        stopListening();
        return false;
      }
      recognition = new SpeechRec();
      recognition.lang = lang;
      recognition.continuous = false;
      recognition.interimResults = true;
      recognition.maxAlternatives = 1;

      let finalTranscript = "";
      recognition.onstart = () => {
        listening = true;
        emitState({ error: null });
      };
      recognition.onresult = (event) => {
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const piece = event.results[i][0] ? event.results[i][0].transcript : "";
          if (event.results[i].isFinal) {
            finalTranscript += piece;
          } else {
            interim += piece;
          }
        }
        onInterim((finalTranscript + interim).trim());
      };
      recognition.onerror = (event) => {
        listening = false;
        const msg =
          event.error === "not-allowed"
            ? "Microphone permission denied. Allow mic access or type below."
            : event.error === "no-speech"
            ? "Didn't catch that — tap the mic to try again."
            : `Voice input error (${event.error}). You can type below.`;
        emitState({ error: msg });
      };
      recognition.onend = () => {
        listening = false;
        const clean = finalTranscript.trim();
        emitState();
        if (clean) onFinal(clean);
      };
      try {
        recognition.start();
        return true;
      } catch (_e) {
        listening = false;
        emitState({ error: "Could not start microphone — try again or type below." });
        return false;
      }
    }

    function toggleLang() {
      lang = lang === "en-IN" ? "hi-IN" : "en-IN";
      try {
        window.localStorage.setItem(LANG_KEY, lang);
      } catch (_e) {
        /* ignore */
      }
      emitState();
      return lang;
    }

    function toggleReply() {
      replyEnabled = !replyEnabled;
      try {
        window.localStorage.setItem(TTS_KEY, replyEnabled ? "on" : "off");
      } catch (_e) {
        /* ignore */
      }
      if (!replyEnabled) stopSpeaking();
      emitState();
      return replyEnabled;
    }

    return {
      startListening,
      stopListening,
      toggleListening: () => (listening ? stopListening() : startListening()),
      speak,
      stopSpeaking,
      toggleLang,
      toggleReply,
      getState: () => ({
        listening,
        speaking,
        lang,
        replyEnabled,
        sttSupported: Boolean(SpeechRec),
        ttsSupported: Boolean(synth),
      }),
    };
  }

  window.TwiggyVoice = {
    create: createVoiceController,
    cleanForSpeech,
  };
})();
