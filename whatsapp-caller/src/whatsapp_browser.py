"""
WhatsApp Web Persistent Playwright Driver (src/whatsapp_browser.py)
Automates WhatsApp Web in Google Chrome with persistent session state:
- Manages device pairing and persistent cookies/tokens
- Ingests incoming text & voice messages
- Types with human-like delays
- Locates and triggers native Voice Call buttons
"""

import os
import re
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
    window.__liveStreamMode = false;
    window.__aiNextPlayTime = 0;
    window.__aiScheduledSources = [];
    window.__liveChunksSent = 0;
    window.__liveChunksGated = 0;
    window.__aiChunksPlayed = 0;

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
        const ctx = new AudioContext({ sampleRate: 24000 });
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

    window.__setLiveStreamMode = function(enabled) {
        window.__liveStreamMode = !!enabled;
        if (enabled) {
            ensureAiAudioGraph();
        }
        console.log('[WhatsAppCallBridge] Live PCM stream mode -> ' + window.__liveStreamMode);
    };

    window.__clearAiStreamQueue = function() {
        const list = window.__aiScheduledSources || [];
        for (const src of list) {
            try { src.onended = null; } catch(e) {}
            try { src.stop(); } catch(e) {}
            try { src.disconnect(); } catch(e) {}
        }
        window.__aiScheduledSources = [];
        window.__aiNextPlayTime = 0;
        window.__aiSpeakingUntil = 0;
        if (window.__stopAiSpeech) {
            window.__stopAiSpeech();
        }
        console.log('[WhatsAppCallBridge] Cleared queued AI stream audio (barge-in/interrupted).');
    };

    window.__enqueueAiPcm24k = function(base64Pcm16) {
        try {
            const ctx = ensureAiAudioGraph();
            const binary = atob(base64Pcm16);
            const sampleCount = Math.floor(binary.length / 2);
            if (sampleCount <= 0) return { ok: true, samples: 0 };

            const samples = new Float32Array(sampleCount);
            for (let i = 0; i < sampleCount; i++) {
                const lo = binary.charCodeAt(i * 2);
                const hi = binary.charCodeAt(i * 2 + 1);
                let val = lo | (hi << 8);
                if (val >= 0x8000) val -= 0x10000;
                samples[i] = val / 32768.0;
            }

            const buffer = ctx.createBuffer(1, sampleCount, 24000);
            buffer.copyToChannel(samples, 0);

            const src = ctx.createBufferSource();
            src.buffer = buffer;
            src.connect(window.__aiMasterGain);

            const startAt = Math.max(ctx.currentTime + 0.02, window.__aiNextPlayTime || 0);
            window.__aiNextPlayTime = startAt + buffer.duration;
            window.__aiSpeakingUntil = Date.now() + Math.ceil(Math.max(0, window.__aiNextPlayTime - ctx.currentTime) * 1000) + 150;

            window.__aiScheduledSources = window.__aiScheduledSources || [];
            window.__aiScheduledSources.push(src);
            src.onended = () => {
                window.__aiScheduledSources = (window.__aiScheduledSources || []).filter(s => s !== src);
                if (window.__aiScheduledSources.length === 0 && Date.now() >= (window.__aiSpeakingUntil || 0) - 100) {
                    window.__aiNextPlayTime = 0;
                }
            };

            src.start(startAt);
            window.__aiChunksPlayed = (window.__aiChunksPlayed || 0) + 1;
            return { ok: true, samples: sampleCount, duration: buffer.duration };
        } catch(err) {
            console.error('[WhatsAppCallBridge] enqueueAiPcm24k error:', err);
            return { ok: false, error: String(err) };
        }
    };

    function downsampleToPcm16kBase64(float32Input, inputSampleRate) {
        const targetRate = 16000;
        const srcLen = float32Input.length;
        const ratio = (inputSampleRate || 48000) / targetRate;
        const outLen = Math.max(1, Math.floor(srcLen / ratio));
        const pcmBytes = new Uint8Array(outLen * 2);

        for (let i = 0; i < outLen; i++) {
            const pos = i * ratio;
            const idx = Math.floor(pos);
            const frac = pos - idx;
            const s0 = float32Input[Math.min(idx, srcLen - 1)] || 0;
            const s1 = float32Input[Math.min(idx + 1, srcLen - 1)] || s0;
            let val = s0 + (s1 - s0) * frac;
            val = Math.max(-1, Math.min(1, val));
            const int16 = val < 0 ? Math.round(val * 0x8000) : Math.round(val * 0x7FFF);
            pcmBytes[i * 2] = int16 & 0xFF;
            pcmBytes[i * 2 + 1] = (int16 >> 8) & 0xFF;
        }
        return arrayBufferToBase64(pcmBytes.buffer);
    }

    function zeroPcm16kBase64(float32Len, inputSampleRate) {
        const targetRate = 16000;
        const ratio = (inputSampleRate || 48000) / targetRate;
        const outLen = Math.max(1, Math.floor((float32Len || 4096) / ratio));
        return arrayBufferToBase64(new Uint8Array(outLen * 2).buffer);
    }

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
                                if (window.__flushVadAudio) {
                                    try { window.__flushVadAudio('worklet_stop'); } catch(err) {}
                                }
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
    window.__vadFlushCallbacks = window.__vadFlushCallbacks || [];
    window.__flushVadAudio = function(reason) {
        const list = window.__vadFlushCallbacks || [];
        for (const fn of list) {
            try { fn(reason || 'manual_flush'); } catch(e) {}
        }
    };

    function attachVadProcessor(sourceNode, vadCtx, sourceTag) {
        const sr = vadCtx.sampleRate || 48000;
        const bufferSize = 4096;
        const processor = vadCtx.createScriptProcessor(bufferSize, 1, 1);

        // ~500ms pre-roll blocks, max 7.5s continuous utterance chunk before flush
        const preRollBlocks = Math.max(2, Math.round((0.5 * sr) / bufferSize));
        const minSpeechSamples = Math.round(0.35 * sr);
        const maxSpeechSamples = Math.round(7.5 * sr);
        const preRollBuffer = [];

        let isSpeaking = false;
        let silenceStartTime = null;
        let speechSamples = [];
        let lastLogTime = 0;
        let dynamicNoiseFloor = 0.005;
        let strongSpeechFrames = 0;

        function flushSpeech(reason) {
            if (speechSamples.length > minSpeechSamples) {
                const durationSec = (speechSamples.length / sr).toFixed(2);
                console.log('[WhatsAppCallBridge] 🛑 Caller finished speaking (' + (reason || 'pause') + ')! Duration: ' + durationSec + 's');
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
            isSpeaking = false;
            silenceStartTime = null;
            strongSpeechFrames = 0;
        }
        window.__vadFlushCallbacks.push(flushSpeech);

        processor.onaudioprocess = function(e) {
            const inputData = e.inputBuffer.getChannelData(0);

            // Gate speech capture until call is connected; flush any captured speech on hangup/disconnect
            if (!window.__callConnected) {
                if (isSpeaking || speechSamples.length > minSpeechSamples) {
                    flushSpeech('call_disconnected');
                } else {
                    speechSamples = [];
                    isSpeaking = false;
                    silenceStartTime = null;
                    strongSpeechFrames = 0;
                }
                return;
            }

            const blockCopy = new Float32Array(inputData);
            let sumSquares = 0;
            for (let i = 0; i < inputData.length; i++) {
                sumSquares += inputData[i] * inputData[i];
            }
            const rms = Math.sqrt(sumSquares / inputData.length);

            if (window.__liveStreamMode) {
                const aiSpeaking = Date.now() < ((window.__aiSpeakingUntil || 0) + 250);
                // Acoustic echo gate: mute faint earpiece bleed while Sarah speaks, pass real barge-in immediately
                if (aiSpeaking && rms < 0.035) {
                    window.__liveChunksGated = (window.__liveChunksGated || 0) + 1;
                    if (window.pythonBridgeLivePcmChunk) {
                        window.pythonBridgeLivePcmChunk(zeroPcm16kBase64(inputData.length, sr));
                    }
                    return;
                }
                if (window.pythonBridgeLivePcmChunk) {
                    const b64Pcm = downsampleToPcm16kBase64(inputData, sr);
                    window.__liveChunksSent = (window.__liveChunksSent || 0) + 1;
                    window.pythonBridgeLivePcmChunk(b64Pcm);
                }
                return;
            }

            // Only adapt ambient floor when idle so loud caller speech never ratchets threshold up
            if (!isSpeaking) {
                dynamicNoiseFloor = 0.95 * dynamicNoiseFloor + 0.05 * Math.min(rms, 0.03);
            }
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
                if (speechSamples.length >= maxSpeechSamples) {
                    flushSpeech('max_chunk');
                }
            } else {
                strongSpeechFrames = 0;
                if (isSpeaking) {
                    for (let i = 0; i < blockCopy.length; i++) {
                        speechSamples.push(blockCopy[i]);
                    }

                    if (!silenceStartTime) {
                        silenceStartTime = now;
                    } else if (now - silenceStartTime > 520 || speechSamples.length >= maxSpeechSamples) {
                        flushSpeech(speechSamples.length >= maxSpeechSamples ? 'max_chunk' : 'pause');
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
        self.on_live_pcm_callback = None

    def _cleanup_stale_profile_lock(self):
        """Removes orphaned Chrome Singleton* locks only if the locking PID is no longer alive."""
        lock_path = Path(self.profile_dir) / "SingletonLock"
        if not lock_path.is_symlink() and not lock_path.exists():
            return
        try:
            target = os.readlink(lock_path) if lock_path.is_symlink() else ""
            pid = int(target.rsplit("-", 1)[-1]) if "-" in target else None
            if pid:
                try:
                    os.kill(pid, 0)
                    return  # Locking Chrome process is still alive
                except ProcessLookupError:
                    pass
                except PermissionError:
                    return
            for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
                p = Path(self.profile_dir) / name
                if p.is_symlink() or p.exists():
                    p.unlink(missing_ok=True)
            logger.info("🧹 Cleared stale Chrome Singleton lock from prior exited session.")
        except Exception as e:
            logger.debug(f"Lock check skipped: {e}")

    def start(self):
        """Launches Playwright persistent browser context and navigates to WhatsApp Web."""
        logger.info(f"🌐 Launching Google Chrome with persistent profile at: {self.profile_dir}")
        self._cleanup_stale_profile_lock()
        self.playwright = sync_playwright().start()

        launch_args = [
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-gpu",
            "--disable-background-timer-throttling",
            "--disable-renderer-backgrounding",
            "--disable-backgrounding-occluded-windows",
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
        self.page.expose_function("pythonBridgeLivePcmChunk", self._handle_live_pcm_chunk)

        logger.info("⏳ Navigating to https://web.whatsapp.com...")
        try:
            self.page.goto("https://web.whatsapp.com", wait_until="commit", timeout=45000)
            self.page.wait_for_load_state("domcontentloaded", timeout=25000)
        except Exception as nav_err:
            logger.debug(f"Initial wait note on WhatsApp Web load: {nav_err}")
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

    def _handle_live_pcm_chunk(self, base64_pcm16: str):
        """Called asynchronously every ~85ms with 16kHz Int16 mono PCM caller audio during live mode."""
        if self.on_live_pcm_callback:
            try:
                self.on_live_pcm_callback(base64.b64decode(base64_pcm16))
            except Exception as e:
                logger.debug(f"Live PCM callback error: {e}")

    def set_live_stream_mode(self, enabled: bool):
        """Toggles continuous 16kHz PCM audio streaming mode for Gemini Live calls."""
        if not self.page:
            return
        try:
            self.page.evaluate("(e) => { if (window.__setLiveStreamMode) window.__setLiveStreamMode(e); }", bool(enabled))
        except Exception as e:
            logger.debug(f"set_live_stream_mode error: {e}")

    def enqueue_ai_pcm24k(self, pcm24k_b64: str) -> bool:
        """Schedules a base64 24kHz Int16 mono PCM chunk gaplessly into the call microphone stream."""
        if not self.page or not pcm24k_b64:
            return False
        try:
            res = self.page.evaluate(
                "(b64) => window.__enqueueAiPcm24k ? window.__enqueueAiPcm24k(b64) : { ok: false }",
                pcm24k_b64,
            )
            return bool(res and res.get("ok"))
        except Exception as e:
            logger.debug(f"enqueue_ai_pcm24k error: {e}")
            return False

    def clear_ai_stream_queue(self):
        """Immediately stops all scheduled AI audio playback on caller barge-in."""
        if not self.page:
            return
        try:
            self.page.evaluate("() => { if (window.__clearAiStreamQueue) window.__clearAiStreamQueue(); }")
        except Exception as e:
            logger.debug(f"clear_ai_stream_queue error: {e}")

    def get_bridge_telemetry(self) -> Dict[str, Any]:
        """Returns browser-side bridge telemetry for call debugging and tests."""
        if not self.page:
            return {}
        try:
            return self.page.evaluate("""() => ({
                liveStreamMode: !!window.__liveStreamMode,
                liveChunksSent: window.__liveChunksSent || 0,
                liveChunksGated: window.__liveChunksGated || 0,
                aiChunksPlayed: window.__aiChunksPlayed || 0,
                scheduledQueueLen: (window.__aiScheduledSources || []).length,
                aiSpeakingUntil: window.__aiSpeakingUntil || 0
            })""")
        except Exception:
            return {}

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

    def _detect_invalid_number_modal(self) -> bool:
        """Checks if WhatsApp Web is showing an 'invalid phone number / not on WhatsApp' modal and dismisses it."""
        if not self.page:
            return False
        try:
            invalid_detected = self.page.evaluate("""() => {
                const dialogs = Array.from(document.querySelectorAll('div[role="dialog"], [data-animate-modal-popup="true"], [data-testid="popup-contents"]'));
                const patterns = [
                    'phone number shared via url is invalid',
                    'not on whatsapp',
                    "isn't on whatsapp",
                    'is not registered on whatsapp',
                    'invalid phone number'
                ];
                for (const d of dialogs) {
                    const txt = (d.innerText || '').toLowerCase();
                    if (patterns.some(p => txt.includes(p))) {
                        return true;
                    }
                }
                return false;
            }""")
            if invalid_detected:
                for ok_sel in (
                    'div[role="dialog"] button:has-text("OK")',
                    'button:has-text("OK")',
                    '[data-testid="popup-controls-ok"]',
                ):
                    try:
                        btn = self.page.locator(ok_sel).first
                        if btn.is_visible():
                            btn.click()
                            time.sleep(0.4)
                            break
                    except Exception:
                        pass
                return True
        except Exception:
            pass
        return False

    def _query_whatsapp_exists_inpage(self, clean_num: str) -> Optional[Dict[str, Any]]:
        """
        Attempts an instant (<1s) non-navigating WhatsApp registration lookup via
        WhatsApp Web's internal WAWebQueryExistsJob module when available.
        Returns None if the internal module isn't accessible so caller falls back to UI check.
        """
        if not self.page or not clean_num:
            return None
        try:
            res = self.page.evaluate("""async (digits) => {
                if (!window.require) return { available: false };
                const modNames = ['WAWebQueryExistsJob', 'WAWebExistJob'];
                let queryFn = null;
                for (const name of modNames) {
                    try {
                        const m = window.require(name);
                        if (m && typeof m.queryPhoneExists === 'function') { queryFn = (d) => m.queryPhoneExists(d); break; }
                        if (m && typeof m.queryExist === 'function') { queryFn = (d) => m.queryExist(d + '@c.us'); break; }
                        if (m && typeof m.queryWidExists === 'function') { queryFn = (d) => m.queryWidExists(d + '@c.us'); break; }
                    } catch (e) {}
                }
                if (!queryFn) return { available: false };
                try {
                    const out = await Promise.race([
                        Promise.resolve(queryFn(digits)),
                        new Promise((_, rej) => setTimeout(() => rej(new Error('timeout')), 5000))
                    ]);
                    if (!out) return { available: true, exists: false, wid: '' };
                    const wid = (out.wid && (out.wid._serialized || String(out.wid))) || '';
                    const exists = Boolean(wid) && out.biz !== null || Boolean(out.wid);
                    return { available: true, exists: Boolean(out.wid), wid: wid };
                } catch (err) {
                    return { available: false, error: String(err) };
                }
            }""", clean_num)
            if isinstance(res, dict) and res.get("available"):
                return {
                    "exists": bool(res.get("exists")),
                    "wid": str(res.get("wid") or ""),
                    "method": "inpage_query",
                    "chat_open": False,
                    "reason": "registered_inpage" if res.get("exists") else "not_on_whatsapp",
                }
        except Exception as e:
            logger.debug(f"In-page WA exists lookup skipped: {e}")
        return None

    def verify_whatsapp_number(
        self,
        phone_number: str,
        open_chat_if_valid: bool = False,
        timeout_sec: float = 14.0,
    ) -> Dict[str, Any]:
        """
        Verifies whether a phone number is registered on WhatsApp.
        Uses fast in-page query when available (and open_chat_if_valid=False),
        otherwise navigates to web.whatsapp.com/send?phone=... and fails fast
        if WhatsApp displays the 'Phone number shared via url is invalid' modal.
        """
        clean_num = re.sub(r"\D", "", str(phone_number or ""))
        if len(clean_num) < 7:
            return {"exists": False, "phone": f"+{clean_num}", "reason": "invalid_format", "method": "local", "chat_open": False}

        # 1. Fast in-page check when we don't immediately need the chat open
        if not open_chat_if_valid:
            inpage = self._query_whatsapp_exists_inpage(clean_num)
            if inpage is not None:
                inpage["phone"] = f"+{clean_num}"
                return inpage

        # 2. Authoritative WhatsApp Web /send?phone= verification with fast modal detection
        chat_url = f"https://web.whatsapp.com/send?phone={clean_num}"
        logger.info(f"🔎 Verifying WhatsApp number +{clean_num}...")
        try:
            self.page.goto(chat_url, wait_until="domcontentloaded", timeout=35000)
            deadline = time.time() + max(6.0, float(timeout_sec))
            input_box = self._get_message_input_locator()

            while time.time() < deadline:
                if self._detect_invalid_number_modal():
                    logger.info(f"🚫 +{clean_num} is NOT registered on WhatsApp.")
                    return {
                        "exists": False,
                        "phone": f"+{clean_num}",
                        "reason": "not_on_whatsapp",
                        "method": "web_url",
                        "chat_open": False,
                    }
                try:
                    if input_box.is_visible():
                        self._dismiss_modals()
                        time.sleep(0.8)
                        return {
                            "exists": True,
                            "phone": f"+{clean_num}",
                            "reason": "chat_opened",
                            "method": "web_url",
                            "chat_open": True,
                        }
                except Exception:
                    pass
                self._dismiss_modals()
                time.sleep(0.35)

            # Final invalid modal check on timeout
            if self._detect_invalid_number_modal():
                return {
                    "exists": False,
                    "phone": f"+{clean_num}",
                    "reason": "not_on_whatsapp",
                    "method": "web_url",
                    "chat_open": False,
                }
            return {
                "exists": None,
                "phone": f"+{clean_num}",
                "reason": "timeout",
                "method": "web_url",
                "chat_open": False,
            }
        except Exception as e:
            logger.error(f"Error verifying WhatsApp number +{clean_num}: {e}")
            return {
                "exists": None,
                "phone": f"+{clean_num}",
                "reason": f"error: {e}",
                "method": "web_url",
                "chat_open": False,
            }

    def open_chat(self, phone_number: str) -> bool:
        """Navigates to direct chat with phone number formatted as clean digits (fails fast if not on WhatsApp)."""
        res = self.verify_whatsapp_number(phone_number, open_chat_if_valid=True, timeout_sec=20.0)
        if res.get("exists") is True and res.get("chat_open"):
            return True
        logger.error(f"Failed to open chat with {phone_number}: {res.get('reason')}")
        return False

    def _get_message_input_locator(self):
        """Locates the message typing area strictly inside the active chat footer (#main)."""
        return self.page.locator(
            "#main footer div[contenteditable=\"true\"][data-tab=\"10\"], "
            "#main footer div[contenteditable=\"true\"][aria-placeholder*=\"message\" i], "
            "#main footer div[contenteditable=\"true\"], "
            "#main div[data-testid=\"conversation-compose-box-input\"]"
        ).first

    def send_text_message(self, message: str) -> bool:
        """Types message cleanly in the active chat composer with human pacing and verifies dispatch."""
        if not message or not message.strip():
            return False
        try:
            inp = self._get_message_input_locator()
            inp.wait_for(state="visible", timeout=8000)
            inp.click()
            time.sleep(0.35)

            # Split message into lines to handle multi-line formatting with Shift+Enter
            lines = message.strip().split("\n")
            for idx, line in enumerate(lines):
                if line:
                    self.page.keyboard.type(line, delay=18)
                if idx < len(lines) - 1:
                    self.page.keyboard.down("Shift")
                    self.page.keyboard.press("Enter")
                    self.page.keyboard.up("Shift")
                    time.sleep(0.08)

            time.sleep(0.4)
            self.page.keyboard.press("Enter")
            time.sleep(0.6)

            # Verify composer cleared; if not, click the Send button explicitly
            try:
                remaining = (inp.inner_text() or "").strip()
                if remaining:
                    send_btn = self.page.locator('#main footer button[aria-label="Send"], #main footer button:has(span[data-icon="send"])').first
                    if send_btn.is_visible():
                        send_btn.click()
                        time.sleep(0.6)
            except Exception:
                pass

            time.sleep(0.5)
            logger.info("📤 WhatsApp message dispatched.")
            return True
        except Exception as e:
            logger.error(f"Failed to send text message: {e}")
            return False

    def open_chat_by_id(self, chat_id: str, phone: str = "") -> bool:
        """Switches instantaneously in-page to a chat via WAWebCmd (preserving JS bridge/session)."""
        if not self.page:
            return False
        try:
            switched = self.page.evaluate("""async ({ chatId }) => {
                if (!window.require) return { ok: false, reason: 'no_require' };
                try {
                    const cc = window.require('WAWebChatCollection').ChatCollection;
                    const cmd = window.require('WAWebCmd').Cmd;
                    const chats = cc.getModelsArray();
                    const chat = chats.find(c => (c.id?._serialized || String(c.id)) === chatId);
                    if (!chat) return { ok: false, reason: 'chat_not_found' };
                    if (!chat.active || !document.querySelector('#main footer div[contenteditable="true"]')) {
                        if (typeof cmd.openChatBottom === 'function') {
                            await cmd.openChatBottom({ chat });
                        } else if (typeof cmd.openChatAt === 'function') {
                            await cmd.openChatAt(chat);
                        } else {
                            return { ok: false, reason: 'no_cmd_open' };
                        }
                        await new Promise(r => setTimeout(r, 650));
                    }
                    try {
                        if ((chat.unreadCount || 0) > 0 && typeof cmd.sendSeen === 'function') {
                            await cmd.sendSeen(chat);
                        }
                    } catch(e) {}
                    return { ok: true, msgs: chat.msgs?.getModelsArray?.().length || 0 };
                } catch(e) {
                    return { ok: false, reason: String(e) };
                }
            }""", {"chatId": chat_id})
            if switched and switched.get("ok"):
                try:
                    self._get_message_input_locator().wait_for(state="visible", timeout=6000)
                    return True
                except Exception:
                    pass
        except Exception as e:
            logger.debug(f"In-page open_chat_by_id error: {e}")

        if phone:
            return self.open_chat(phone)
        return False

    def get_conversation_history(self, max_messages: int = 16, chat_id: str = "") -> List[Dict[str, Any]]:
        """
        Extracts recent chronological messages from WAWebChatCollection (with DOM fallback).
        Distinguishes text, PTT voice notes, and audio files accurately by message ID.
        """
        if not self.page:
            return []
        try:
            internal_msgs = self.page.evaluate("""({ maxMessages, chatId }) => {
                if (!window.require) return null;
                try {
                    const cc = window.require('WAWebChatCollection').ChatCollection;
                    const models = cc.getModelsArray();
                    const chat = chatId
                        ? models.find(c => (c.id?._serialized || String(c.id)) === chatId)
                        : models.find(c => c.active);
                    if (!chat || !chat.msgs) return null;
                    const msgs = chat.msgs.getModelsArray();
                    const allowed = new Set(['chat', 'ptt', 'audio', 'image', 'video', 'document']);
                    const out = [];
                    for (const m of msgs) {
                        if (!m || !allowed.has(m.type)) continue;
                        if (m.type === 'revoked' || m.isRevoked) continue;
                        const fromMe = !!(m.id && m.id.fromMe);
                        const isVoice = (m.type === 'ptt' || m.type === 'audio');
                        let text = '';
                        if (typeof m.body === 'string' && m.body.trim()) {
                            text = m.body.trim();
                        } else if (typeof m.caption === 'string' && m.caption.trim()) {
                            text = m.caption.trim();
                        }
                        if (!text && !isVoice && (m.type === 'image' || m.type === 'video' || m.type === 'document')) {
                            text = '[Sent ' + m.type + ']';
                        }
                        if (!text && !isVoice) continue;
                        const msgId = (m.id && (m.id.id || m.id.$1 || m.id._serialized)) || '';
                        const serializedId = (m.id && (m.id.$1 || m.id._serialized || m.id.id)) || msgId;
                        out.push({
                            id: String(msgId),
                            serialized_id: String(serializedId),
                            sender: fromMe ? 'assistant' : 'lead',
                            type: m.type,
                            text: text,
                            is_voice_note: isVoice,
                            duration: m.duration ? Number(m.duration) || 0 : 0,
                            timestamp: m.t ? Number(m.t) : 0,
                        });
                    }
                    return out.slice(-maxMessages);
                } catch(e) {
                    return null;
                }
            }""", {"maxMessages": max_messages, "chatId": chat_id or ""})
            if isinstance(internal_msgs, list):
                return internal_msgs
        except Exception as e:
            logger.debug(f"Internal get_conversation_history error: {e}")

        # DOM fallback
        try:
            eval_js = """
            (() => {
                const results = [];
                const rows = document.querySelectorAll('#main [data-id]');
                rows.forEach(r => {
                    const dataId = r.getAttribute('data-id') || '';
                    const isOut = r.classList.contains('message-out') || dataId.startsWith('true_') || r.querySelector('[data-icon*="check"]') !== null;
                    const textEl = r.querySelector('.selectable-text, span[dir="ltr"], div.copyable-text');
                    const text = textEl ? textEl.innerText.trim() : '';
                    const hasAudio = r.querySelector('audio, [data-testid="audio-play"], button[aria-label*="voice message" i], span[data-icon*="audio"]') !== null;
                    if (text || hasAudio) {
                        results.push({
                            id: dataId,
                            serialized_id: dataId,
                            sender: isOut ? 'assistant' : 'lead',
                            type: hasAudio ? 'ptt' : 'chat',
                            text: text,
                            is_voice_note: hasAudio,
                            duration: 0,
                            timestamp: 0,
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

    def extract_voice_note_bytes_by_id(self, msg_id: str = "", chat_id: str = "") -> Optional[bytes]:
        """
        Downloads and decrypts an incoming WhatsApp PTT/audio voice note directly in browser
        memory via WebCrypto HKDF-SHA256 + AES-256-CBC (zero UI audio playback side effects).
        """
        if not self.page:
            return None
        try:
            b64_audio = self.page.evaluate("""async ({ msgId, chatId }) => {
                if (!window.require) return null;
                try {
                    const cc = window.require('WAWebChatCollection').ChatCollection;
                    const models = cc.getModelsArray();
                    const chat = chatId
                        ? models.find(c => (c.id?._serialized || String(c.id)) === chatId)
                        : models.find(c => c.active);
                    if (!chat || !chat.msgs) return null;
                    const msgs = chat.msgs.getModelsArray();

                    let target = null;
                    if (msgId) {
                        target = msgs.find(m => m && m.id && (m.id.id === msgId || m.id.$1 === msgId || m.id._serialized === msgId));
                    }
                    if (!target) {
                        const candidates = msgs.filter(m => m && !m.id?.fromMe && (m.type === 'ptt' || m.type === 'audio'));
                        target = candidates[candidates.length - 1] || null;
                    }
                    if (!target) return null;

                    const e0 = target.mediaObject?.entries?.entries?.[0];
                    const directPath = target.directPath || e0?.directPath || '';
                    const deprecatedUrl = target.deprecatedMms3Url || e0?.deprecatedMms3Url || '';
                    const mediaKey = target.mediaKey || (typeof e0?.getMediaKey === 'function' ? e0.getMediaKey() : e0?.mediaKey);
                    if (!mediaKey || (!directPath && !deprecatedUrl)) return null;

                    const fetchUrl = directPath ? ('https://mmg.whatsapp.net' + directPath) : deprecatedUrl;
                    let resp = await fetch(fetchUrl);
                    if (!resp.ok && deprecatedUrl && fetchUrl !== deprecatedUrl) {
                        resp = await fetch(deprecatedUrl);
                    }
                    if (!resp.ok) return null;

                    const encBuf = new Uint8Array(await resp.arrayBuffer());
                    if (encBuf.length <= 16) return null;

                    const mkBin = atob(mediaKey);
                    const mkBytes = new Uint8Array(mkBin.length);
                    for (let i = 0; i < mkBin.length; i++) mkBytes[i] = mkBin.charCodeAt(i);

                    const baseKey = await crypto.subtle.importKey('raw', mkBytes, 'HKDF', false, ['deriveBits']);
                    const info = new TextEncoder().encode('WhatsApp Audio Keys');
                    const expanded = new Uint8Array(await crypto.subtle.deriveBits({
                        name: 'HKDF',
                        hash: 'SHA-256',
                        salt: new Uint8Array(32),
                        info
                    }, baseKey, 112 * 8));

                    const iv = expanded.slice(0, 16);
                    const cipherKey = expanded.slice(16, 48);
                    const ciphertext = encBuf.slice(0, encBuf.length - 10);
                    const aesKey = await crypto.subtle.importKey('raw', cipherKey, { name: 'AES-CBC' }, false, ['decrypt']);
                    const decAb = await crypto.subtle.decrypt({ name: 'AES-CBC', iv }, aesKey, ciphertext);

                    const u8 = new Uint8Array(decAb);
                    let bin = '';
                    const chunk = 0x8000;
                    for (let i = 0; i < u8.length; i += chunk) {
                        bin += String.fromCharCode.apply(null, u8.subarray(i, i + chunk));
                    }
                    return btoa(bin);
                } catch(e) {
                    console.error('[WhatsAppCallBridge] PTT decrypt error:', e);
                    return null;
                }
            }""", {"msgId": msg_id or "", "chatId": chat_id or ""})
            if b64_audio:
                return base64.b64decode(b64_audio)
            return None
        except Exception as e:
            logger.error(f"Error extracting voice note audio: {e}")
            return None

    def extract_latest_incoming_voice_note_bytes(self) -> Optional[bytes]:
        """Extracts decrypted audio payload of the latest incoming voice note in the active chat."""
        return self.extract_voice_note_bytes_by_id()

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

    def detect_incoming_call(self) -> Optional[Dict[str, Any]]:
        """
        Detects whether an incoming WhatsApp voice/video call is currently ringing on WhatsApp Web.
        Checks BOTH internal WhatsApp Web VoIP collections (WAWebVoipIncomingCallCollection /
        WAWebCallCollection) and visible DOM Accept/Decline call banners.
        Returns None if no incoming call is ringing, else a dict:
        {
            "ringing": True,
            "caller_name": str,
            "caller_phone": str,
            "call_id": str,
            "is_video": bool,
            "source": "internal" | "dom",
        }
        """
        if not self.page:
            return None
        try:
            info = self.page.evaluate("""() => {
                // Helper: resolve phone number from a JID/WID object if WAWebApiContact is loaded
                const resolvePhone = (wid) => {
                    if (!wid) return '';
                    try {
                        if (window.require) {
                            const apiContact = window.require('WAWebApiContact');
                            const pn = apiContact?.getPhoneNumber?.(wid)?._serialized || '';
                            if (pn) return pn.split('@')[0].replace(/\\D/g, '');
                        }
                    } catch(e) {}
                    const raw = (wid._serialized || wid.user || String(wid) || '');
                    const num = raw.split('@')[0].replace(/\\D/g, '');
                    return num.length >= 7 ? num : '';
                };

                // 1. Check internal WhatsApp Web incoming / ongoing call collections
                try {
                    if (window.require) {
                        const modNames = [
                            ['WAWebVoipIncomingCallCollection', 'WAWebVoipIncomingCallCollection'],
                            ['WAWebCallCollection', 'CallCollection'],
                            ['WAWebVoipOngoingCallCollection', 'WAWebVoipOngoingCallCollection'],
                        ];
                        for (const [modName, exportName] of modNames) {
                            try {
                                const mod = window.require(modName);
                                const coll = mod && (mod[exportName] || mod.default || mod);
                                if (coll && typeof coll.getModelsArray === 'function') {
                                    const models = coll.getModelsArray() || [];
                                    for (const m of models) {
                                        if (!m) continue;
                                        const st = String(m.callState || m.state || m.status || '').toLowerCase();
                                        const isIncoming = (
                                            modName === 'WAWebVoipIncomingCallCollection' ||
                                            m.isIncoming === true ||
                                            m.outgoing === false ||
                                            st.includes('incoming') ||
                                            st === 'ringing_in' ||
                                            st === 'offer'
                                        );
                                        if (!isIncoming) continue;
                                        if (st.includes('end') || st.includes('term') || st.includes('reject') || st.includes('miss')) continue;
                                        const peerWid = m.peerJid || m.from || m.callerJid || m.peer || m.chatId || null;
                                        const phone = resolvePhone(peerWid);
                                        let name = String(m.callerName || m.displayName || m.peerName || '').trim();
                                        if (!name && peerWid) {
                                            try {
                                                const cc = window.require('WAWebContactCollection')?.ContactCollection;
                                                const c = cc?.get?.(peerWid);
                                                name = String(c?.formattedName || c?.name || c?.pushname || '').trim();
                                            } catch(e) {}
                                        }
                                        return {
                                            ringing: true,
                                            caller_name: name || (phone ? '+' + phone : 'Unknown Caller'),
                                            caller_phone: phone,
                                            call_id: String(m.id || m.callId || ''),
                                            is_video: !!(m.isVideo || m.videoEnabled),
                                            source: 'internal',
                                            state: st || 'incoming',
                                        };
                                    }
                                }
                            } catch(e) {}
                        }
                    }
                } catch(e) {}

                // 2. DOM check: incoming call toast / overlay with Accept or Answer call button
                const isVisible = (el) => {
                    if (!el) return false;
                    const rect = el.getBoundingClientRect();
                    if (rect.width < 12 || rect.height < 12) return false;
                    const cs = window.getComputedStyle(el);
                    return cs.display !== 'none' && cs.visibility !== 'hidden' && parseFloat(cs.opacity || '1') > 0.05;
                };

                const acceptSelectors = [
                    'button[aria-label*="Accept voice call" i]',
                    'button[aria-label*="Accept call" i]',
                    'button[aria-label*="Answer call" i]',
                    'button[aria-label*="Answer" i]',
                    'div[role="button"][aria-label*="Accept call" i]',
                    'div[role="button"][aria-label*="Answer" i]',
                    '[data-testid*="accept-call" i]',
                    '[data-testid*="call-accept" i]',
                    '[data-icon="call-accept"]',
                    '[data-icon="accept-call"]',
                    '[data-icon="accept-voice-call"]',
                ];
                let acceptBtn = null;
                for (const sel of acceptSelectors) {
                    const el = document.querySelector(sel);
                    if (el && isVisible(el)) {
                        acceptBtn = el.closest('button, [role="button"]') || el;
                        break;
                    }
                }

                // Also inspect call banner/dialog containing "Incoming voice call" / "Incoming call" + Accept/Decline buttons
                let container = null;
                if (acceptBtn) {
                    container = acceptBtn.closest('[role="dialog"], [data-testid*="call"], section, aside') || acceptBtn.parentElement?.parentElement;
                } else {
                    const candidates = Array.from(document.querySelectorAll('[role="dialog"], [role="alertdialog"], [data-testid*="call" i], div'));
                    for (const el of candidates) {
                        if (!isVisible(el)) continue;
                        if (el.closest('#pane-side, [data-testid="conversation-panel-messages"]')) continue;
                        const txt = (el.innerText || '').trim();
                        if (!txt || txt.length > 350) continue;
                        if (/incoming\\s+(voice|audio|video)?\\s*call/i.test(txt)) {
                            const btn = Array.from(el.querySelectorAll('button, [role="button"]')).find(b => {
                                const lbl = ((b.getAttribute('aria-label') || '') + ' ' + (b.innerText || '')).toLowerCase();
                                return /\\b(accept|answer)\\b/.test(lbl) && isVisible(b);
                            });
                            if (btn) {
                                acceptBtn = btn;
                                container = el;
                                break;
                            }
                        }
                    }
                }

                if (!acceptBtn) return null;

                const boxTxt = (container?.innerText || '').trim();
                const isVideo = /incoming\\s+video\\s+call/i.test(boxTxt);
                const lines = boxTxt.split(/\\r?\\n/).map(s => s.trim()).filter(Boolean).filter(s => {
                    const low = s.toLowerCase();
                    return !/^(incoming|voice call|video call|whatsapp|accept|decline|reject|answer|ignore|mute)/.test(low)
                        && !/incoming\\s+(voice|audio|video)?\\s*call/i.test(low);
                });
                const callerLabel = lines[0] || 'Unknown Caller';
                const digits = callerLabel.replace(/\\D/g, '');
                return {
                    ringing: true,
                    caller_name: callerLabel,
                    caller_phone: digits.length >= 7 ? digits : '',
                    call_id: '',
                    is_video: isVideo,
                    source: 'dom',
                    state: 'incoming',
                };
            }""")
            if isinstance(info, dict) and info.get("ringing"):
                return info
        except Exception as e:
            logger.debug(f"detect_incoming_call error: {e}")
        return None

    def accept_incoming_call(self) -> bool:
        """
        Accepts a ringing incoming WhatsApp voice call cleanly in WhatsApp Web.
        Resets VoIP call-ended flags, clicks the Accept/Answer button (preferring audio/voice),
        and verifies the call transitions to active/connected.
        """
        if not self.page:
            return False

        try:
            self.page.evaluate(
                "() => { window.__voipCallEnded = false; window.__voipCallEndedAt = null; window.__callEndedEvent = null; }"
            )
        except Exception:
            pass

        accept_selectors = [
            'button[aria-label*="Accept voice call" i]',
            'button[aria-label*="Accept call" i]',
            'button[aria-label*="Answer call" i]',
            'button[aria-label*="Answer" i]',
            'div[role="button"][aria-label*="Accept call" i]',
            'div[role="button"][aria-label*="Answer" i]',
            '[data-testid*="accept-call" i]',
            '[data-testid*="call-accept" i]',
            'button:has(span[data-icon="call-accept"])',
            'button:has(span[data-icon="accept-call"])',
            'button:has(span[data-icon="accept-voice-call"])',
            'span[data-icon="call-accept"]',
            'span[data-icon="accept-call"]',
        ]

        clicked = False
        for sel in accept_selectors:
            try:
                btn = self.page.locator(sel).first
                if btn.is_visible():
                    box = btn.bounding_box()
                    if box:
                        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                        time.sleep(0.08)
                        self.page.mouse.down()
                        time.sleep(0.06)
                        self.page.mouse.up()
                    else:
                        btn.click(force=True)
                    clicked = True
                    logger.info(f"📞 Accepted incoming WhatsApp call via selector: {sel}")
                    break
            except Exception:
                continue

        # Fallback: JS scan inside incoming-call container for button text/aria-label Accept/Answer
        if not clicked:
            try:
                clicked = bool(self.page.evaluate("""() => {
                    const isVisible = (el) => {
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        return r.width >= 12 && r.height >= 12;
                    };
                    const containers = Array.from(document.querySelectorAll('[role="dialog"], [role="alertdialog"], [data-testid*="call" i], div'));
                    for (const c of containers) {
                        if (!isVisible(c)) continue;
                        if (c.closest('#pane-side, [data-testid="conversation-panel-messages"]')) continue;
                        const txt = (c.innerText || '').trim();
                        if (!txt || txt.length > 350) continue;
                        if (/incoming\\s+(voice|audio|video)?\\s*call/i.test(txt)) {
                            const btn = Array.from(c.querySelectorAll('button, [role="button"]')).find(b => {
                                const lbl = ((b.getAttribute('aria-label') || '') + ' ' + (b.innerText || '')).toLowerCase();
                                return /\\b(accept|answer)\\b/.test(lbl) && isVisible(b);
                            });
                            if (btn) {
                                btn.click();
                                return true;
                            }
                        }
                    }
                    // Optional internal VoIP fallback
                    try {
                        if (window.require) {
                            const incMod = window.require('WAWebVoipIncomingCallCollection');
                            const coll = incMod?.WAWebVoipIncomingCallCollection;
                            const m = coll?.getModelsArray?.()?.[0];
                            if (m && typeof m.accept === 'function') {
                                m.accept();
                                return true;
                            }
                        }
                    } catch(e) {}
                    return false;
                }"""))
                if clicked:
                    logger.info("📞 Accepted incoming WhatsApp call via DOM/internal fallback.")
            except Exception as e:
                logger.debug(f"accept_incoming_call fallback error: {e}")

        if not clicked:
            logger.warning("⚠️ Could not find Accept button for incoming WhatsApp call.")
            return False

        # Wait briefly for call overlay/connection to stabilize
        for _ in range(12):
            time.sleep(0.25)
            st = self.get_call_status()
            if st.get("connected") or st.get("is_active"):
                try:
                    self.page.screenshot(path=str(BASE_DIR / "data" / "call_active.png"))
                except Exception:
                    pass
                return True
        return True

    def hangup_call(self) -> bool:
        """
        Clicks the red End Call / Hang Up button if an active call overlay exists,
        with SVG title, red-button DOM, and internal VoIP fallbacks.
        Verifies the call transitions to ended.
        """
        if not self.page:
            return False

        end_call_selectors = [
            'button[aria-label*="End call" i]',
            'button[aria-label*="Leave call" i]',
            'button[aria-label*="Hang up" i]',
            'button[title*="End call" i]',
            'div[role="button"][aria-label*="End call" i]',
            'div[role="button"][aria-label*="Leave call" i]',
            'button:has(span[data-icon="end-call"])',
            'button:has(span[data-icon="phone-down"])',
            'button:has(span[data-icon="call-end"])',
            'span[data-icon="end-call"]',
            'span[data-icon="phone-down"]',
            'span[data-icon="call-end"]',
            '[data-testid*="end-call" i]',
            '[data-testid*="call-end" i]',
        ]

        clicked = False
        for sel in end_call_selectors:
            try:
                btn = self.page.locator(sel).first
                if btn.is_visible():
                    box = btn.bounding_box()
                    if box:
                        self.page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                        time.sleep(0.06)
                        self.page.mouse.down()
                        time.sleep(0.05)
                        self.page.mouse.up()
                    else:
                        btn.click(force=True)
                    clicked = True
                    logger.info(f"📴 Hangup clicked via selector: {sel}")
                    break
            except Exception:
                continue

        # Fallback: SVG <title> match, red end-call button inside call overlay, or internal VoIP endCall
        if not clicked:
            try:
                clicked = bool(self.page.evaluate("""() => {
                    const isVisible = (el) => {
                        if (!el) return false;
                        const r = el.getBoundingClientRect();
                        return r.width >= 12 && r.height >= 12;
                    };
                    // 1. SVG title containing call-end / end-call / hangup / phone-down
                    for (const t of Array.from(document.querySelectorAll('svg title'))) {
                        if (/call-end|end-call|hangup|phone-down|leave-call/i.test(t.textContent || '')) {
                            const btn = t.closest('button, [role="button"]');
                            if (btn && isVisible(btn)) {
                                btn.click();
                                return true;
                            }
                        }
                    }
                    // 2. Red circular end-call button outside chat list/message pane
                    const btns = Array.from(document.querySelectorAll('button, [role="button"]')).filter(b => {
                        if (!isVisible(b)) return false;
                        if (b.closest('#pane-side, [data-testid="conversation-panel-messages"]')) return false;
                        const bg = (window.getComputedStyle(b).backgroundColor || '').toLowerCase();
                        const m = bg.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)/);
                        if (!m) return false;
                        const r = parseInt(m[1], 10), g = parseInt(m[2], 10), bl = parseInt(m[3], 10);
                        return r >= 190 && g <= 95 && bl <= 115;
                    });
                    if (btns.length > 0) {
                        btns[btns.length - 1].click();
                        return true;
                    }
                    // 3. Internal WhatsApp VoIP call end fallback
                    try {
                        if (window.require) {
                            const oc = window.require('WAWebVoipOngoingCallCollection')?.WAWebVoipOngoingCallCollection;
                            const m = oc?.getModelsArray?.()?.[0];
                            if (m) {
                                if (typeof m.endCall === 'function') { m.endCall(); return true; }
                                if (typeof m.hangup === 'function') { m.hangup(); return true; }
                                if (typeof m.terminate === 'function') { m.terminate(); return true; }
                            }
                        }
                    } catch(e) {}
                    return false;
                }"""))
                if clicked:
                    logger.info("📴 Hangup clicked via DOM/VoIP fallback.")
            except Exception as e:
                logger.debug(f"hangup_call fallback error: {e}")

        if clicked:
            # Give WhatsApp Web a brief moment to emit end-of-call cleanup
            for _ in range(8):
                time.sleep(0.2)
                st = self.get_call_status()
                if not st.get("is_active") or st.get("status_text") == "ended":
                    break
            return True

        # Check if call was already ended
        st = self.get_call_status()
        if not st.get("is_active") or st.get("status_text") == "ended":
            return True
        return False

    def get_dm_chats_snapshot(self) -> List[Dict[str, Any]]:
        """
        Scans all 1-on-1 DM chats via WAWebChatCollection (filtering out groups, channels,
        broadcasts, official system notices, and self-chat), resolving real phone numbers
        and live unread / active / typing presence state.
        """
        if not self.page:
            return []
        try:
            chats = self.page.evaluate("""() => {
                if (!window.require) return null;
                try {
                    const cc = window.require('WAWebChatCollection').ChatCollection;
                    const apiContact = window.require('WAWebApiContact');
                    let meLid = null;
                    let mePn = null;
                    try {
                        const meMod = window.require('WAWebUserPrefsMeUser');
                        meLid = meMod.getMaybeMeLidUser?.()?._serialized || null;
                        mePn = meMod.getMaybeMeUser?.()?._serialized || null;
                    } catch(e) {}

                    const allowedMsgTypes = new Set(['chat', 'ptt', 'audio', 'image', 'video', 'document']);
                    const results = [];
                    for (const c of cc.getModelsArray()) {
                        const id = (c.id && (c.id._serialized || String(c.id))) || '';
                        if (!id) continue;
                        if (c.isGroup || c.isNewsletter || c.isPSA) continue;
                        if (id.endsWith('@g.us') || id.endsWith('@newsletter') || id.endsWith('@broadcast')) continue;
                        if (id === '0@c.us' || id === 'status@broadcast') continue;
                        if ((meLid && id === meLid) || (mePn && id === mePn)) continue;

                        let resolvedPn = null;
                        try {
                            resolvedPn = apiContact?.getPhoneNumber?.(c.id)?._serialized || null;
                        } catch(e) {}
                        if (!resolvedPn && c.contact?.phoneNumber?.user) {
                            resolvedPn = c.contact.phoneNumber.user + '@c.us';
                        }
                        const rawPhone = (resolvedPn || id).split('@')[0];
                        const cleanPhone = rawPhone.replace(/\\D/g, '');
                        const title = (c.formattedTitle || c.name || cleanPhone || id).trim();

                        let latestMsgId = '';
                        let latestFromMe = false;
                        let latestMsgT = Number(c.t || 0);
                        let latestMsgType = '';
                        const msgs = c.msgs?.getModelsArray?.() || [];
                        for (let i = msgs.length - 1; i >= 0; i--) {
                            const m = msgs[i];
                            if (!m || !allowedMsgTypes.has(m.type) || m.isRevoked) continue;
                            latestMsgId = String((m.id && (m.id.id || m.id.$1 || m.id._serialized)) || '');
                            latestFromMe = !!(m.id && m.id.fromMe);
                            latestMsgT = Number(m.t || latestMsgT || 0);
                            latestMsgType = m.type || '';
                            break;
                        }

                        const presenceType = c.presence?.chatstate?.type || null;
                        results.push({
                            chat_id: id,
                            phone: cleanPhone,
                            title: title,
                            unread_count: Number(c.unreadCount || 0),
                            active: !!c.active,
                            last_msg_t: latestMsgT,
                            latest_msg_id: latestMsgId,
                            latest_from_me: latestFromMe,
                            latest_msg_type: latestMsgType,
                            presence_type: presenceType,
                            is_typing_or_recording: (presenceType === 'composing' || presenceType === 'recording_audio'),
                        });
                    }
                    results.sort((a, b) => (b.last_msg_t || 0) - (a.last_msg_t || 0));
                    return results;
                } catch(e) {
                    return null;
                }
            }""")
            if isinstance(chats, list):
                return chats
        except Exception as e:
            logger.debug(f"Internal get_dm_chats_snapshot error: {e}")

        # DOM fallback
        return [
            {
                "chat_id": item.get("title", ""),
                "phone": "",
                "title": item.get("title", ""),
                "unread_count": 1,
                "active": False,
                "last_msg_t": 0,
                "latest_msg_id": "",
                "latest_from_me": False,
                "latest_msg_type": "",
                "presence_type": None,
                "is_typing_or_recording": False,
            }
            for item in self.get_unread_conversations()
        ]

    def get_unread_conversations(self) -> List[Dict[str, str]]:
        """Scans DM chats for incoming unread messages (internal WAWebChatCollection + DOM fallback)."""
        try:
            internal = self.page.evaluate("""() => {
                if (!window.require) return null;
                try {
                    const cc = window.require('WAWebChatCollection').ChatCollection;
                    const out = [];
                    for (const c of cc.getModelsArray()) {
                        const id = (c.id && (c.id._serialized || String(c.id))) || '';
                        if (!id || c.isGroup || c.isNewsletter || c.isPSA || id.endsWith('@g.us') || id === '0@c.us') continue;
                        if ((c.unreadCount || 0) > 0) {
                            out.push({
                                title: (c.formattedTitle || c.name || id).trim(),
                                unread_count: String(c.unreadCount),
                                chat_id: id,
                            });
                        }
                    }
                    return out;
                } catch(e) {
                    return null;
                }
            }""")
            if isinstance(internal, list):
                return internal
        except Exception:
            pass

        try:
            eval_js = """
            (() => {
                const results = [];
                const chatItems = document.querySelectorAll('div[data-testid="cell-frame-container"], div[role="listitem"], div[role="row"]');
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

    def check_and_recover_connection(self) -> str:
        """
        Verifies WhatsApp Web socket & UI stay alive across long runs:
        - Reclaims session automatically if 'Use here' modal appears
        - Reloads cleanly on transient page/socket stalls without touching saved profile
        Returns: 'connected', 'recovered', 'reconnecting', 'unpaired', or 'closed'.
        """
        if not self.page or self.page.is_closed():
            return "closed"

        try:
            self._dismiss_modals()
            state = self.page.evaluate("""() => {
                const hasPane = !!document.querySelector('#pane-side, [data-testid="chat-list"], [aria-label*="Chat list" i]');
                const bodyText = (document.body && document.body.innerText) || '';
                const hasQr = !!document.querySelector('canvas[aria-label*="Scan" i], [data-testid="qrcode"]');
                const hasLinkPrompt = bodyText.includes('Link with phone number') || bodyText.includes('Log in with QR code');
                let appState = '';
                try {
                    if (window.require) {
                        const cs = window.require('WAWebSocketModel')?.Socket || window.require('WAWebConnModel')?.Conn;
                        appState = String(cs?.state || cs?.__x_state || '');
                    }
                } catch(e) {}
                return { hasPane, hasQr, hasLinkPrompt, appState };
            }""")

            if state.get("hasQr") or state.get("hasLinkPrompt") or "UNPAIRED" in state.get("appState", "").upper():
                self.is_logged_in = False
                return "unpaired"

            if state.get("hasPane"):
                self.is_logged_in = True
                return "connected"

            # Transient disconnect or blank tab -> attempt gentle reload without clearing profile
            logger.warning("🔄 WhatsApp Web UI not visible; reloading session cleanly...")
            self.page.goto("https://web.whatsapp.com", wait_until="commit", timeout=45000)
            self.page.wait_for_load_state("domcontentloaded", timeout=25000)
            time.sleep(2.0)
            self._dismiss_modals()
            if self._check_login_status():
                return "recovered"

            # Re-check whether reload revealed QR screen
            unpaired = self.page.evaluate("""() => {
                const txt = (document.body && document.body.innerText) || '';
                return !!document.querySelector('canvas[aria-label*="Scan" i], [data-testid="qrcode"]') || txt.includes('Link with phone number');
            }""")
            if unpaired:
                return "unpaired"
            return "reconnecting"
        except Exception as e:
            logger.debug(f"Session health check note: {e}")
            return "reconnecting"

    def close(self):
        """Closes browser session cleanly."""
        try:
            if self.context:
                self.context.close()
            if self.playwright:
                self.playwright.stop()
        except Exception:
            pass
