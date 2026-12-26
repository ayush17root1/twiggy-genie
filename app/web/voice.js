/* Twiggy + Genie Full-Duplex Voice Controller.
 * - STT: Browser SpeechRecognition (en-IN / hi-IN) / MediaRecorder -> /api/voice/transcribe (gemini-3.5-flash-lite).
 * - TTS: Streaming PCM via /api/voice/speak (gemini-3.8-flash-tts) with browser speechSynthesis last-resort fallback.
 * - Barge-in: Continuous Web Audio VAD with echoCancellation + noiseSuppression stops playback IMMEDIATELY
 *   on speech onset (~300 ms), clears queued audio, aborts in-flight SSE, ignores coughs/fillers, and
 *   flags interrupted utterances so they can NEVER confirm an order.
 * - Zero external libraries, zero innerHTML.
 */
(() => {
  "use strict";

  const TTS_KEY = "twiggy_voice_reply_v2";
  const LANG_KEY = "twiggy_voice_lang";
  const VALID_LANGS = ["hinglish", "hi-IN", "en-IN"];
  const MAX_RECORD_MS = 16000;
  const BARGE_IN_HOLD_MS = 320;
  const LISTEN_ONSET_MS = 220;
  const MIN_SPEECH_DURATION_MS = 280;
  const MIN_PEAK_RMS = 0.028;
  const END_SILENCE_MS = 650;
  const IDLE_REARM_MS = 10000;
  const STT_TIMEOUT_MS = 12000;
  const VAD_INTERVAL_MS = 30;
  const DEFAULT_SAMPLE_RATE = 24000;

  const RECORDER_MIME_CANDIDATES = [
    "audio/webm;codecs=opus",
    "audio/webm",
    "audio/mp4",
    "audio/ogg;codecs=opus",
    "audio/ogg",
  ];

  // Pure non-semantic fillers, cough markers, or STT silence tokens ignored completely.
  const FILLER_RE =
    /^(?:h+m+|m+m+|u+h+|u+m+|e+r+|a+h+|e+h+|o+h+|ahem|cough|hum+|hmm+|हम्म+|हं+|उम्म+|अं+|\[?silence\]?|no\s+speech|inaudible|background\s+noise|blank\s+audio|music|noise|none)$/i;

  function cleanForSpeech(rawText) {
    return String(rawText || "")
      .replace(/\[\[SPEECH\]\]([\s\S]*?)\[\[\/SPEECH\]\]/gi, "$1")
      .replace(/```[\s\S]*?```/g, " ")
      .replace(/`?D\d{4}`?/g, "")
      .replace(/₹\s*(\d+)/g, "$1 rupees")
      .replace(/\bRs\.?\s*(\d+)/gi, "$1 rupees")
      .replace(/[*_~`#|]/g, " ")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 900);
  }

  function isFillerOrNoise(text) {
    const cleaned = String(text || "")
      .replace(/[.,!?;:'"()[\]{}\-।…]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
    if (!cleaned) return true;
    return FILLER_RE.test(cleaned);
  }

  function normalizeLang(raw) {
    if (VALID_LANGS.includes(raw)) return raw;
    const low = String(raw || "").toLowerCase();
    if (low.startsWith("hi")) return "hi-IN";
    if (low.startsWith("en")) return "en-IN";
    return "hinglish";
  }

  function langLabel(lang) {
    if (lang === "hi-IN") return "हिन्दी";
    if (lang === "en-IN") return "English";
    return "Hinglish";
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

  function computeMicRms(analyser, timeBuf) {
    if (typeof analyser.getFloatTimeDomainData === "function") {
      analyser.getFloatTimeDomainData(timeBuf);
      let sumSq = 0;
      for (let i = 0; i < timeBuf.length; i += 1) {
        const s = timeBuf[i];
        sumSq += s * s;
      }
      return timeBuf.length > 0 ? Math.sqrt(sumSq / timeBuf.length) : 0;
    }
    return 0;
  }

  function createVoiceController(opts = {}) {
    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition || null;
    const synth = window.speechSynthesis || null;
    const AudioCtx = window.AudioContext || window.webkitAudioContext || null;

    const fallbackTranscribe =
      typeof opts.fallbackTranscribe === "function" ? opts.fallbackTranscribe : null;
    const serverSpeak = typeof opts.serverSpeak === "function" ? opts.serverSpeak : null;
    const onFinal = typeof opts.onFinal === "function" ? opts.onFinal : () => {};
    const onInterrupt = typeof opts.onInterrupt === "function" ? opts.onInterrupt : () => {};
    const onStateChange = typeof opts.onStateChange === "function" ? opts.onStateChange : () => {};

    const canUseRecorder = Boolean(
      typeof window.MediaRecorder !== "undefined" &&
        window.navigator &&
        window.navigator.mediaDevices &&
        typeof window.navigator.mediaDevices.getUserMedia === "function" &&
        fallbackTranscribe
    );
    const sttSupported = Boolean(canUseRecorder || SpeechRec);
    const ttsSupported = Boolean(serverSpeak || synth);

    let lang = "hinglish";
    let replyEnabled = true;
    try {
      const savedLang = window.localStorage.getItem(LANG_KEY);
      if (savedLang) lang = normalizeLang(savedLang);
      const savedTts = window.localStorage.getItem(TTS_KEY);
      if (savedTts === "off") replyEnabled = false;
      else if (savedTts === "on") replyEnabled = true;
    } catch (_e) {
      /* ignore storage errors */
    }

    // Core voice-call state
    let callActive = false;
    let callState = "idle"; // "idle" | "listening" | "thinking" | "speaking"
    let listening = false;
    let speaking = false;
    let transcribing = false;
    let mode = canUseRecorder ? "duplex" : SpeechRec ? "browser" : "none";

    // Playback state (Web Audio PCM queue + abortable fetch + fallback synth)
    let audioCtx = null;
    let activeSources = [];
    let nextPlayTime = 0;
    let speakGen = 0;
    let ttsAbortCtrl = null;
    let sttAbortCtrl = null;
    let activeTurnGen = 0;

    // Continuous mic + VAD state
    let micStream = null;
    let micSource = null;
    let analyser = null;
    let timeBuf = null;
    let vadTimer = null;
    let noiseFloor = 0.006;
    let voiceAboveSince = 0;
    let silenceSince = 0;
    let speechDetected = false;
    let speechStartedAt = 0;
    let speechPeakRms = 0;
    let utteranceFromInterrupt = false;
    let captureStartTime = 0;
    let activeRecorder = null;
    let activeSpeechRec = null;
    let preferServerStt = false;
    let recorderCancelled = false;
    let recorderStarting = false;
    let lastNotice = null;
    let lastError = null;

    function ensureAudioContext() {
      if (!AudioCtx) return null;
      if (!audioCtx) {
        try {
          audioCtx = new AudioCtx();
        } catch (_e) {
          audioCtx = null;
        }
      }
      if (audioCtx && audioCtx.state === "suspended" && typeof audioCtx.resume === "function") {
        audioCtx.resume().catch(() => {});
      }
      return audioCtx;
    }

    function emitState(extra = {}) {
      if ("error" in extra) lastError = extra.error;
      if ("notice" in extra) lastNotice = extra.notice;
      const derivedState = callActive
        ? speaking
          ? "speaking"
          : transcribing
          ? "thinking"
          : listening
          ? "listening"
          : callState === "thinking"
          ? "thinking"
          : "listening"
        : speaking
        ? "speaking"
        : transcribing
        ? "thinking"
        : "idle";
      callState = derivedState;
      onStateChange({
        callActive,
        callState,
        listening,
        speaking,
        transcribing,
        mode,
        lang,
        langLabel: langLabel(lang),
        replyEnabled,
        sttSupported,
        ttsSupported,
        ...extra,
      });
    }

    function stopAllAudioNodes() {
      const nodes = activeSources;
      activeSources = [];
      for (const node of nodes) {
        try {
          node.onended = null;
          node.stop(0);
          node.disconnect();
        } catch (_e) {
          /* already stopped */
        }
      }
      nextPlayTime = 0;
    }

    function stopSpeaking(optsInner = {}) {
      speakGen += 1;
      if (ttsAbortCtrl) {
        try {
          ttsAbortCtrl.abort();
        } catch (_e) {
          /* ignore */
        }
        ttsAbortCtrl = null;
      }
      stopAllAudioNodes();
      if (synth) {
        try {
          synth.cancel();
        } catch (_e) {
          /* ignore */
        }
      }
      speaking = false;
      if (!optsInner.silent) emitState();
    }

    function finishSpeakingIfDone(gen) {
      if (gen !== speakGen) return;
      if (activeSources.length > 0) return;
      speaking = false;
      if (callActive && !transcribing && !activeRecorder) {
        startCaptureLoop({ fromInterrupt: false });
      }
      emitState({ error: null });
    }

    function schedulePcm16Chunk(pcmBytes, sampleRate, gen) {
      if (gen !== speakGen || !pcmBytes || pcmBytes.byteLength < 2) return;
      const ctx = ensureAudioContext();
      if (!ctx) return;

      const sampleCount = Math.floor(pcmBytes.byteLength / 2);
      const floatData = new Float32Array(sampleCount);
      const view = new DataView(pcmBytes.buffer, pcmBytes.byteOffset, sampleCount * 2);
      for (let i = 0; i < sampleCount; i += 1) {
        floatData[i] = view.getInt16(i * 2, true) / 32768;
      }

      const buffer = ctx.createBuffer(1, sampleCount, sampleRate || DEFAULT_SAMPLE_RATE);
      buffer.getChannelData(0).set(floatData);

      const src = ctx.createBufferSource();
      src.buffer = buffer;
      src.connect(ctx.destination);

      const now = ctx.currentTime;
      if (nextPlayTime < now + 0.02) nextPlayTime = now + 0.02;
      const startAt = nextPlayTime;
      nextPlayTime = startAt + buffer.duration;

      activeSources.push(src);
      src.onended = () => {
        activeSources = activeSources.filter((n) => n !== src);
        try {
          src.disconnect();
        } catch (_e) {
          /* ignore */
        }
        finishSpeakingIfDone(gen);
      };
      src.start(startAt);
    }

    function speakWithBrowserFallback(spoken, gen, reason) {
      if (!synth || gen !== speakGen) {
        finishSpeakingIfDone(gen);
        return false;
      }
      if (reason && typeof console !== "undefined" && console.warn) {
        console.warn("TwiggyVoice: falling back to browser TTS:", reason);
      }
      const targetLang = lang === "en-IN" ? "en-IN" : "hi-IN";
      const utter = new SpeechSynthesisUtterance(spoken);
      utter.lang = targetLang;
      utter.rate = 0.94;
      const voices = typeof synth.getVoices === "function" ? synth.getVoices() || [] : [];
      const match =
        voices.find((v) => v.lang && v.lang.toLowerCase() === targetLang.toLowerCase()) ||
        voices.find(
          (v) => v.lang && v.lang.toLowerCase().startsWith(targetLang.slice(0, 2).toLowerCase())
        ) ||
        voices[0];
      if (match) utter.voice = match;
      utter.onstart = () => {
        if (gen !== speakGen) return;
        speaking = true;
        emitState({
          error: null,
          ttsEngine: "browser",
          notice: reason
            ? `Speaking (browser voice — ${reason})`
            : "Speaking (browser voice)…",
        });
      };
      utter.onend = () => {
        if (gen !== speakGen) return;
        speaking = false;
        if (callActive && !transcribing && !activeRecorder) {
          startCaptureLoop({ fromInterrupt: false });
        }
        emitState({ error: null });
      };
      utter.onerror = () => {
        if (gen !== speakGen) return;
        speaking = false;
        if (callActive && !transcribing && !activeRecorder) {
          startCaptureLoop({ fromInterrupt: false });
        }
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

    async function speak(text, forceOrOpts = false) {
      const optsObj = typeof forceOrOpts === "object" && forceOrOpts ? forceOrOpts : {};
      const force = typeof forceOrOpts === "boolean" ? forceOrOpts : Boolean(optsObj.force);
      const expectedGen = typeof optsObj.turnGen === "number" ? optsObj.turnGen : null;

      if (expectedGen !== null && expectedGen !== activeTurnGen) return false;
      if (!ttsSupported || (!replyEnabled && !force)) {
        if (callActive && !transcribing && !activeRecorder) {
          startCaptureLoop({ fromInterrupt: false });
        }
        return false;
      }

      const spoken = cleanForSpeech(text);
      if (!spoken) {
        if (callActive && !transcribing && !activeRecorder) {
          startCaptureLoop({ fromInterrupt: false });
        }
        return false;
      }

      stopSpeaking({ silent: true });
      const gen = speakGen;
      speaking = true;
      emitState({ error: null, ttsEngine: "gemini", notice: "Speaking (Gemini)…" });

      if (!serverSpeak) {
        return speakWithBrowserFallback(spoken, gen, "no server TTS");
      }

      const ctrl = new AbortController();
      ttsAbortCtrl = ctrl;
      try {
        const resp = await serverSpeak({
          text: spoken,
          lang,
          signal: ctrl.signal,
        });
        if (gen !== speakGen) return false;
        if (!resp || !resp.ok || !resp.body) {
          if (ttsAbortCtrl === ctrl) ttsAbortCtrl = null;
          const statusMsg = resp ? `HTTP ${resp.status}` : "no response";
          return speakWithBrowserFallback(spoken, gen, statusMsg);
        }

        const sampleRateHeader = Number(resp.headers.get("X-Audio-Sample-Rate") || DEFAULT_SAMPLE_RATE);
        const sampleRate =
          Number.isFinite(sampleRateHeader) && sampleRateHeader >= 8000 && sampleRateHeader <= 48000
            ? sampleRateHeader
            : DEFAULT_SAMPLE_RATE;

        const reader = resp.body.getReader();
        let leftover = new Uint8Array(0);
        let receivedAny = false;
        for (;;) {
          const { done, value } = await reader.read();
          if (gen !== speakGen) {
            try {
              reader.cancel();
            } catch (_e) {
              /* ignore */
            }
            return false;
          }
          if (done) break;
          if (!value || !value.byteLength) continue;
          receivedAny = true;

          let combined;
          if (leftover.byteLength) {
            combined = new Uint8Array(leftover.byteLength + value.byteLength);
            combined.set(leftover, 0);
            combined.set(value, leftover.byteLength);
          } else {
            combined = value;
          }
          const usableLen = combined.byteLength - (combined.byteLength % 2);
          if (usableLen > 0) {
            schedulePcm16Chunk(combined.subarray(0, usableLen), sampleRate, gen);
          }
          leftover = usableLen < combined.byteLength ? combined.slice(usableLen) : new Uint8Array(0);
        }
        if (ttsAbortCtrl === ctrl) ttsAbortCtrl = null;
        if (!receivedAny) {
          return speakWithBrowserFallback(spoken, gen, "empty audio");
        }
        finishSpeakingIfDone(gen);
        return true;
      } catch (err) {
        if (ttsAbortCtrl === ctrl) ttsAbortCtrl = null;
        if (gen !== speakGen || (err && err.name === "AbortError")) return false;
        return speakWithBrowserFallback(
          spoken,
          gen,
          err && err.message ? String(err.message).slice(0, 48) : "network error"
        );
      }
    }

    function abortActiveStt() {
      if (sttAbortCtrl) {
        try {
          sttAbortCtrl.abort();
        } catch (_e) {
          /* ignore */
        }
        sttAbortCtrl = null;
      }
    }

    function stopSpeechRecOnly() {
      const sr = activeSpeechRec;
      if (sr) {
        activeSpeechRec = null;
        sr.onresult = null;
        sr.onerror = null;
        sr.onend = null;
        try {
          sr.abort();
        } catch (_e) {
          /* ignore */
        }
      }
    }

    function stopRecorderOnly(cancelOnly = false) {
      stopSpeechRecOnly();
      const rec = activeRecorder;
      recorderCancelled = Boolean(cancelOnly);
      if (rec) {
        try {
          if (rec.state !== "inactive") {
            if (!cancelOnly && typeof rec.requestData === "function") {
              try {
                rec.requestData();
              } catch (_e) {
                /* ignore */
              }
            }
            rec.stop();
          }
        } catch (_e) {
          /* ignore */
        }
      }
      listening = false;
    }

    function stopVad() {
      if (vadTimer !== null) {
        window.clearInterval(vadTimer);
        vadTimer = null;
      }
      if (micSource) {
        try {
          micSource.disconnect();
        } catch (_e) {
          /* ignore */
        }
        micSource = null;
      }
      analyser = null;
      timeBuf = null;
    }

    function releaseMic() {
      stopVad();
      stopRecorderOnly(true);
      if (micStream && typeof micStream.getTracks === "function") {
        try {
          micStream.getTracks().forEach((t) => t.stop());
        } catch (_e) {
          /* ignore */
        }
      }
      micStream = null;
      activeRecorder = null;
      listening = false;
      recorderStarting = false;
    }

    function triggerBargeIn() {
      // Stop playback and abort the unfinished reply IMMEDIATELY — before transcription!
      activeTurnGen += 1;
      abortActiveStt();
      stopSpeaking({ silent: true });
      transcribing = false;
      callState = "listening";
      try {
        onInterrupt();
      } catch (_e) {
        /* ignore */
      }
      voiceAboveSince = 0;
      silenceSince = 0;
      startCaptureLoop({ fromInterrupt: true });
      emitState({
        error: null,
        notice: "Listening… (interrupted reply)",
      });
    }

    function startFastBrowserStt({ fromInterrupt = false } = {}) {
      if (!SpeechRec || !callActive || preferServerStt) return false;
      stopSpeechRecOnly();
      let sr;
      try {
        sr = new SpeechRec();
      } catch (_e) {
        preferServerStt = true;
        return false;
      }
      const activeLang = lang;
      const myTurnGen = activeTurnGen;
      const startedFromInterrupt = Boolean(fromInterrupt);
      // In hinglish mode use en-IN so English sentences stay in English letters instead of
      // being coerced into Devanagari; hi-IN strictly uses hi-IN.
      sr.lang = activeLang === "hi-IN" ? "hi-IN" : "en-IN";
      sr.continuous = false;
      sr.interimResults = true;
      sr.maxAlternatives = 1;

      let finalText = "";
      let interimText = "";
      let failedToServer = false;
      let lastConfidence = 1;

      activeSpeechRec = sr;
      listening = true;
      callState = "listening";
      utteranceFromInterrupt = startedFromInterrupt;
      speechDetected = startedFromInterrupt;

      sr.onresult = (event) => {
        if (activeSpeechRec !== sr) return;
        let interim = "";
        for (let i = event.resultIndex; i < event.results.length; i += 1) {
          const alt = event.results[i][0];
          const piece = alt ? alt.transcript : "";
          if (event.results[i].isFinal) {
            finalText += piece;
            if (alt && typeof alt.confidence === "number" && alt.confidence > 0) {
              lastConfidence = alt.confidence;
            }
          } else {
            interim += piece;
          }
        }
        interimText = interim.trim();
        const combined = (finalText + " " + interim).trim();
        if (combined) {
          speechDetected = true;
          emitState({ error: null, notice: `Hearing: "${combined}"` });
        }
      };

      sr.onerror = (event) => {
        if (activeSpeechRec !== sr) return;
        const code = event && event.error ? String(event.error) : "";
        if (code === "network" || code === "service-not-allowed") {
          failedToServer = true;
          preferServerStt = true;
          stopSpeechRecOnly();
          startCaptureLoop({ fromInterrupt: startedFromInterrupt });
          return;
        }
        if (code === "no-speech" || code === "aborted") return;
        listening = false;
        emitState({ error: `Voice input issue (${code}) — still listening.` });
      };

      sr.onend = () => {
        if (activeSpeechRec !== sr) return;
        activeSpeechRec = null;
        listening = false;
        if (failedToServer || !callActive || myTurnGen !== activeTurnGen) return;
        const spoken = (finalText || interimText).trim();
        if (!spoken || isFillerOrNoise(spoken)) {
          if (callActive && !speaking && !transcribing) startCaptureLoop({ fromInterrupt: false });
          return;
        }
        if (lastConfidence < 0.45 && canUseRecorder) {
          emitState({ error: null, notice: "Didn't catch that clearly — please say it again." });
          if (callActive && !speaking && !transcribing) startCaptureLoop({ fromInterrupt: false });
          return;
        }
        emitState({ error: null, notice: `Heard: "${spoken}"` });
        onFinal(spoken, {
          interrupted: startedFromInterrupt,
          turnGen: myTurnGen,
          voiceLang: activeLang,
        });
      };

      try {
        sr.start();
        emitState({
          error: null,
          notice: startedFromInterrupt
            ? "Listening… (interrupted reply)"
            : `Listening (${langLabel(activeLang)})…`,
        });
        return true;
      } catch (_e) {
        activeSpeechRec = null;
        preferServerStt = true;
        return false;
      }
    }

    function startCaptureLoop({ fromInterrupt = false } = {}) {
      if (!callActive || !micStream) return;
      // Chrome's monolingual SpeechRecognition (en-IN/hi-IN) mangles mixed Hinglish
      // (e.g. "North Indian khilao" -> "Northern and Cloud"). Use multilingual Gemini STT
      // in hinglish mode when MediaRecorder is available; keep instant browser STT for
      // single-language en-IN and hi-IN.
      const useBrowserFastPath =
        !preferServerStt && SpeechRec && (lang !== "hinglish" || !canUseRecorder);
      if (useBrowserFastPath) {
        if (startFastBrowserStt({ fromInterrupt })) return;
      }
      if (!canUseRecorder) return;
      if (activeRecorder && activeRecorder.state === "recording") {
        if (fromInterrupt) {
          utteranceFromInterrupt = true;
          speechDetected = true;
          if (!speechStartedAt) speechStartedAt = Date.now();
          speechPeakRms = Math.max(speechPeakRms, MIN_PEAK_RMS);
        }
        listening = true;
        callState = "listening";
        return;
      }

      const preferredMime = pickRecorderMimeType();
      let rec;
      try {
        const recOpts = { audioBitsPerSecond: 24000 };
        if (preferredMime) recOpts.mimeType = preferredMime;
        rec = new window.MediaRecorder(micStream, recOpts);
      } catch (_e) {
        try {
          rec = preferredMime
            ? new window.MediaRecorder(micStream, { mimeType: preferredMime })
            : new window.MediaRecorder(micStream);
        } catch (_e2) {
          emitState({ error: "Could not start audio recorder — type below." });
          return;
        }
      }

      const chunks = [];
      const activeLang = lang;
      const startedFromInterrupt = Boolean(fromInterrupt);
      utteranceFromInterrupt = startedFromInterrupt;
      speechDetected = startedFromInterrupt;
      speechStartedAt = startedFromInterrupt ? Date.now() : 0;
      speechPeakRms = startedFromInterrupt ? MIN_PEAK_RMS : 0;
      silenceSince = 0;
      voiceAboveSince = 0;
      captureStartTime = Date.now();
      recorderCancelled = false;
      activeRecorder = rec;
      listening = true;
      callState = "listening";

      rec.ondataavailable = (ev) => {
        if (ev && ev.data && ev.data.size > 0) chunks.push(ev.data);
      };

      rec.onerror = () => {
        if (activeRecorder === rec) activeRecorder = null;
        listening = false;
        if (callActive) emitState({ error: "Recording hiccup — still listening, try again." });
      };

      rec.onstop = async () => {
        if (activeRecorder === rec) activeRecorder = null;
        listening = false;
        const cancelled = recorderCancelled;
        const wasSpeech = speechDetected;
        const wasInterrupted = utteranceFromInterrupt;
        const peakRms = speechPeakRms;
        const speechDurMs = speechStartedAt ? Date.now() - speechStartedAt : 0;
        recorderCancelled = false;
        speechDetected = false;
        speechStartedAt = 0;
        speechPeakRms = 0;
        utteranceFromInterrupt = false;

        if (cancelled) {
          emitState({ error: null });
          return;
        }
        // Strict anti-hallucination gate: never send silent, tiny, or low-energy noise clips.
        const hasRealSpeech =
          wasSpeech &&
          (wasInterrupted || (speechDurMs >= MIN_SPEECH_DURATION_MS && peakRms >= MIN_PEAK_RMS));
        if (!hasRealSpeech) {
          if (callActive && !speaking && !transcribing) startCaptureLoop({ fromInterrupt: false });
          emitState({ error: null });
          return;
        }

        const actualMime = (rec.mimeType || preferredMime || "audio/webm").split(";", 1)[0].trim();
        const blob = new Blob(chunks, { type: actualMime || "audio/webm" });
        if (blob.size < 200) {
          if (callActive && !speaking && !transcribing) startCaptureLoop({ fromInterrupt: false });
          emitState({ error: null });
          return;
        }

        const myTurnGen = activeTurnGen;
        abortActiveStt();
        const sttCtrl = new AbortController();
        sttAbortCtrl = sttCtrl;
        const sttTimer = window.setTimeout(() => {
          if (sttAbortCtrl === sttCtrl) {
            try {
              sttCtrl.abort();
            } catch (_e) {
              /* ignore */
            }
          }
        }, STT_TIMEOUT_MS);

        transcribing = true;
        callState = "thinking";
        emitState({ error: null, notice: "Transcribing voice…" });

        try {
          const audioBase64 = await blobToBase64(blob);
          const result = await fallbackTranscribe({
            audioBase64,
            mimeType: actualMime || "audio/webm",
            lang: activeLang,
            signal: sttCtrl.signal,
          });
          if (myTurnGen !== activeTurnGen) return; // Superseded by another barge-in!
          transcribing = false;
          const text = result && typeof result.text === "string" ? result.text.trim() : "";
          if (!text || isFillerOrNoise(text)) {
            if (callActive && !speaking) startCaptureLoop({ fromInterrupt: false });
            emitState({
              error: null,
              notice: text ? "Ignored filler — still listening…" : "Didn't catch that — still listening…",
            });
            return;
          }
          emitState({ error: null, notice: `Heard: "${text}"` });
          onFinal(text, {
            interrupted: wasInterrupted,
            turnGen: myTurnGen,
            voiceLang: activeLang,
          });
        } catch (err) {
          if (myTurnGen !== activeTurnGen) return;
          transcribing = false;
          if (callActive && !speaking) startCaptureLoop({ fromInterrupt: false });
          const timedOut = err && err.name === "AbortError";
          emitState({
            error: timedOut
              ? "Voice took too long — still listening, try again."
              : (err && err.message) ||
                "Could not transcribe right now — still listening, or type below.",
          });
        } finally {
          window.clearTimeout(sttTimer);
          if (sttAbortCtrl === sttCtrl) sttAbortCtrl = null;
        }
      };

      try {
        rec.start(250);
      } catch (_e) {
        if (activeRecorder === rec) activeRecorder = null;
        listening = false;
        emitState({ error: "Could not start microphone capture — try again or type below." });
        return;
      }

      emitState({
        error: null,
        notice: startedFromInterrupt
          ? "Listening… (interrupted reply)"
          : `Listening (${langLabel(activeLang)})…`,
      });
    }

    function startVad() {
      stopVad();
      if (!micStream) return;
      const ctx = ensureAudioContext();
      if (!ctx || typeof ctx.createAnalyser !== "function") return;
      try {
        micSource = ctx.createMediaStreamSource(micStream);
        analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        analyser.smoothingTimeConstant = 0.2;
        timeBuf = new Float32Array(analyser.fftSize);
        micSource.connect(analyser);
      } catch (_e) {
        return;
      }

      vadTimer = window.setInterval(() => {
        if (!callActive || !analyser || !timeBuf) return;
        const rms = computeMicRms(analyser, timeBuf);
        const now = Date.now();
        const isBusy = speaking || callState === "thinking" || transcribing;
        const threshold = isBusy
          ? Math.max(0.05, noiseFloor * 5.0)
          : Math.max(0.028, noiseFloor * 3.5);

        if (rms < threshold * 0.85 && !speechDetected && !isBusy) {
          noiseFloor = noiseFloor * 0.94 + rms * 0.06;
          noiseFloor = Math.min(0.025, Math.max(0.002, noiseFloor));
        }

        if (isBusy) {
          if (rms >= threshold) {
            if (!voiceAboveSince) voiceAboveSince = now;
            if (now - voiceAboveSince >= BARGE_IN_HOLD_MS) {
              triggerBargeIn();
            }
          } else {
            voiceAboveSince = 0;
          }
          return;
        }

      // Capture / Listening state (browser SpeechRec handles its own end-of-speech!)
        if (activeSpeechRec) return;
        if (!activeRecorder) return;
        const endThreshold = Math.max(0.018, noiseFloor * 2.5);
        if (!speechDetected) {
          if (rms >= threshold) {
            if (!voiceAboveSince) voiceAboveSince = now;
            if (now - voiceAboveSince >= LISTEN_ONSET_MS) {
              speechDetected = true;
              speechStartedAt = voiceAboveSince;
              speechPeakRms = rms;
              silenceSince = 0;
              emitState({ error: null, notice: "Hearing you…" });
            }
          } else {
            voiceAboveSince = 0;
          }
        } else if (rms >= endThreshold) {
          speechPeakRms = Math.max(speechPeakRms, rms);
          silenceSince = 0;
        } else {
          if (!silenceSince) silenceSince = now;
          if (now - silenceSince >= END_SILENCE_MS) {
            stopRecorderOnly(false);
            return;
          }
        }

        const elapsed = now - captureStartTime;
        if (speechDetected && elapsed >= MAX_RECORD_MS) {
          stopRecorderOnly(false);
        } else if (!speechDetected && elapsed >= IDLE_REARM_MS) {
          stopRecorderOnly(false);
        }
      }, VAD_INTERVAL_MS);
    }

    async function startCall() {
      if (callActive || recorderStarting) return true;
      if (!canUseRecorder) {
        emitState({
          error: "Hands-free voice requires a browser with microphone recording — please type below.",
        });
        return false;
      }
      if (window.isSecureContext === false) {
        emitState({ error: "Microphone requires HTTPS or localhost — please type below." });
        return false;
      }

      ensureAudioContext();
      recorderStarting = true;
      emitState({ error: null, notice: "Opening microphone…" });

      let stream;
      try {
        stream = await window.navigator.mediaDevices.getUserMedia({
          audio: {
            echoCancellation: true,
            noiseSuppression: true,
            autoGainControl: true,
          },
        });
      } catch (err) {
        recorderStarting = false;
        const name = err && err.name ? String(err.name) : "";
        if (name === "NotAllowedError" || name === "PermissionDeniedError") {
          emitState({
            error: "Microphone permission denied. Allow mic access in your browser address bar.",
          });
        } else if (name === "NotFoundError" || name === "DevicesNotFoundError") {
          emitState({ error: "No microphone found or it is in use by another app." });
        } else {
          emitState({ error: "Could not access microphone — allow permission or type below." });
        }
        return false;
      }

      recorderStarting = false;
      micStream = stream;
      callActive = true;
      noiseFloor = 0.006;
      voiceAboveSince = 0;
      silenceSince = 0;
      startVad();
      startCaptureLoop({ fromInterrupt: false });
      return true;
    }

    function endCall() {
      callActive = false;
      callState = "idle";
      activeTurnGen += 1;
      abortActiveStt();
      transcribing = false;
      stopSpeaking({ silent: true });
      releaseMic();
      try {
        onInterrupt();
      } catch (_e) {
        /* ignore */
      }
      emitState({ error: null, notice: null });
    }

    function setCallState(next) {
      if (next === "thinking") {
        callState = "thinking";
        stopRecorderOnly(true);
        emitState({ error: null, notice: "Thinking…" });
      } else if (next === "listening" && callActive && !speaking && !transcribing) {
        callState = "listening";
        startCaptureLoop({ fromInterrupt: false });
      }
    }

    function resumeListeningIfCall() {
      if (callActive && !speaking && !transcribing && !activeRecorder) {
        startCaptureLoop({ fromInterrupt: false });
      }
    }

    function beginTurn() {
      activeTurnGen += 1;
      return activeTurnGen;
    }

    function setLang(nextLang) {
      lang = normalizeLang(nextLang);
      try {
        window.localStorage.setItem(LANG_KEY, lang);
      } catch (_e) {
        /* ignore */
      }
      if (callActive && listening && !speaking && !transcribing) {
        stopRecorderOnly(true);
        startCaptureLoop({ fromInterrupt: false });
      }
      emitState();
      return lang;
    }

    function cycleLang() {
      const idx = VALID_LANGS.indexOf(lang);
      return setLang(VALID_LANGS[(idx + 1) % VALID_LANGS.length]);
    }

    function toggleReply() {
      replyEnabled = !replyEnabled;
      try {
        window.localStorage.setItem(TTS_KEY, replyEnabled ? "on" : "off");
      } catch (_e) {
        /* ignore */
      }
      if (!replyEnabled) stopSpeaking({ silent: true });
      emitState();
      return replyEnabled;
    }

    function sendNow() {
      if (activeSpeechRec) {
        try {
          activeSpeechRec.stop();
        } catch (_e) {
          /* ignore */
        }
        return;
      }
      if (!activeRecorder) return;
      speechDetected = true;
      if (!speechStartedAt) speechStartedAt = Date.now() - MIN_SPEECH_DURATION_MS;
      speechPeakRms = Math.max(speechPeakRms, MIN_PEAK_RMS);
      stopRecorderOnly(false);
    }

    return {
      startListening: startCall,
      stopListening: () => (activeRecorder ? stopRecorderOnly(false) : endCall()),
      sendNow,
      cancelListening: endCall,
      startCall,
      endCall,
      toggleListening: () => (callActive || recorderStarting ? endCall() : startCall()),
      speak,
      stopSpeaking: () => stopSpeaking({ silent: false }),
      setCallState,
      resumeListeningIfCall,
      beginTurn,
      getTurnGen: () => activeTurnGen,
      setLang,
      toggleLang: cycleLang,
      cycleLang,
      toggleReply,
      triggerBargeIn,
      isFillerOrNoise,
      getState: () => ({
        callActive,
        callState,
        listening,
        speaking,
        transcribing,
        mode,
        lang,
        langLabel: langLabel(lang),
        replyEnabled,
        sttSupported,
        ttsSupported,
        error: lastError,
        notice: lastNotice,
      }),
    };
  }

  window.TwiggyVoice = {
    create: createVoiceController,
    cleanForSpeech,
    isFillerOrNoise,
    normalizeLang,
    langLabel,
  };
})();
