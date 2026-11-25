"""
WhatsApp Web Persistent Playwright Driver (src/whatsapp_browser.py)
Automates WhatsApp Web in Google Chrome with persistent session state:
- Manages device pairing and persistent cookies/tokens
- Ingests incoming text & voice messages
- Types with human-like delays
- Locates and triggers native Voice Call buttons
"""

import os
import sys
import time
import base64
import logging
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
from playwright.sync_api import sync_playwright, BrowserContext, Page, ElementHandle

logger = logging.getLogger("whatsapp_browser")
BASE_DIR = Path(__file__).resolve().parent.parent
PROFILE_DIR = BASE_DIR / "data" / "whatsapp_browser_profile"
PROFILE_DIR.mkdir(parents=True, exist_ok=True)

MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


WEB_AUDIO_BRIDGE_SCRIPT = """
(function() {
    console.log('[WhatsAppCallBridge] Initializing WebRTC, AudioWorklet & Web Audio Bridge...');
    window.__aiAudioCtx = null;
    window.__aiMasterGain = null;
    window.__aiDests = [];
    window.__aiCurrentSource = null;
    window.__aiPlayResolve = null;
    window.__remoteAudioStream = null;
    window.__remoteTrackId = null;
    window.__allPCs = [];
    window.__callConnected = false;
    window.__protectGreetingUntil = 0;
    window.__vadCtx = null;

    window.__setCallState = function(connected, protectGreetingMs) {
        window.__callConnected = !!connected;
        if (connected && protectGreetingMs) {
            window.__protectGreetingUntil = Date.now() + protectGreetingMs;
        } else if (!connected) {
            window.__protectGreetingUntil = 0;
        }
        if (window.__vadCtx && window.__vadCtx.state === 'suspended') {
            window.__vadCtx.resume().catch(() => {});
        }
        console.log('[WhatsAppCallBridge] Call state updated -> connected=' + window.__callConnected);
    };

    function ensureAiAudioGraph() {
        if (window.__aiAudioCtx && window.__aiMasterGain) {
            if (window.__aiAudioCtx.state === 'suspended') {
                window.__aiAudioCtx.resume().catch(() => {});
            }
            return window.__aiAudioCtx;
        }
        const AudioContext = window.AudioContext || window.webkitAudioContext;
        const ctx = new AudioContext({ sampleRate: 16000 });
        if (ctx.state === 'suspended') ctx.resume().catch(() => {});

        const masterGain = ctx.createGain();
        masterGain.gain.setValueAtTime(1.0, ctx.currentTime);

        // Pure digital zero carrier (0.0 amplitude) — keeps stream active with ZERO AGC hiss
        try {
            if (ctx.createConstantSource) {
                const silentNode = ctx.createConstantSource();
                silentNode.offset.setValueAtTime(0.0, ctx.currentTime);
                silentNode.connect(masterGain);
                silentNode.start();
            } else {
                const silentBuf = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate);
                const silentSrc = ctx.createBufferSource();
                silentSrc.buffer = silentBuf;
                silentSrc.loop = true;
                silentSrc.connect(masterGain);
                silentSrc.start();
            }
        } catch(e) {
            console.warn('[WhatsAppCallBridge] Carrier init warning:', e);
        }

        window.__aiAudioCtx = ctx;
        window.__aiMasterGain = masterGain;
        return ctx;
    }

    window.__playAiSpeechBuffer = function(base64Wav, protectGreetingMs) {
        return new Promise((resolve, reject) => {
            try {
                const ctx = ensureAiAudioGraph();
                if (window.__aiCurrentSource) {
                    try { window.__aiCurrentSource.stop(); } catch(e) {}
                    window.__aiCurrentSource = null;
                }

                const binary = atob(base64Wav);
                const len = binary.length;
                const bytes = new Uint8Array(len);
                for (let i = 0; i < len; i++) bytes[i] = binary.charCodeAt(i);

                ctx.decodeAudioData(bytes.buffer, (buffer) => {
                    const durationMs = Math.round(buffer.duration * 1000);
                    const protectMs = protectGreetingMs ? Math.max(protectGreetingMs, durationMs + 300) : 1500;
                    window.__protectGreetingUntil = Date.now() + protectMs;
                    window.__aiSpeakingUntil = Date.now() + durationMs + 150;

                    const src = ctx.createBufferSource();
                    src.buffer = buffer;
                    src.connect(window.__aiMasterGain);
                    window.__aiCurrentSource = src;
                    src.onended = () => {
                        if (window.__aiCurrentSource === src) {
                            window.__aiCurrentSource = null;
                            window.__aiSpeakingUntil = 0;
                        }
                        console.log('[WhatsAppCallBridge] AI finished speaking utterance.');
                    };
                    src.start(0);
                    console.log('[WhatsAppCallBridge] AI speaking audio into call stream (' + buffer.duration.toFixed(2) + 's)...');
                    resolve({ ok: true, duration: buffer.duration });
                }, reject);
            } catch(err) {
                console.error('[WhatsAppCallBridge] playAiSpeechBuffer error:', err);
                reject(err);
            }
        });
    };

    window.__stopAiSpeech = function() {
        if (window.__aiCurrentSource) {
            try { window.__aiCurrentSource.stop(); } catch(e) {}
            window.__aiCurrentSource = null;
            window.__aiSpeakingUntil = 0;
            console.log('[WhatsAppCallBridge] AI speech stopped (user barge-in).');
        }
    };

    // Pure 16-bit Mono WAV encoder in browser memory
    function encodeWav(samples, sampleRate) {
        const buffer = new ArrayBuffer(44 + samples.length * 2);
        const view = new DataView(buffer);
        function writeStr(offset, str) {
            for (let i = 0; i < str.length; i++) view.setUint8(offset + i, str.charCodeAt(i));
        }
        writeStr(0, 'RIFF');
        view.setUint32(4, 36 + samples.length * 2, true);
        writeStr(8, 'WAVE');
        writeStr(12, 'fmt ');
        view.setUint32(16, 16, true);
        view.setUint16(20, 1, true);  // PCM format
        view.setUint16(22, 1, true);  // Mono
        view.setUint32(24, sampleRate, true);
        view.setUint32(28, sampleRate * 2, true); // ByteRate
        view.setUint16(32, 2, true);  // BlockAlign
        view.setUint16(34, 16, true); // 16-bit
        writeStr(36, 'data');
        view.setUint32(40, samples.length * 2, true);

        let offset = 44;
        for (let i = 0; i < samples.length; i++, offset += 2) {
            let s = Math.max(-1, Math.min(1, samples[i]));
            view.setInt16(offset, s < 0 ? s * 0x8000 : s * 0x7FFF, true);
        }
        return buffer;
    }

    function arrayBufferToBase64(buffer) {
        let binary = '';
        const bytes = new Uint8Array(buffer);
        const len = bytes.byteLength;
        for (let i = 0; i < len; i++) {
            binary += String.fromCharCode(bytes[i]);
        }
        return btoa(binary);
    }

    // 1. Hook getUserMedia (Microphone Channel into WhatsApp VoIP)
    if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia) {
        const origGUM = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        navigator.mediaDevices.getUserMedia = async function(constraints) {
            console.log('[WhatsAppCallBridge] getUserMedia requested with constraints:', JSON.stringify(constraints));
            if (!constraints || !constraints.audio) return origGUM(constraints);

            try {
                const ctx = ensureAiAudioGraph();
                const dest = ctx.createMediaStreamDestination();
                window.__aiMasterGain.connect(dest);

                // Keep active destinations list and prune ended ones
                window.__aiDests = window.__aiDests.filter(d => {
                    const t = d.stream.getAudioTracks()[0];
                    return t && t.readyState === 'live';
                });
                window.__aiDests.push(dest);
                dest.stream.__isAiBridgeStream = true;

                console.log('[WhatsAppCallBridge] Microphone stream replaced with shared AI MediaStreamDestination (active dests: ' + window.__aiDests.length + ').');
                return dest.stream;
            } catch(e) {
                console.error('[WhatsAppCallBridge] getUserMedia hook failed:', e);
                return origGUM(constraints);
            }
        };
    }

    // 2. Hook AudioWorkletNode (WhatsApp Web WASM VoIP plays caller audio via playback AudioWorkletNode!)
    if (window.AudioWorkletNode) {
        const OrigAudioWorkletNode = window.AudioWorkletNode;
        function WrappedAudioWorkletNode(context, name, options) {
            const node = new OrigAudioWorkletNode(context, name, options);
            console.log('[WhatsAppCallBridge] AudioWorkletNode created:', name);
            if (typeof name === 'string' && /(playback|capture)/i.test(name)) {
                if (/playback/i.test(name)) {
                    window.__voipCallEnded = false;
                    window.__voipCallEndedAt = null;
                    window.__callEndedEvent = null;
                    try {
                        window.__setupAudioNodeVad(node, context, 'worklet:' + name);
                    } catch(e) {
                        console.error('[WhatsAppCallBridge] Failed to tap playback AudioWorkletNode:', e);
                    }
                }
                try {
                    if (node.port && typeof node.port.postMessage === 'function') {
                        const origPostMessage = node.port.postMessage.bind(node.port);
                        node.port.postMessage = function(...args) {
                            const msg = args[0];
                            if ((msg && typeof msg === 'object' && msg.type === 'stop') || msg === 'stop') {
                                window.__voipCallEnded = true;
                                window.__voipCallEndedAt = Date.now();
                                window.__callEndedEvent = {
                                    source: 'AudioWorkletNode.port.postMessage',
                                    worklet: name,
                                    ended_at_ms: window.__voipCallEndedAt
                                };
                                console.log('[WhatsAppCallBridge] VoIP worklet stop signal:', name);
                            }
                            return origPostMessage(...args);
                        };
                    }
                } catch(e) {
                    console.error('[WhatsAppCallBridge] Failed to wrap AudioWorkletNode port:', e);
                }
            }
            return node;
        }
        WrappedAudioWorkletNode.prototype = OrigAudioWorkletNode.prototype;
        Object.setPrototypeOf(WrappedAudioWorkletNode, OrigAudioWorkletNode);
        window.AudioWorkletNode = WrappedAudioWorkletNode;
    }

    // 3. Hook RTCPeerConnection (Legacy / Fallback Remote Caller Audio Listener)
    const OrigPC = window.RTCPeerConnection || window.webkitRTCPeerConnection;
    if (OrigPC) {
        function WrappedRTCPeerConnection(...args) {
            const pc = new OrigPC(...args);
            window.__allPCs.push(pc);
            console.log('[WhatsAppCallBridge] New RTCPeerConnection instance created. Total tracked:', window.__allPCs.length);

            pc.addEventListener('track', (e) => {
                if (e.track && e.track.kind === 'audio') {
                    const stream = (e.streams && e.streams[0]) ? e.streams[0] : new MediaStream([e.track]);
                    window.__setupRemoteAudioListener(stream, 'rtc-track');
                }
            });

            let userOnTrack = null;
            Object.defineProperty(pc, 'ontrack', {
                get: () => userOnTrack,
                set: (fn) => {
                    userOnTrack = fn;
                    pc.addEventListener('track', (e) => {
                        if (e.track && e.track.kind === 'audio') {
                            const stream = (e.streams && e.streams[0]) ? e.streams[0] : new MediaStream([e.track]);
                            window.__setupRemoteAudioListener(stream, 'rtc-ontrack');
                        }
                        if (typeof userOnTrack === 'function') userOnTrack.call(pc, e);
                    });
                }
            });

            return pc;
        }
        WrappedRTCPeerConnection.prototype = OrigPC.prototype;
        Object.setPrototypeOf(WrappedRTCPeerConnection, OrigPC);
        window.RTCPeerConnection = WrappedRTCPeerConnection;
        if (window.webkitRTCPeerConnection) window.webkitRTCPeerConnection = WrappedRTCPeerConnection;
    }

    // 4. Hook HTMLMediaElement.prototype.srcObject (fallback for ScriptProcessor/element playback)
    const origSrcObjectDesc = Object.getOwnPropertyDescriptor(HTMLMediaElement.prototype, 'srcObject');
    if (origSrcObjectDesc && origSrcObjectDesc.set) {
        const origSet = origSrcObjectDesc.set;
        Object.defineProperty(HTMLMediaElement.prototype, 'srcObject', {
            set: function(stream) {
                if (stream && !stream.__isAiBridgeStream && !window.__workletVadActive && (stream instanceof MediaStream || (stream.getAudioTracks && stream.getAudioTracks().length > 0))) {
                    console.log('[WhatsAppCallBridge] HTMLMediaElement srcObject assigned MediaStream');
                    if (!window.__remoteAudioStream || !window.__remoteAudioStream.active) {
                        window.__setupRemoteAudioListener(stream, 'media-element');
                    }
                }
                return origSet.call(this, stream);
            },
            get: origSrcObjectDesc.get,
            configurable: true
        });
    }

    // 5. Shared Sample-Level RMS VAD Graph Builder (Same-AudioContext when possible)
    function attachVadProcessor(sourceNode, vadCtx, sourceTag) {
        const sr = vadCtx.sampleRate || 48000;
        const bufferSize = 4096;
        const processor = vadCtx.createScriptProcessor(bufferSize, 1, 1);

        // ~500ms pre-roll blocks
        const preRollBlocks = Math.max(2, Math.round((0.5 * sr) / bufferSize));
        const minSpeechSamples = Math.round(0.35 * sr);
        const preRollBuffer = [];

        let isSpeaking = false;
        let silenceStartTime = null;
        let speechSamples = [];
        let lastLogTime = 0;
        let dynamicNoiseFloor = 0.005;
        let strongSpeechFrames = 0;

        processor.onaudioprocess = function(e) {
            const inputData = e.inputBuffer.getChannelData(0);

            // Gate speech capture until call is connected so dial/ringback tones never trigger Whisper
            if (!window.__callConnected) {
                if (isSpeaking) {
                    isSpeaking = false;
                    silenceStartTime = null;
                    speechSamples = [];
                }
                strongSpeechFrames = 0;
                return;
            }

            const blockCopy = new Float32Array(inputData);
            let sumSquares = 0;
            for (let i = 0; i < inputData.length; i++) {
                sumSquares += inputData[i] * inputData[i];
            }
            const rms = Math.sqrt(sumSquares / inputData.length);

            dynamicNoiseFloor = 0.95 * dynamicNoiseFloor + 0.05 * Math.min(rms, 0.05);
            const speechThreshold = Math.max(0.025, dynamicNoiseFloor * 2.4);

            const now = Date.now();
            if (now - lastLogTime > 2500) {
                console.log('[WhatsAppCallBridge] Audio RMS: ' + rms.toFixed(4) +
                            ' | Floor: ' + dynamicNoiseFloor.toFixed(4) +
                            ' | Threshold: ' + speechThreshold.toFixed(4) +
                            ' | Speaking: ' + isSpeaking);
                lastLogTime = now;
            }

            if (rms > speechThreshold) {
                if (rms > 0.08) {
                    strongSpeechFrames += 1;
                }
                if (!isSpeaking) {
                    isSpeaking = true;
                    silenceStartTime = null;
                    console.log('[WhatsAppCallBridge] 🗣️ Caller started speaking! (RMS: ' + rms.toFixed(4) + ')');

                    speechSamples = [];
                    for (let b of preRollBuffer) {
                        for (let i = 0; i < b.length; i++) speechSamples.push(b[i]);
                    }
                } else {
                    silenceStartTime = null;
                }

                // Require sustained strong speech (>=3 frames > 0.08 RMS) and past protected greeting window for barge-in
                if (strongSpeechFrames >= 3 && now > (window.__protectGreetingUntil || 0) && window.__stopAiSpeech) {
                    window.__stopAiSpeech();
                }

                for (let i = 0; i < blockCopy.length; i++) {
                    speechSamples.push(blockCopy[i]);
                }
            } else {
                strongSpeechFrames = 0;
                if (isSpeaking) {
                    for (let i = 0; i < blockCopy.length; i++) {
                        speechSamples.push(blockCopy[i]);
                    }

                    if (!silenceStartTime) {
                        silenceStartTime = now;
                    } else if (now - silenceStartTime > 700) {
                        isSpeaking = false;
                        silenceStartTime = null;

                        const durationSec = (speechSamples.length / sr).toFixed(2);
                        console.log('[WhatsAppCallBridge] 🛑 Caller finished speaking! Duration: ' + durationSec + 's');

                        if (speechSamples.length > minSpeechSamples) {
                            try {
                                const wavBuffer = encodeWav(speechSamples, sr);
                                const wavB64 = arrayBufferToBase64(wavBuffer);
                                console.log('[WhatsAppCallBridge] 🚀 Dispatching audio WAV (' + wavB64.length + ' bytes b64 @ ' + sr + 'Hz) to Python...');
                                if (window.pythonBridgeCallerSpeech) {
                                    window.pythonBridgeCallerSpeech(wavB64);
                                }
                            } catch(err) {
                                console.error('[WhatsAppCallBridge] Error encoding WAV:', err);
                            }
                        }
                        speechSamples = [];
                    }
                } else {
                    preRollBuffer.push(blockCopy);
                    if (preRollBuffer.length > preRollBlocks) {
                        preRollBuffer.shift();
                    }
                }
            }
        };

        const muteGain = vadCtx.createGain();
        muteGain.gain.setValueAtTime(0, vadCtx.currentTime);
        sourceNode.connect(processor);
        processor.connect(muteGain);
        muteGain.connect(vadCtx.destination);
        console.log('[WhatsAppCallBridge] VAD audio graph connected (' + sourceTag + ' @ ' + sr + 'Hz).');
    }

    window.__setupAudioNodeVad = function(node, ctx, sourceTag) {
        if (!node || !ctx) return;
        if (window.__tappedNodes && window.__tappedNodes.has(node)) return;
        window.__tappedNodes = window.__tappedNodes || new WeakSet();
        window.__tappedNodes.add(node);
        window.__workletVadActive = true;
        window.__vadCtx = ctx;
        if (ctx.state === 'suspended') ctx.resume().catch(() => {});
        attachVadProcessor(node, ctx, sourceTag);
    };

    window.__setupRemoteAudioListener = function(stream, sourceTag) {
        if (!stream || stream.__isAiBridgeStream || window.__workletVadActive || !stream.getAudioTracks || stream.getAudioTracks().length === 0) return;
        const track = stream.getAudioTracks()[0];
        if (!track || track.readyState !== 'live') return;
        if (window.__remoteTrackId === track.id) return;

        window.__remoteTrackId = track.id;
        window.__remoteAudioStream = stream;

        console.log('[WhatsAppCallBridge] Activating fallback VAD listener on remote track (' + (sourceTag || 'unknown') + '):', track.id);

        try {
            if (window.__vadCtx && window.__vadCtx.state !== 'closed') {
                try { window.__vadCtx.close(); } catch(e) {}
            }
            const AudioContext = window.AudioContext || window.webkitAudioContext;
            const vadCtx = new AudioContext({ sampleRate: 16000 });
            window.__vadCtx = vadCtx;
            if (vadCtx.state === 'suspended') vadCtx.resume().catch(() => {});

            const source = vadCtx.createMediaStreamSource(stream);
            attachVadProcessor(source, vadCtx, sourceTag || 'stream');
        } catch(e) {
            console.error('[WhatsAppCallBridge] Remote listener initialization failed:', e);
        }
    };
})();
"""


class WhatsAppBrowser:
    """Automates WhatsApp Web using Playwright with persistent session storage."""

    def __init__(self, headless: bool = False, profile_dir: Optional[Path] = None):
        self.headless = headless
        self.profile_dir = str(profile_dir or PROFILE_DIR)
        self.chrome_bin = MAC_CHROME if os.path.exists(MAC_CHROME) else None

        self.playwright = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.is_logged_in = False
        self.on_caller_speech_callback = None

    def start(self):
        """Launches Playwright persistent browser context and navigates to WhatsApp Web."""
        logger.info(f"🌐 Launching Google Chrome with persistent profile at: {self.profile_dir}")
        self.playwright = sync_playwright().start()

        launch_args = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--use-fake-ui-for-media-stream",  # Auto-grants microphone web permissions without popups
            "--autoplay-policy=no-user-gesture-required",
        ]
        if self.headless:
            launch_args.append(
                "--user-agent=Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36"
            )

        launch_kwargs = {
            "user_data_dir": self.profile_dir,
            "headless": self.headless,
            "viewport": {"width": 1400, "height": 950},
            "permissions": ["microphone"],
            "args": launch_args
        }
        if self.chrome_bin:
            launch_kwargs["executable_path"] = self.chrome_bin

        self.context = self.playwright.chromium.launch_persistent_context(**launch_kwargs)
        self.context.add_init_script(WEB_AUDIO_BRIDGE_SCRIPT)

        self.page = self.context.pages[0] if self.context.pages else self.context.new_page()
        self.page.on("console", self._on_browser_console)
        self.page.expose_function("pythonBridgeCallerSpeech", self._handle_caller_speech)

        logger.info("⏳ Navigating to https://web.whatsapp.com...")
        self.page.goto("https://web.whatsapp.com", wait_until="domcontentloaded", timeout=60000)
        if not self.headless:
            try:
                self.page.bring_to_front()
            except Exception:
                pass
        self._check_login_status()

    def _on_browser_console(self, msg):
        """Displays internal Web Audio bridge events from Chrome directly in the terminal."""
        text = msg.text
        if "[WhatsAppCallBridge]" in text:
            print(f"\033[96m{text}\033[0m", flush=True)

    def _handle_caller_speech(self, base64_audio: str):
        """Called asynchronously when browser VAD packages caller's speech utterance."""
        print(f"\033[92m[PYTHON] 🗣️ Received caller speech packet ({len(base64_audio)} b64 bytes) from browser VAD!\033[0m", flush=True)
        if self.on_caller_speech_callback:
            try:
                self.on_caller_speech_callback(base64_audio)
            except Exception as e:
                logger.error(f"Error in caller speech callback: {e}")
                print(f"\033[91m[PYTHON] Error in speech callback: {e}\033[0m", flush=True)

    def set_call_connected(self, connected: bool, protect_greeting_ms: int = 0):
        """Signals browser VAD bridge whether call is live so ringtones never trigger STT."""
        if not self.page:
            return
        try:
            self.page.evaluate(
                "([c, p]) => { if (window.__setCallState) window.__setCallState(c, p); }",
                [bool(connected), int(protect_greeting_ms)]
            )
        except Exception as e:
            logger.debug(f"set_call_connected error: {e}")

    def play_ai_speech(self, wav_b64: str, protect_greeting_ms: int = 0) -> bool:
        """Streams base64 48kHz mono PCM WAV into the active call microphone."""
        if not self.page:
            logger.error("play_ai_speech failed: self.page is None")
            return False
        try:
            res = self.page.evaluate("""async ([b64, protectMs]) => {
                if (typeof window.__playAiSpeechBuffer !== 'function') {
                    console.error('[WhatsAppCallBridge] CRITICAL: window.__playAiSpeechBuffer is NOT defined!');
                    return { ok: false, error: '__playAiSpeechBuffer not defined' };
                }
                try {
                    console.log('[WhatsAppCallBridge] 🗣️ Streaming AI speech into call stream (size: ' + b64.length + ')...');
                    await window.__playAiSpeechBuffer(b64, protectMs);
                    return { ok: true };
                } catch(err) {
                    console.error('[WhatsAppCallBridge] Playback error:', err);
                    return { ok: false, error: err.toString() };
                }
            }""", [wav_b64, int(protect_greeting_ms)])
            if not res or not res.get("ok"):
                logger.warning(f"play_ai_speech status: {res}")
                return False
            return True
        except Exception as e:
            logger.error(f"Error playing AI speech buffer: {e}")
            return False

    def get_call_status(self) -> Dict[str, Any]:
        """Checks in-call state, timer, and ended status strictly inside call overlay or VoIP collection."""
        if not self.page:
            return {"is_active": False, "connected": False, "timer": None, "status_text": "ended"}
        try:
            return self.page.evaluate("""() => {
                // 0. Instant VoIP worklet stop signal (fires immediately on CallTerminateReceived)
                if (window.__voipCallEnded) {
                    return {
                        is_active: false,
                        connected: false,
                        timer: null,
                        status_text: 'ended',
                        has_end_btn: false,
                        internal_state: 'worklet_stopped',
                        voip_ended_at: window.__voipCallEndedAt || null
                    };
                }

                // 1. Check active call overlay / end-call button strictly
                const endBtn = document.querySelector(
                    'button[aria-label*="End call" i], ' +
                    'button[aria-label*="Leave call" i], ' +
                    'button[title*="End call" i], ' +
                    '[data-icon="end-call"], ' +
                    '[data-icon="phone-down"], ' +
                    'svg title'
                );
                let realEndBtn = null;
                if (endBtn) {
                    if (endBtn.tagName === 'TITLE') {
                        const t = Array.from(document.querySelectorAll('svg title')).find(x => /call-end|end-call|hangup/i.test(x.textContent || ''));
                        realEndBtn = t ? t.closest('button') : null;
                    } else {
                        realEndBtn = endBtn;
                    }
                }
                if (!realEndBtn) {
                    realEndBtn = document.querySelector(
                        'button[aria-label*="End call" i], button[aria-label*="Leave call" i], [data-icon="end-call"], [data-icon="phone-down"]'
                    );
                }

                // 2. Search for timer (e.g. 0:04) and call status ONLY outside chat list & message panes
                const statusWords = ['calling...', 'ringing...', 'connecting...', 'reconnecting...', 'calling', 'ringing'];
                const allLeaves = Array.from(document.querySelectorAll('span, div, p')).filter(el => {
                    if (el.children.length > 0) return false;
                    if (el.closest('#pane-side, [role="row"], [data-id*="false_"], [data-id*="true_"], [data-testid="conversation-panel-messages"]')) return false;
                    return true;
                });

                const statusEl = allLeaves.find(el => {
                    const t = (el.innerText || '').trim().toLowerCase();
                    return statusWords.includes(t);
                });

                // Only treat a mm:ss timer as a live call timer if an active call bar (realEndBtn) exists
                // and look inside that call bar container!
                let timerEl = null;
                if (realEndBtn) {
                    let container = realEndBtn.parentElement;
                    for (let depth = 0; depth < 6 && container; depth++) {
                        const rect = container.getBoundingClientRect ? container.getBoundingClientRect() : null;
                        if (rect && rect.height >= 40 && rect.width >= 150) {
                            const cLeaves = Array.from(container.querySelectorAll('span, div, p')).filter(el => el.children.length === 0);
                            timerEl = cLeaves.find(el => /^[0-9]{1,2}:[0-5][0-9]$/.test((el.innerText || '').trim()));
                            if (timerEl) break;
                        }
                        container = container.parentElement;
                    }
                }

                // 3. Also inspect WhatsApp's internal WAWebVoipOngoingCallCollection if available
                let internalCallState = null;
                try {
                    if (window.require) {
                        const oc = window.require('WAWebVoipOngoingCallCollection');
                        const coll = oc && oc.WAWebVoipOngoingCallCollection;
                        if (coll && typeof coll.getModelsArray === 'function') {
                            const models = coll.getModelsArray();
                            if (models && models.length > 0) {
                                const m = models[0];
                                internalCallState = m.callState || m.state || 'active';
                            }
                        }
                    }
                } catch(e) {}

                const isCallActive = !!(realEndBtn || statusEl || internalCallState);
                const isConnected = !!(timerEl || (realEndBtn && !statusEl && internalCallState !== 'calling' && internalCallState !== 'ringing'));

                return {
                    is_active: isCallActive,
                    connected: isConnected,
                    timer: timerEl ? timerEl.innerText.trim() : null,
                    status_text: statusEl ? statusEl.innerText.trim() : (timerEl ? timerEl.innerText.trim() : (internalCallState || (isConnected ? 'connected' : 'idle'))),
                    has_end_btn: !!realEndBtn,
                    internal_state: internalCallState
                };
            }""")
        except Exception:
            return {"is_active": False, "connected": False, "timer": None, "status_text": "error"}

    def _dismiss_modals(self):
        """Dismisses blocking WhatsApp Web modals ('Use here', 'What's new' Continue, OK)."""
        try:
            for sel in [
                'button:has-text("Use here"), div[role="button"]:has-text("Use here"), [data-testid="popup-controls-ok"]',
                'div[role="dialog"] button:has-text("Continue")',
                'button:has-text("Continue")',
            ]:
                loc = self.page.locator(sel).first
                if loc.is_visible():
                    loc.click()
                    time.sleep(1)
        except Exception:
            pass

    def _ensure_abprops_calling_enabled(self):
        """Ensures WhatsApp Web synced full ABProps so WebRTC Voice Calling is enabled."""
        try:
            check = self.page.evaluate("""() => {
                if (!window.require) return { skip: true };
                try {
                    const gating = window.require('WAWebVoipGatingUtils');
                    const enabled = gating && gating.isCallingEnabled ? gating.isCallingEnabled() : null;
                    return { enabled: enabled };
                } catch(e) {
                    return { skip: true, err: String(e) };
                }
            }""")
            if check.get("enabled") is False:
                logger.info("🔄 Web calling flag is False (stale ABProps hash). Refreshing ABProps from server...")
                self.page.evaluate("""() => {
                    localStorage.removeItem('abprops');
                    localStorage.removeItem('abprops-refresh-id');
                    localStorage.removeItem('AbpropsWebRefreshId');
                }""")
                self.page.reload(wait_until="domcontentloaded", timeout=60000)
                chat_pane = self.page.locator("#pane-side, [data-testid=\"chat-list\"], [aria-label*=\"Chat list\" i]").first
                chat_pane.wait_for(state="visible", timeout=20000)
                time.sleep(2)
                self._dismiss_modals()
        except Exception as e:
            logger.debug(f"ABProps check error: {e}")

    def _check_login_status(self) -> bool:
        """Checks whether the main chat list pane is loaded."""
        try:
            self._dismiss_modals()

            chat_pane = self.page.locator("#pane-side, [data-testid=\"chat-list\"], [aria-label*=\"Chat list\" i]").first
            # Wait up to 8 seconds
            chat_pane.wait_for(state="visible", timeout=8000)
            self.is_logged_in = True
            self._dismiss_modals()
            self._ensure_abprops_calling_enabled()
            logger.info("✅ WhatsApp Web session is authenticated and active!")
            return True
        except Exception:
            self.is_logged_in = False
            return False

    def wait_for_manual_login(self, timeout_sec: int = 180) -> bool:
        """
        Pauses and waits for the user to scan the QR code or link their device.
        Updates status as soon as the home chat pane appears.
        """
        if self._check_login_status():
            return True

        logger.info("📲 Please scan the QR code on your screen using WhatsApp on your phone (Linked Devices)...")
        time.sleep(3)
        # Capture QR code screenshot as backup for user
        try:
            qr_file = str(BASE_DIR / "data" / "whatsapp_qr.png")
            self.page.screenshot(path=qr_file)
            logger.info(f"📸 QR code preview saved to: {qr_file}")
        except Exception:
            pass

        start_time = time.time()
        while time.time() - start_time < timeout_sec:
            self._dismiss_modals()

            if self._check_login_status():
                logger.info("🎉 Device successfully paired! Session permanently saved to disk.")
                return True
            time.sleep(2)

        logger.warning("⏱️ Timeout waiting for WhatsApp Web login.")
        return False

    def open_chat(self, phone_number: str) -> bool:
        """Navigates to direct chat with phone number formatted as clean digits."""
        clean_num = phone_number.replace("+", "").replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
        chat_url = f"https://web.whatsapp.com/send?phone={clean_num}"
        logger.info(f"💬 Opening chat with +{clean_num}...")

        try:
            self.page.goto(chat_url, wait_until="domcontentloaded", timeout=45000)
            self._dismiss_modals()
            # Wait for message input box
            input_box = self._get_message_input_locator()
            input_box.wait_for(state="visible", timeout=25000)
            self._dismiss_modals()
            time.sleep(1.5)
            return True
        except Exception as e:
            logger.error(f"Failed to open chat with +{clean_num}: {e}")
            return False

    def _get_message_input_locator(self):
        """Locates the message typing area across WhatsApp Web DOM variations."""
        return self.page.locator(
            "footer div[contenteditable=\"true\"], "
            "div[contenteditable=\"true\"][data-tab=\"10\"], "
            "div[contenteditable=\"true\"][aria-placeholder*=\"message\" i], "
            "div[data-testid=\"conversation-compose-box-input\"]"
        ).first

    def send_text_message(self, message: str) -> bool:
        """Types message with human-like keystroke delays and dispatches it."""
        try:
            inp = self._get_message_input_locator()
            inp.click()
            time.sleep(0.5)

            # Split message into lines to handle multi-line formatting with Shift+Enter
            lines = message.split("\n")
            for idx, line in enumerate(lines):
                if line:
                    self.page.keyboard.type(line, delay=25)
                if idx < len(lines) - 1:
                    self.page.keyboard.down("Shift")
                    self.page.keyboard.press("Enter")
                    self.page.keyboard.up("Shift")
                    time.sleep(0.1)

            time.sleep(0.8)
            # Press enter to send
            self.page.keyboard.press("Enter")
            time.sleep(1.5)
            logger.info("📤 WhatsApp message dispatched.")
            return True
        except Exception as e:
            logger.error(f"Failed to send text message: {e}")
            return False

    def get_conversation_history(self, max_messages: int = 10) -> List[Dict[str, Any]]:
        """
        Extracts recent conversation turns from the open chat pane.
        Identifies text content, incoming vs outgoing, and voice note indicators.
        """
        try:
            eval_js = """
            (() => {
                const results = [];
                const rows = document.querySelectorAll('div[data-testid^="msg-container"], div.message-in, div.message-out');
                
                rows.forEach(r => {
                    const isOut = r.classList.contains('message-out') || r.querySelector('[data-testid="msg-check"]') !== null;
                    const textEl = r.querySelector('.selectable-text, span[dir="ltr"], div.copyable-text');
                    const text = textEl ? textEl.innerText.trim() : '';
                    
                    // Check for audio / voice message element
                    const hasAudio = r.querySelector('audio, [data-testid="audio-play"], span[data-icon="audio-play"]') !== null;
                    const audioEl = r.querySelector('audio');
                    const audioSrc = audioEl ? audioEl.src : '';
                    
                    if (text || hasAudio) {
                        results.push({
                            sender: isOut ? "assistant" : "lead",
                            text: text,
                            is_voice_note: hasAudio,
                            audio_src: audioSrc
                        });
                    }
                });
                return results;
            })()
            """
            raw_history = self.page.evaluate(eval_js)
            return raw_history[-max_messages:]
        except Exception as e:
            logger.debug(f"Error fetching conversation history: {e}")
            return []

    def extract_latest_incoming_voice_note_bytes(self) -> Optional[bytes]:
        """
        Extracts the audio payload of the most recent incoming voice note in the open chat.
        Downloads the media blob from the browser memory.
        """
        try:
            extract_js = """
            (async () => {
                // Find latest incoming audio element in DOM
                const inMessages = Array.from(document.querySelectorAll('div.message-in, div[data-testid*="msg-container"]'));
                let latestAudio = null;
                
                for (let i = inMessages.length - 1; i >= 0; i--) {
                    const r = inMessages[i];
                    const aud = r.querySelector('audio');
                    if (aud && aud.src) {
                        latestAudio = aud;
                        break;
                    }
                }
                
                if (!latestAudio) return null;
                
                try {
                    const resp = await fetch(latestAudio.src);
                    const blob = await resp.blob();
                    return new Promise((resolve) => {
                        const reader = new FileReader();
                        reader.onloadend = () => resolve(reader.result.split(',')[1]);
                        reader.readAsDataURL(blob);
                    });
                } catch(e) {
                    return null;
                }
            })()
            """
            base64_audio = self.page.evaluate(extract_js)
            if base64_audio:
                return base64.b64decode(base64_audio)
            return None
        except Exception as e:
            logger.error(f"Error extracting voice note audio: {e}")
            return None

    def click_voice_call_button(self) -> bool:
        """
        Finds the native Voice Call icon in the chat header and clicks it strictly
        (never clicking Video Call). Verifies the call overlay opens instead of
        a desktop-app download prompt.
        """
        call_selectors = [
            "#main header button[aria-label=\"Voice call\"]",
            "#main header button[aria-label*=\"Voice call\" i]",
            "#main header button[aria-label*=\"Audio call\" i]",
            "#main header button:has(span[data-icon=\"phone\"])",
            "#main header button:has(span[data-icon=\"phone-outline\"])",
            "#main header span[data-icon=\"phone\"]",
            "#main header span[data-icon=\"phone-outline\"]",
            "header button[aria-label=\"Voice call\"]",
            "header button[aria-label*=\"Voice call\" i]",
            "header button[aria-label*=\"Audio call\" i]",
        ]

        logger.info("📞 Locating Voice Call button in chat header...")
        start_t = time.time()
        while time.time() - start_t < 12:
            self._dismiss_modals()
            for sel in call_selectors:
                try:
                    btn = self.page.locator(sel).first
                    if btn.is_visible():
                        try:
                            self.page.evaluate("() => { window.__voipCallEnded = false; window.__voipCallEndedAt = null; window.__callEndedEvent = null; }")
                        except Exception:
                            pass
                        box = btn.bounding_box()
                        if box:
                            self.page.mouse.move(box["x"] + box["width"]/2, box["y"] + box["height"]/2)
                            time.sleep(0.15)
                            self.page.mouse.down()
                            time.sleep(0.08)
                            self.page.mouse.up()
                        else:
                            btn.click(force=True)

                        time.sleep(0.8)
                        # If a confirmation dialog appears ("Start voice call?" / "Call"), confirm if needed
                        try:
                            call_confirm = self.page.locator('div[role="dialog"] button:has-text("Call"), div[role="dialog"] button:has-text("Voice call")').first
                            if call_confirm.is_visible():
                                call_confirm.click()
                        except Exception:
                            pass

                        # Check if blocked by "Make calls with the Mac/Windows app" popup
                        popup_blocked = self.page.evaluate("""() => {
                            const txt = (document.body.innerText || '');
                            return txt.includes('Make calls with the Mac app') || txt.includes('Download WhatsApp for Mac to start making calls');
                        }""")
                        if popup_blocked:
                            logger.warning("⚠️ WhatsApp Web showed 'Make calls with the Mac app' prompt — WebRTC calling is disabled in this session.")
                            self.page.screenshot(path=str(BASE_DIR / "data" / "call_attempt.png"))
                            return False

                        logger.info("📞 Placed WhatsApp Voice Call via native Voice Call button.")
                        time.sleep(1.5)
                        self.page.screenshot(path=str(BASE_DIR / "data" / "call_active.png"))
                        return True
                except Exception:
                    continue
            time.sleep(1)

        # Capture screenshot for visual verification
        try:
            self.page.screenshot(path=str(BASE_DIR / "data" / "call_attempt.png"))
        except Exception:
            pass

        logger.warning("⚠️ Could not locate Voice Call button in current chat header.")
        return False

    def hangup_call(self) -> bool:
        """Clicks the red End Call button if an active call overlay exists."""
        end_call_selectors = [
            "button[aria-label*=\"End call\" i]",
            "button[aria-label*=\"Leave call\" i]",
            "span[data-icon=\"end-call\"]",
            "span[data-icon=\"phone-down\"]",
            "div[role=\"button\"][aria-label*=\"End call\" i]",
            "div[data-testid=\"call-overlay\"] button"
        ]
        for sel in end_call_selectors:
            try:
                btn = self.page.locator(sel).first
                if btn.is_visible():
                    btn.click(force=True)
                    logger.info("📴 Hangup successful.")
                    return True
            except Exception:
                continue
        return False

    def get_unread_conversations(self) -> List[Dict[str, str]]:
        """Scans the left chat sidebar for incoming unread messages."""
        try:
            eval_js = """
            (() => {
                const results = [];
                const chatItems = document.querySelectorAll('div[data-testid="cell-frame-container"], div[role="listitem"]');
                chatItems.forEach(item => {
                    const badge = item.querySelector('span[aria-label*="unread" i], span.unread');
                    const titleEl = item.querySelector('span[title], div[data-testid="cell-frame-title"] span');
                    if (badge && titleEl) {
                        results.push({
                            title: titleEl.innerText.trim(),
                            unread_count: badge.innerText ? badge.innerText.trim() : '1'
                        });
                    }
                });
                return results;
            })()
            """
            return self.page.evaluate(eval_js)
        except Exception:
            return []

    def get_latest_voip_internal_logs(self, since_ms: int = 0) -> Dict[str, Any]:
        """Reads WhatsApp Web IndexedDB (`wawc` -> `logs`) since `since_ms` for C++ WASM VoIP fs metrics & events."""
        if not self.page:
            return {}
        try:
            return self.page.evaluate("""async (sinceMs) => {
                const res = {
                    since_ms: sinceMs || 0,
                    voip_call_ended: !!window.__voipCallEnded,
                    voip_call_ended_at: window.__voipCallEndedAt || null,
                    call_ended_event: window.__callEndedEvent || null,
                    metrics: {},
                    summary: {},
                    events: [],
                    raw_line_count: 0,
                };
                const parseTs = (line) => {
                    const m = String(line).match(/(\\d{4})-(\\d{2})-(\\d{2})\\s+(\\d{2}):(\\d{2}):(\\d{2})\\.(\\d{3})/);
                    if (!m) return null;
                    return new Date(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6], +m[7]).getTime();
                };
                const extractLines = (val) => {
                    if (val == null) return [];
                    if (typeof val === 'string') return val.split('\\n');
                    if (Array.isArray(val)) return val.flatMap(extractLines);
                    if (typeof val === 'object') {
                        const cand = val.log ?? val.logs ?? val.text ?? val.msg ?? val.message ?? val.entries ?? val.data;
                        if (cand != null) return extractLines(cand);
                        return [JSON.stringify(val)];
                    }
                    return [String(val)];
                };
                return await new Promise((resolve) => {
                    try {
                        const req = indexedDB.open('wawc');
                        req.onerror = () => resolve({ ...res, error: 'indexeddb_open_error' });
                        req.onsuccess = () => {
                            const db = req.result;
                            if (!db.objectStoreNames.contains('logs')) {
                                db.close();
                                return resolve({ ...res, error: 'no_logs_store' });
                            }
                            const tx = db.transaction(['logs'], 'readonly');
                            const store = tx.objectStore('logs');
                            const matched = [];
                            let visited = 0;
                            let olderStreak = 0;
                            const curReq = store.openCursor(null, 'prev');
                            curReq.onerror = () => { db.close(); resolve(res); };
                            curReq.onsuccess = (ev) => {
                                const cur = ev.target.result;
                                if (!cur || visited >= 1500 || olderStreak >= 40) {
                                    db.close();
                                    matched.reverse();
                                    res.raw_line_count = matched.length;
                                    for (const line of matched) {
                                        const fsMatch = line.match(/\\bfs\\s+([a-zA-Z0-9_]+)\\s*:\\s*(.+)$/);
                                        if (fsMatch) {
                                            const k = fsMatch[1];
                                            let vRaw = fsMatch[2].trim();
                                            const num = Number(vRaw);
                                            res.metrics[k] = Number.isFinite(num) && vRaw !== '' ? num : vRaw.replace(/^['"]|['"]$/g, '');
                                        }
                                        if (/CallTerminate|CallEnded|voip:.*(?:state|spkrProc|mic|Capture|Playback|ended)/i.test(line)) {
                                            if (res.events.length < 60) res.events.push(line.slice(0, 260));
                                        }
                                    }
                                    const coreKeys = [
                                        'call_term_reason',
                                        'tx_total_bytes',
                                        'rx_total_bytes',
                                        'audio_tx_pkt_count',
                                        'mic_avg_power',
                                        'spkr_avg_power',
                                        'call_record_silence_ratio',
                                        'dtx_tx_duration_t',
                                        'call_tx_pkt_loss_pct',
                                        'call_sampling_rate',
                                        'device_native_sampling_rate',
                                        'audio_codec_encoded_voice_frames',
                                        'non_voice_frames'
                                    ];
                                    for (const ck of coreKeys) {
                                        if (ck in res.metrics) res.summary[ck] = res.metrics[ck];
                                    }
                                    return resolve(res);
                                }
                                visited++;
                                const val = cur.value;
                                let rowTs = null;
                                if (val && typeof val === 'object') {
                                    const rawTs = val.ts ?? val.timestamp ?? val.time ?? val.t;
                                    if (typeof rawTs === 'number') {
                                        rowTs = rawTs < 1e11 ? rawTs * 1000 : rawTs;
                                    }
                                }
                                const lines = extractLines(val);
                                let keptAny = false;
                                for (let i = lines.length - 1; i >= 0; i--) {
                                    const line = String(lines[i] || '').trim();
                                    if (!line) continue;
                                    const lTs = parseTs(line) ?? rowTs;
                                    if (sinceMs && lTs !== null && lTs < (sinceMs - 2000)) {
                                        olderStreak++;
                                        continue;
                                    }
                                    olderStreak = 0;
                                    keptAny = true;
                                    matched.push(line);
                                }
                                if (!keptAny && rowTs !== null && sinceMs && rowTs < (sinceMs - 2000)) {
                                    olderStreak++;
                                }
                                cur.continue();
                            };
                        };
                    } catch (err) {
                        resolve({ ...res, error: String(err) });
                    }
                });
            }""", int(since_ms or 0))
        except Exception as e:
            return {"error": str(e)}

    def close(self):
        """Closes browser session cleanly."""
        try:
            if self.context:
                self.context.close()
            if self.playwright:
                self.playwright.stop()
        except Exception:
            pass
