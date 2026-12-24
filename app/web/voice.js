/* Twiggy + Genie Voice Ordering (Web Speech API en-IN / hi-IN + MediaRecorder server fallback).
 * Speech-in feeds the exact same chat form — NEVER skips preview or "yes" confirmation.
 * Zero external libraries, zero innerHTML.
 */
(() => {
  "use strict";

  const TTS_KEY = "twiggy_voice_reply";
  const LANG_KEY = "twiggy_voice_lang";
  const MAX_RECORD_MS = 20000;
  const RECORDER_MIME_CANDIDATES = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
    "audio/ogg;codecs=opus",
    "audio/ogg",
  ];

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

  function pickRecorderMimeType() {
    if (typeof window.MediaRecorder === "undefined") return "";
    if (typeof window.MediaRecorder.isTypeSupported !== "function") return "";
    return RECORDER_MIME_CANDIDATES.find((t) => window.MediaRecorder.isTypeSupported(t)) || "";
  }

  function blobToBase64(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onloadend = () => {
        const result = String(reader.result || "");
        const comma = result.indexOf(",");
        resolve(comma >= 0 ? result.slice(comma + 1) : result);
      };
      reader.onerror = () => reject(new Error("Could not read recorded audio."));
      reader.readAsDataURL(blob);
    });
  }

  function createVoiceController(opts = {}) {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition || null;
    const synth = window.speechSynthesis || null;
    const fallbackTranscribe =
      typeof opts.fallbackTranscribe === "function" ? opts.fallbackTranscribe : null;
    const canUseRecorder = Boolean(
      typeof window.MediaRecorder !== "undefined" &&
        window.navigator &&
        window.navigator.mediaDevices &&
        typeof window.navigator.mediaDevices.getUserMedia === "function" &&
        fallbackTranscribe
    );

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
    let transcribing = false;
    let stoppedByUser = false;
    let preferFallback = false;
    let mode = SpeechRec ? "browser" : canUseRecorder ? "server" : "none";

    let activeRecorder = null;
    let activeStream = null;
    let recordTimer = null;
    let recorderCancelled = false;
    let recorderStarting = false;

    const onInterim = typeof opts.onInterim === "function" ? opts.onInterim : () => {};
    const onFinal = typeof opts.onFinal === "function" ? opts.onFinal : () => {};
    const onStateChange = typeof opts.onStateChange === "function" ? opts.onStateChange : () => {};

    function detachRecognition(rec) {
      if (!rec) return;
      rec.onstart = null;
      rec.onresult = null;
      rec.onerror = null;
      rec.onend = null;
      if (recognition === rec) recognition = null;
    }

    function clearRecordTimer() {
      if (recordTimer !== null) {
        window.clearTimeout(recordTimer);
        recordTimer = null;
      }
    }

    function stopStream(stream) {
      if (!stream || typeof stream.getTracks !== "function") return;
      try {
        stream.getTracks().forEach((track) => track.stop());
      } catch (_e) {
        /* ignore */
      }
    }

    function friendlyErrorMessage(errorCode, activeLang) {
      const otherLang = activeLang === "hi-IN" ? "en-IN" : "hi-IN";
      switch (errorCode) {
        case "not-allowed":
          return "Microphone permission denied. Allow mic access in your browser address bar, or type below.";
        case "service-not-allowed":
          return "Speech recognition is blocked by this browser or device settings. Try Chrome/Edge, or type below.";
        case "no-speech":
          return "Didn't catch any speech — tap Mic and try again.";
        case "audio-capture":
          return "No microphone found or it's in use by another app. Check your mic or type below.";
        case "network":
          return "Browser speech service unreachable (common in Brave, embedded previews, offline, or restricted networks). Try Chrome/Edge over HTTPS, or type below.";
        case "language-not-supported":
          return `Voice language ${activeLang} isn't supported here — tap ${otherLang} or type below.`;
        case "aborted":
          return "Voice input stopped — tap Mic to try again.";
        default:
          return "Voice input didn't work just now — try again or type below.";
      }
    }

    function emitState(extra = {}) {
      onStateChange({
        listening,
        speaking,
        transcribing,
        mode,
        lang,
        replyEnabled,
        sttSupported: Boolean(SpeechRec || canUseRecorder),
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
        voices.find(
          (v) => v.lang && v.lang.toLowerCase().startsWith(targetLang.slice(0, 2).toLowerCase())
        ) ||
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

    function stopListening(cancelOnly = false) {
      if (recorderStarting) {
        recorderCancelled = true;
        listening = false;
        emitState({ error: null });
        return;
      }
      if (activeRecorder) {
        const rec = activeRecorder;
        recorderCancelled = Boolean(cancelOnly);
        clearRecordTimer();
        listening = false;
        try {
          if (rec.state !== "inactive") {
            rec.stop();
          } else {
            stopStream(activeStream);
            activeStream = null;
            activeRecorder = null;
          }
        } catch (_e) {
          stopStream(activeStream);
          activeStream = null;
          activeRecorder = null;
        }
        emitState({ error: null });
        return;
      }

      const rec = recognition;
      stoppedByUser = true;
      listening = false;
      if (rec) {
        try {
          if (cancelOnly && typeof rec.abort === "function") rec.abort();
          else rec.stop();
        } catch (_e) {
          detachRecognition(rec);
        }
      }
      emitState({ error: null });
    }

    function cancelListening() {
      stopListening(true);
    }

    async function startServerRecorder(switchedNotice) {
      if (!canUseRecorder) {
        emitState({ error: friendlyErrorMessage("network", lang) });
        return false;
      }
      if (window.isSecureContext === false) {
        emitState({ error: "Microphone requires HTTPS or localhost — please type below." });
        return false;
      }
      if (transcribing || recorderStarting || activeRecorder) return false;

      const activeLang = lang;
      mode = "server";
      recorderCancelled = false;
      recorderStarting = true;
      emitState({ error: null, notice: "Opening microphone…" });

      let stream = null;
      try {
        stream = await window.navigator.mediaDevices.getUserMedia({ audio: true });
      } catch (err) {
        recorderStarting = false;
        const name = err && err.name ? String(err.name) : "";
        if (name === "NotAllowedError" || name === "PermissionDeniedError") {
          emitState({ error: friendlyErrorMessage("not-allowed", activeLang) });
        } else if (name === "NotFoundError" || name === "DevicesNotFoundError") {
          emitState({ error: friendlyErrorMessage("audio-capture", activeLang) });
        } else {
          emitState({ error: "Could not access microphone — allow mic permission or type below." });
        }
        return false;
      }

      recorderStarting = false;
      if (recorderCancelled) {
        stopStream(stream);
        emitState({ error: null });
        return false;
      }

      const preferredMime = pickRecorderMimeType();
      let rec = null;
      try {
        rec = preferredMime
          ? new window.MediaRecorder(stream, { mimeType: preferredMime })
          : new window.MediaRecorder(stream);
      } catch (_e) {
        stopStream(stream);
        emitState({ error: "Could not start audio recorder in this browser — type below." });
        return false;
      }

      const chunks = [];
      activeStream = stream;
      activeRecorder = rec;
      listening = true;

      rec.ondataavailable = (ev) => {
        if (ev && ev.data && ev.data.size > 0) chunks.push(ev.data);
      };

      rec.onerror = () => {
        clearRecordTimer();
        listening = false;
        stopStream(stream);
        if (activeStream === stream) activeStream = null;
        if (activeRecorder === rec) activeRecorder = null;
        emitState({ error: "Recording failed — tap Mic to try again or type below." });
      };

      rec.onstop = async () => {
        clearRecordTimer();
        listening = false;
        const cancelled = recorderCancelled;
        recorderCancelled = false;
        stopStream(stream);
        if (activeStream === stream) activeStream = null;
        if (activeRecorder === rec) activeRecorder = null;

        if (cancelled) {
          emitState({ error: null });
          return;
        }

        const actualMime = (rec.mimeType || preferredMime || "audio/webm").split(";", 1)[0].trim();
        const blob = new Blob(chunks, { type: actualMime || "audio/webm" });
        if (!blob.size) {
          emitState({ error: "Didn't catch any speech — tap Mic and try again." });
          return;
        }

        transcribing = true;
        emitState({ error: null, notice: "Transcribing your order…" });
        try {
          const audioBase64 = await blobToBase64(blob);
          const result = await fallbackTranscribe({
            audioBase64,
            mimeType: actualMime || "audio/webm",
            lang: activeLang,
          });
          transcribing = false;
          const text = result && typeof result.text === "string" ? result.text.trim() : "";
          if (!text) {
            emitState({ error: "Didn't catch any speech — tap Mic and try again." });
            return;
          }
          emitState({ error: null });
          onFinal(text);
        } catch (err) {
          transcribing = false;
          const msg =
            err && err.message
              ? String(err.message)
              : "Could not transcribe voice just now — try again or type below.";
          emitState({ error: msg });
        }
      };

      try {
        rec.start();
        recordTimer = window.setTimeout(() => {
          if (activeRecorder === rec && rec.state !== "inactive") {
            try {
              rec.stop();
            } catch (_e) {
              /* ignore */
            }
          }
        }, MAX_RECORD_MS);
        emitState({
          error: null,
          notice:
            switchedNotice || `Recording (${activeLang})… speak your order, then tap Stop.`,
        });
        return true;
      } catch (_e) {
        clearRecordTimer();
        listening = false;
        stopStream(stream);
        activeStream = null;
        activeRecorder = null;
        emitState({ error: "Could not start microphone — try again or type below." });
        return false;
      }
    }

    function startListening() {
      if (transcribing) return false;
      if (!SpeechRec && !canUseRecorder) {
        emitState({ error: "Voice input isn't supported in this browser — please type below." });
        return false;
      }
      if (window.isSecureContext === false) {
        emitState({ error: "Microphone requires HTTPS or localhost — please type below." });
        return false;
      }
      stopSpeaking();
      if (listening || recorderStarting) {
        stopListening(false);
        return false;
      }
      if (preferFallback || !SpeechRec) {
        startServerRecorder();
        return true;
      }
      if (recognition) {
        const prev = recognition;
        detachRecognition(prev);
        try {
          prev.abort();
        } catch (_e) {
          /* ignore */
        }
      }

      const rec = new SpeechRec();
      const activeLang = lang;
      mode = "browser";
      recognition = rec;
      stoppedByUser = false;
      rec.lang = activeLang;
      rec.continuous = false;
      rec.interimResults = true;
      rec.maxAlternatives = 1;

      let finalTranscript = "";
      let lastInterim = "";
      let hadError = false;
      let submitted = false;

      emitState({ error: null });

      rec.onstart = () => {
        if (recognition !== rec) return;
        listening = true;
        emitState({ error: null });
      };
      rec.onresult = (event) => {
        if (recognition !== rec) return;
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const piece = event.results[i][0] ? event.results[i][0].transcript : "";
          if (event.results[i].isFinal) {
            finalTranscript += piece;
          } else {
            interim += piece;
          }
        }
        lastInterim = interim.trim();
        const combined = (finalTranscript + interim).trim();
        if (combined) onInterim(combined);
      };
      rec.onerror = (event) => {
        if (recognition !== rec) return;
        listening = false;
        const code = event && event.error ? String(event.error) : "unknown";
        if (code === "aborted" && stoppedByUser) {
          emitState({ error: null });
          return;
        }
        if ((code === "network" || code === "service-not-allowed") && canUseRecorder) {
          preferFallback = true;
          detachRecognition(rec);
          startServerRecorder(
            "Using server voice (browser speech blocked) — speak, then tap Stop."
          );
          return;
        }
        hadError = true;
        emitState({ error: friendlyErrorMessage(code, activeLang) });
      };
      rec.onend = () => {
        if (recognition !== rec) return;
        listening = false;
        const userStopped = stoppedByUser;
        stoppedByUser = false;
        detachRecognition(rec);
        const clean = finalTranscript.trim();
        if (hadError) {
          emitState();
          return;
        }
        if (clean && !submitted) {
          submitted = true;
          emitState({ error: null });
          onFinal(clean);
          return;
        }
        if (userStopped && lastInterim) {
          emitState({ error: null, notice: "Stopped — check the text and press Send." });
          return;
        }
        emitState({ error: null });
      };
      try {
        rec.start();
        return true;
      } catch (_e) {
        listening = false;
        stoppedByUser = false;
        detachRecognition(rec);
        if (canUseRecorder) {
          preferFallback = true;
          startServerRecorder(
            "Using server voice (browser speech unavailable) — speak, then tap Stop."
          );
          return true;
        }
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
      cancelListening,
      toggleListening: () => (listening || recorderStarting ? stopListening(false) : startListening()),
      speak,
      stopSpeaking,
      toggleLang,
      toggleReply,
      getState: () => ({
        listening,
        speaking,
        transcribing,
        mode,
        lang,
        replyEnabled,
        sttSupported: Boolean(SpeechRec || canUseRecorder),
        ttsSupported: Boolean(synth),
      }),
    };
  }

  window.TwiggyVoice = {
    create: createVoiceController,
    cleanForSpeech,
  };
})();
