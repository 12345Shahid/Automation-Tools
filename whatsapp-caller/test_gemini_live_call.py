#!/usr/bin/env python3
"""
Multi-Layer Verification Suite for the Gemini Live Full-Duplex Voice Bridge
(test_gemini_live_call.py)

Safely tests:
  Layer 1: Unit & telemetry checks (prompt + memory context, WAV wrapping, dBFS metrics, routing)
  Layer 2: Live Gemini Live WebSocket audio-to-audio streaming (gemini-4-live) using real
           recorded human speech WAVs (no WhatsApp call placed, no browser profile touched)
  Layer 3: Live ephemeral Playwright Chromium Web Audio graph test (getUserMedia hook, 24kHz
           gapless playback, barge-in queue clearing, 48k->16k downsampling, and echo gate)
"""

import array
import asyncio
import base64
import math
import os
import sys
import time
import wave
from pathlib import Path
from unittest.mock import patch

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from playwright.sync_api import sync_playwright

from src.gemini_live_bridge import (
    DEFAULT_LIVE_MODELS,
    GeminiLiveVoiceSession,
    analyze_pcm16_metrics,
    build_sarah_voice_system_prompt,
    detect_farewell_completion,
    wrap_pcm16_wav,
)
from src.whatsapp_browser import WEB_AUDIO_BRIDGE_SCRIPT, WhatsAppBrowser
import whatsapp_reactivation_agent


def _read_wav_pcm16(path: Path):
    with wave.open(str(path), "rb") as wf:
        sr = wf.getframerate()
        ch = wf.getnchannels()
        sw = wf.getsampwidth()
        frames = wf.readframes(wf.getnframes())
    assert sw == 2 and ch == 1, f"Expected 16-bit mono WAV, got ch={ch}, sw={sw}"
    return frames, sr


def test_layer1_unit_and_routing():
    prompt = build_sarah_voice_system_prompt("Business: Precision Dental Clinic | Audit: slow load")
    assert "Precision Dental Clinic" in prompt
    assert "Google Maps" in prompt and "ChatGPT" in prompt
    assert "Zoom or Google Meet" in prompt
    assert "no_website" in prompt or "WITHOUT a website" in prompt
    assert DEFAULT_LIVE_MODELS[0] == "gemini-4-live"

    # Verify synthetic 440Hz sine WAV telemetry
    sr = 16000
    pcm = array.array("h", [int(0.4 * 32767 * math.sin(2 * math.pi * 440 * i / sr)) for i in range(sr // 2)]).tobytes()
    wav_bytes = wrap_pcm16_wav(pcm, sr)
    assert wav_bytes[:4] == b"RIFF"
    m = analyze_pcm16_metrics(pcm, sr)
    assert abs(m["dur_sec"] - 0.5) < 0.02
    assert -15.0 < m["rms_dbfs"] < -5.0

    # Verify routing logic in run_direct_call without placing calls
    with patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"}), \
         patch.object(whatsapp_reactivation_agent, "run_gemini_live_call") as mock_live, \
         patch.object(whatsapp_reactivation_agent, "_run_legacy_direct_call") as mock_legacy:
        whatsapp_reactivation_agent.run_direct_call("8801917427815")
        assert mock_live.call_count == 1
        assert mock_legacy.call_count == 0

        whatsapp_reactivation_agent.run_direct_call("8801917427815", force_legacy=True)
        assert mock_legacy.call_count == 1

    # Verify inbound vs outbound prompts & end_call tool declaration
    in_prompt = build_sarah_voice_system_prompt("", call_direction="inbound", caller_name="Dr. Ahmed")
    assert "INCOMING WhatsApp phone call" in in_prompt and "Dr. Ahmed" in in_prompt and "end_call" in in_prompt
    tmp_sess = GeminiLiveVoiceSession(api_key="dummy", call_direction="inbound", enable_end_call_tool=True)
    cfg = tmp_sess._build_live_config(include_tools=True)
    assert getattr(cfg, "tools", None), "Expected end_call tool in LiveConnectConfig"
    decl_names = [d.name for t in cfg.tools for d in (t.function_declarations or [])]
    assert "end_call" in decl_names, f"end_call tool missing: {decl_names}"

    # Verify farewell completion safety net (positive & negative cases)
    assert detect_farewell_completion([
        {"sender": "lead", "text": "Okay, goodbye."},
        {"sender": "assistant", "text": "Goodbye, have a great day ahead!"},
    ]) == "mutual_farewell"
    assert detect_farewell_completion([
        {"sender": "lead", "text": "Okay, Google Meet."},
        {"sender": "assistant", "text": "Awesome, talk to you tomorrow!"},
    ]) == "assistant_farewell"
    assert detect_farewell_completion([
        {"sender": "lead", "text": "Allah Hafiz"},
        {"sender": "assistant", "text": "Allah Hafiz, take care!"},
    ]) == "mutual_farewell"
    assert detect_farewell_completion([
        {"sender": "lead", "text": "Thanks"},
        {"sender": "assistant", "text": "Awesome, goodbye! Wait — did you want Zoom or Google Meet?"},
    ]) is None, "Must NOT auto-hang-up if Sarah's turn ends with a question"
    assert detect_farewell_completion([
        {"sender": "lead", "text": "Tell me more about your SEO service."},
        {"sender": "assistant", "text": "We optimize your Google Maps profile and website speed for free."},
    ]) is None

    # Verify incoming call pickup routing in WhatsAppInboundSession.poll_once
    class _FakeRingingBrowser:
        def __init__(self):
            self.accepted = False
            self.snapshot_called = False
        def detect_incoming_call(self):
            return {
                "ringing": True,
                "caller_name": "Best Dentist Clinic",
                "caller_phone": "971543843669",
                "call_id": "call_123",
                "is_video": False,
                "source": "dom",
            }
        def accept_incoming_call(self):
            self.accepted = True
            return True
        def get_dm_chats_snapshot(self):
            self.snapshot_called = True
            return []

    fake_b = _FakeRingingBrowser()
    inbound_sess = whatsapp_reactivation_agent.WhatsAppInboundSession(allow_incoming_calls=True)
    with patch.dict(os.environ, {"GEMINI_API_KEY": "test_key"}), \
         patch.object(whatsapp_reactivation_agent, "run_gemini_live_call_on_browser") as mock_in_call:
        handled = inbound_sess.poll_once(fake_b)
        assert handled == 1 and fake_b.accepted is True
        assert fake_b.snapshot_called is False, "Should prioritize answering ringing call before polling DMs"
        assert mock_in_call.call_count == 1
        kw = mock_in_call.call_args.kwargs
        assert kw["call_direction"] == "inbound" and kw["already_connected"] is True and kw["phone"] == "971543843669"

    # Verify autonomous hang-up execution after goodbye audio drains in run_gemini_live_call_on_browser
    class _FakePage:
        def is_closed(self): return False
        def wait_for_timeout(self, ms): time.sleep(ms / 1000.0)

    class _FakeCallBrowser:
        def __init__(self):
            self.page = _FakePage()
            self.on_live_pcm_callback = None
            self.hung_up = False
            self.live_mode = False
            self.connected = False
            self.enqueued = 0
        def set_live_stream_mode(self, enabled): self.live_mode = enabled
        def set_call_connected(self, connected, protect_greeting_ms=0): self.connected = connected
        def clear_ai_stream_queue(self): pass
        def enqueue_ai_pcm24k(self, b64): self.enqueued += 1
        def get_call_status(self):
            return {"is_active": not self.hung_up, "connected": not self.hung_up, "timer": "0:03", "status_text": "ended" if self.hung_up else "connected"}
        def get_bridge_telemetry(self):
            return {"scheduledQueueLen": 0, "aiSpeakingUntil": 0}
        def get_latest_voip_internal_logs(self, since_ms): return {}
        def hangup_call(self):
            self.hung_up = True
            return True

    class _FakeLiveSession:
        def __init__(self, **kwargs):
            self.on_hangup_requested = kwargs.get("on_hangup_requested")
            self.on_audio_chunk = kwargs.get("on_audio_chunk")
            self.active_model = "gemini-4-live"
            self.setup_ms = 123
            self.error = None
            self.hangup_source = "tool_call"
            self.last_activity_ts = time.time()
        def start(self, timeout_sec=15.0): return True
        def send_caller_pcm16(self, pcm): pass
        def trigger_greeting(self):
            if self.on_audio_chunk:
                self.on_audio_chunk(base64.b64encode(b"\x00\x01" * 100).decode("ascii"))
            if self.on_hangup_requested:
                self.on_hangup_requested("meeting_booked")
        def stop(self, **kwargs):
            return {
                "model": "gemini-4-live", "setup_ms": 123, "first_greeting_ms": 200,
                "chunks_sent": 0, "chunks_received": 1, "interruptions": 0,
                "hangup_requested": True, "hangup_reason": "meeting_booked", "hangup_source": "tool_call",
                "transcript_turns": [{"sender": "assistant", "text": "Talk tomorrow, goodbye!"}],
                "caller_audio_metrics": {"dur_sec": 2.0}, "sarah_audio_metrics": {"dur_sec": 1.5}, "wav_files": {},
            }

    fake_call_b = _FakeCallBrowser()
    with patch("src.gemini_live_bridge.GeminiLiveVoiceSession", _FakeLiveSession):
        call_res = whatsapp_reactivation_agent.run_gemini_live_call_on_browser(
            fake_call_b,
            "971543843669",
            call_direction="inbound",
            caller_name="Best Dentist Clinic",
            already_connected=True,
            max_duration_sec=10.0,
        )
    assert fake_call_b.hung_up is True, "Expected Sarah to autonomously click hangup_call()"
    assert call_res["ai_hung_up"] is True and call_res["end_reason"] == "ai_hangup:meeting_booked"
    assert fake_call_b.enqueued == 1

    print("  ✔ Layer 1: Unit, farewell detection, incoming pickup routing & auto-hangup loop passed")


def test_layer2_live_gemini_audio_streaming():
    caller_wav_2 = BASE_DIR / "data" / "call_recordings" / "call_20261125_131449_caller_2.wav"
    caller_wav_4 = BASE_DIR / "data" / "call_recordings" / "call_20261125_131449_caller_4.wav"
    assert caller_wav_2.exists() and caller_wav_4.exists(), "Recorded caller WAVs missing for streaming test"

    pcm_2, sr_2 = _read_wav_pcm16(caller_wav_2)
    pcm_4, sr_4 = _read_wav_pcm16(caller_wav_4)
    assert sr_2 == 16000 and sr_4 == 16000

    received_chunks = []
    transcript_events = []

    def on_audio(b64_chunk):
        received_chunks.append(base64.b64decode(b64_chunk))

    def on_tr(who, txt):
        transcript_events.append((who, txt))

    session = GeminiLiveVoiceSession(
        model="gemini-4-live",
        voice_name="Aoede",
        memory_context="Business: Al Barsha Dental Clinic | Segment: has_website | Audit: Missing schema markup and slow load",
        on_audio_chunk=on_audio,
        on_transcript=on_tr,
    )
    ok = session.start(timeout_sec=15.0)
    assert ok and session.connected, f"Gemini Live failed to connect: {session.error}"
    print(f"    • Connected to {session.active_model} in {session.setup_ms}ms")

    try:
        # Turn 1: Trigger greeting on call answer
        t0 = time.time()
        session.trigger_greeting()
        deadline = time.time() + 10.0
        while time.time() < deadline:
            if received_chunks and (time.time() - t0 > 3.0 or len(session.transcript_turns) >= 1):
                # Wait briefly for remaining Turn 1 chunks to settle
                prev_len = len(received_chunks)
                time.sleep(0.8)
                if len(received_chunks) == prev_len:
                    break
            time.sleep(0.1)

        turn1_chunks = len(received_chunks)
        assert turn1_chunks > 0, "Expected audio chunks for Turn 1 greeting"
        print(f"    • Turn 1 greeting streamed: {turn1_chunks} chunks | first_greeting={session.first_greeting_ms}ms")

        # Turn 2: Stream real recorded caller utterance ("Well, tell me about your service.") in 85ms 16kHz PCM chunks
        chunk_bytes = 2720  # 85ms @ 16kHz Int16 mono
        t_stream_start = time.time()
        for off in range(0, len(pcm_2), chunk_bytes):
            session.send_caller_pcm16(pcm_2[off:off + chunk_bytes])
            time.sleep(0.05)
        # Send 1.4s of trailing silence so Gemini VAD detects end-of-utterance cleanly
        zero_chunk = b"\x00" * chunk_bytes
        for _ in range(16):
            session.send_caller_pcm16(zero_chunk)
            time.sleep(0.05)

        t_wait2 = time.time() + 12.0
        turn2_first_ms = None
        while time.time() < t_wait2:
            if len(received_chunks) > turn1_chunks:
                if turn2_first_ms is None:
                    turn2_first_ms = round((time.time() - t_stream_start) * 1000)
                prev_n = len(received_chunks)
                time.sleep(0.9)
                if len(received_chunks) == prev_n:
                    break
            time.sleep(0.1)

        turn2_delta = len(received_chunks) - turn1_chunks
        assert turn2_delta > 0, "Expected Gemini Live audio response after streaming caller_2.wav"
        print(f"    • Turn 2 voice response streamed: +{turn2_delta} chunks (after real human WAV)")

        # Turn 3: Multi-turn follow-up ("Tell me about your service, please.")
        turn2_total = len(received_chunks)
        for off in range(0, len(pcm_4), chunk_bytes):
            session.send_caller_pcm16(pcm_4[off:off + chunk_bytes])
            time.sleep(0.05)
        for _ in range(16):
            session.send_caller_pcm16(zero_chunk)
            time.sleep(0.05)

        t_wait3 = time.time() + 12.0
        while time.time() < t_wait3:
            if len(received_chunks) > turn2_total:
                prev_n = len(received_chunks)
                time.sleep(0.9)
                if len(received_chunks) == prev_n:
                    break
            time.sleep(0.1)

        turn3_delta = len(received_chunks) - turn2_total
        assert turn3_delta > 0, "Expected Gemini Live Turn 3 audio response after multi-turn session.receive() loop"
        print(f"    • Turn 3 voice response streamed: +{turn3_delta} chunks (multi-turn receive loop confirmed)")

        # Turn 4: Verify autonomous hang-up (end_call tool OR farewell safety net) when caller wraps up & says goodbye
        turn3_total = len(received_chunks)
        session.trigger_greeting(
            "The caller just said: 'Okay, Google Meet tomorrow at 10am works perfectly, thank you, goodbye!' "
            "Say ONE brief warm goodbye and call the end_call tool right away."
        )
        t_wait4 = time.time() + 12.0
        while time.time() < t_wait4:
            if session.hangup_requested and len(received_chunks) > turn3_total:
                time.sleep(0.7)
                break
            time.sleep(0.1)
        assert session.hangup_requested, "Expected Gemini Live to trigger autonomous hang-up on closing goodbye"
        print(f"    • Turn 4 autonomous hang-up triggered via {session.hangup_source} (reason={session.hangup_reason})")
    finally:
        summary = session.stop(save_recordings=True, file_prefix="test_live")

    sarah_metrics = summary["sarah_audio_metrics"]
    caller_metrics = summary["caller_audio_metrics"]
    assert sarah_metrics["dur_sec"] > 2.0
    assert sarah_metrics["rms_dbfs"] > -35.0, f"Sarah output audio too quiet: {sarah_metrics}"
    assert Path(summary["wav_files"]["sarah"]).exists()
    assert Path(summary["wav_files"]["caller"]).exists()

    print(
        f"  ✔ Layer 2: Live {summary['model']} 3-turn streaming passed | "
        f"sarah_dur={sarah_metrics['dur_sec']}s (RMS {sarah_metrics['rms_dbfs']} dBFS) | "
        f"transcripts={len(summary['transcript_turns'])}"
    )
    for t in summary["transcript_turns"]:
        print(f"    [{t['sender']}] {t['text']}")
    return base64.b64encode(received_chunks[0]).decode("ascii")


def test_layer3_ephemeral_playwright_audio_bridge(sample_24k_pcm_b64: str):
    """Tests Web Audio capture, 24kHz gapless playback, barge-in queue clearing, and echo gate in real Chromium."""
    captured_pcm_chunks = []

    def on_pcm_from_browser(b64_str: str):
        captured_pcm_chunks.append(base64.b64decode(b64_str))

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=True,
            args=[
                "--autoplay-policy=no-user-gesture-required",
                "--use-fake-ui-for-media-stream",
                "--use-fake-device-for-media-stream",
            ],
        )
        try:
            ctx = browser.new_context(permissions=["microphone"])
            ctx.add_init_script(WEB_AUDIO_BRIDGE_SCRIPT)
            page = ctx.new_page()
            page.expose_function("pythonBridgeLivePcmChunk", on_pcm_from_browser)
            # Route localhost HTML so Chromium grants a real secure context for navigator.mediaDevices
            page.route(
                "http://localhost/sandbox.html",
                lambda route: route.fulfill(
                    status=200,
                    content_type="text/html",
                    body="<html><body><h3>Audio Bridge Sandbox</h3></body></html>",
                ),
            )
            page.goto("http://localhost/sandbox.html")

            # 3a. Verify getUserMedia hook returns AI MediaStreamDestination
            gum_info = page.evaluate("""async () => {
                const s = await navigator.mediaDevices.getUserMedia({ audio: true });
                const tracks = s.getAudioTracks();
                return {
                    isAiBridge: !!s.__isAiBridgeStream,
                    trackCount: tracks.length,
                    readyState: tracks[0] ? tracks[0].readyState : ''
                };
            }""")
            assert gum_info["isAiBridge"] is True and gum_info["trackCount"] == 1 and gum_info["readyState"] == "live"

            # 3b. Verify 24kHz PCM playback queue + instant barge-in clearing
            play_res = page.evaluate("(b64) => window.__enqueueAiPcm24k(b64)", sample_24k_pcm_b64)
            assert play_res.get("ok") is True and play_res.get("samples", 0) > 0
            state_playing = page.evaluate("() => ({ played: window.__aiChunksPlayed, speakingUntil: window.__aiSpeakingUntil, qlen: window.__aiScheduledSources.length })")
            assert state_playing["played"] >= 1 and state_playing["speakingUntil"] > 0 and state_playing["qlen"] >= 1

            page.evaluate("() => window.__clearAiStreamQueue()")
            state_cleared = page.evaluate("() => ({ speakingUntil: window.__aiSpeakingUntil, qlen: window.__aiScheduledSources.length })")
            assert state_cleared["speakingUntil"] == 0 and state_cleared["qlen"] == 0

            # 3c. Verify ScriptProcessor 48kHz->16kHz downsampler + echo gate + barge-in pass-through
            page.evaluate("""() => {
                const ac = new AudioContext();
                if (ac.state === 'suspended') ac.resume();
                const osc = ac.createOscillator();
                osc.frequency.value = 440;
                const gain = ac.createGain();
                gain.gain.value = 0.006; // Very quiet bleed while Sarah speaks (below 0.035 RMS gate)
                osc.connect(gain);
                window.__testAc = ac;
                window.__testGain = gain;
                window.__setupAudioNodeVad(gain, ac, 'test-worklet');
                window.__setLiveStreamMode(true);
                window.__setCallState(true, 0);
                window.__aiSpeakingUntil = Date.now() + 8000;
                osc.start();
            }""")
            page.wait_for_timeout(450)
            gated_stats = page.evaluate("() => ({ gated: window.__liveChunksGated, sent: window.__liveChunksSent })")
            assert gated_stats["gated"] >= 1, f"Expected acoustic echo gate to catch quiet audio while AI speaking, got {gated_stats}"

            # Now simulate strong caller speech (0.45 gain) interrupting AI -> must pass through & clear quiet gate
            captured_pcm_chunks.clear()
            page.evaluate("() => { window.__testGain.gain.value = 0.45; window.__aiSpeakingUntil = 0; }")
            page.wait_for_timeout(450)
            sent_stats = page.evaluate("() => ({ gated: window.__liveChunksGated, sent: window.__liveChunksSent })")
            assert sent_stats["sent"] >= 1 and len(captured_pcm_chunks) >= 1, f"Expected live PCM chunks in Python, got {sent_stats}"

            all_pcm = b"".join(captured_pcm_chunks)
            cap_metrics = analyze_pcm16_metrics(all_pcm, 16000)
            assert cap_metrics["rms_dbfs"] > -25.0, f"Captured 16kHz PCM audio unexpectedly silent: {cap_metrics}"

            page.evaluate("() => { try { window.__testAc.close(); } catch(e) {} }")

            # 3d. Verify WhatsAppBrowser incoming-call detection, Accept click, active status & Hang-up click in real DOM
            page.evaluate("""() => {
                const wrap = document.createElement('div');
                wrap.id = 'mock-wa-call-root';
                wrap.innerHTML = `
                    <div role="dialog" data-testid="incoming-call-banner" style="padding:16px;width:300px;background:#111;color:#fff;">
                        <div>Incoming voice call</div>
                        <div>+971 54 384 3669</div>
                        <button id="btn-accept-call" aria-label="Accept voice call" style="width:48px;height:48px;background:#00a884;color:#fff;">Accept</button>
                        <button id="btn-decline-call" aria-label="Decline call" style="width:48px;height:48px;background:#ea0038;color:#fff;">Decline</button>
                    </div>
                `;
                document.body.appendChild(wrap);
                document.getElementById('btn-accept-call').addEventListener('click', () => {
                    wrap.innerHTML = `
                        <div data-testid="call-overlay" style="padding:16px;width:300px;height:80px;background:#111;color:#fff;">
                            <span>+971 54 384 3669</span>
                            <span>0:01</span>
                            <button id="btn-end-call" aria-label="End call" style="width:48px;height:48px;background:#ea0038;color:#fff;">End</button>
                        </div>
                    `;
                    document.getElementById('btn-end-call').addEventListener('click', () => {
                        window.__voipCallEnded = true;
                        wrap.innerHTML = '';
                    });
                });
            }""")

            wb = WhatsAppBrowser(headless=True)
            wb.page = page

            inc = wb.detect_incoming_call()
            assert inc and inc.get("ringing") is True, f"Expected detect_incoming_call() to find banner, got {inc}"
            assert inc.get("caller_phone") == "971543843669" and inc.get("is_video") is False, f"Unexpected incoming info: {inc}"

            acc_ok = wb.accept_incoming_call()
            assert acc_ok is True, "Expected accept_incoming_call() to click Accept and transition to active call"
            st_active = wb.get_call_status()
            assert st_active.get("connected") is True and st_active.get("timer") == "0:01", f"Unexpected active call status: {st_active}"

            hang_ok = wb.hangup_call()
            assert hang_ok is True, "Expected hangup_call() to click End call"
            st_ended = wb.get_call_status()
            assert st_ended.get("is_active") is False and st_ended.get("status_text") == "ended", f"Expected call ended after hangup: {st_ended}"

            print(
                f"  ✔ Layer 3: Real Chromium Web Audio + Incoming Call Pickup & Hang-Up DOM passed | "
                f"echo_gated={gated_stats['gated']} | speech_chunks={len(captured_pcm_chunks)} | "
                f"captured_16k_rms={cap_metrics['rms_dbfs']} dBFS"
            )
        finally:
            browser.close()


if __name__ == "__main__":
    print("Running Gemini Live Voice Call Multi-Layer Verification Suite...")
    test_layer1_unit_and_routing()
    sample_b64 = test_layer2_live_gemini_audio_streaming()
    test_layer3_ephemeral_playwright_audio_bridge(sample_b64)
    print("=== ALL GEMINI LIVE VOICE BRIDGE TESTS PASSED ===")
