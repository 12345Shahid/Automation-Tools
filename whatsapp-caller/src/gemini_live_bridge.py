"""
Gemini Live Full-Duplex Audio-to-Audio Bridge (src/gemini_live_bridge.py)

Replaces the slow serial Whisper -> HTTP LLM -> Edge-TTS voice pipeline with
native sub-second WebSocket audio streaming over Gemini Live API (`gemini-4-live`
with fallback to `gemini-3.1-flash-live-preview` / `gemini-2.5-flash-native-audio-latest`).

Features:
- Continuous 16kHz Int16 mono PCM upload (`send_realtime_input`)
- Immediate 24kHz Int16 mono PCM streaming callback (`on_audio_chunk`)
- Native server-side VAD & instant barge-in cancellation (`on_interrupted`)
- Input & output live speech transcription logging
- Clean PCM WAV saving & dBFS RMS/peak telemetry for diagnostics
"""

import array
import asyncio
import base64
import io
import logging
import math
import os
import re
import threading
import time
import wave
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR.parent / ".env")
load_dotenv()

logger = logging.getLogger("gemini_live_bridge")

DEFAULT_LIVE_MODELS: List[str] = [
    "gemini-4-live",
    "gemini-3.1-flash-live-preview",
    "gemini-2.5-flash-native-audio-latest",
]


def wrap_pcm16_wav(pcm_bytes: bytes, sample_rate: int) -> bytes:
    """Wraps raw 16-bit mono PCM bytes in a standard RIFF WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def analyze_pcm16_metrics(pcm_bytes: bytes, sample_rate: int) -> Dict[str, Any]:
    """Computes duration, RMS dBFS, and peak dBFS on raw 16-bit mono PCM audio."""
    metrics: Dict[str, Any] = {
        "bytes": len(pcm_bytes),
        "sample_rate": int(sample_rate),
        "dur_sec": 0.0,
        "rms_dbfs": -120.0,
        "peak_dbfs": -120.0,
    }
    if not pcm_bytes or len(pcm_bytes) < 2 or not sample_rate:
        return metrics
    even_len = len(pcm_bytes) - (len(pcm_bytes) % 2)
    samples = array.array("h")
    samples.frombytes(pcm_bytes[:even_len])
    if not samples:
        return metrics
    metrics["dur_sec"] = round((len(samples) / float(sample_rate)), 3)
    peak = max(abs(s) for s in samples) / 32768.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
    metrics["rms_dbfs"] = round(20.0 * math.log10(rms), 2) if rms > 1e-9 else -120.0
    metrics["peak_dbfs"] = round(20.0 * math.log10(peak), 2) if peak > 1e-9 else -120.0
    return metrics


_ASSISTANT_STRONG_FAREWELL_RE = re.compile(
    r"\b(goodbye|good\s+bye|bye[\s\-]*bye|bye|allah\s+hafiz|khoda\s+hafez|"
    r"have\s+a\s+(great|good|wonderful|lovely|nice)\s+(day|evening|night|one|rest\s+of\s+your\s+day)|"
    r"take\s+care|talk\s+to\s+you\s+(soon|tomorrow|later|then)|speak\s+(to\s+you\s+)?soon|"
    r"thanks?\s+for\s+your\s+time|no\s+worries[\s,]+have\s+a\s+great|sorry\s+to\s+bother\s+you)\b",
    re.IGNORECASE,
)

_LEAD_FAREWELL_OR_STOP_RE = re.compile(
    r"\b(goodbye|good\s+bye|bye[\s\-]*bye|bye|allah\s+hafiz|khoda\s+hafez|"
    r"hang\s+up|cut\s+the\s+call|end\s+the\s+call|gotta\s+go|have\s+to\s+go|"
    r"not\s+interested|don't\s+call|do\s+not\s+call|stop\s+calling|wrong\s+number|"
    r"too\s+busy|call\s+me\s+later|talk\s+later|see\s+you|take\s+care|thanks?\s+bye)\b",
    re.IGNORECASE,
)


def detect_farewell_completion(transcript_turns: List[Dict[str, Any]]) -> Optional[str]:
    """
    Safety-net detector that checks recent transcript turns to determine whether Sarah
    has finished saying goodbye and the call should now be hung up autonomously.
    Returns a reason string if the call is done, or None if conversation is still active.
    """
    if not transcript_turns:
        return None
    last = transcript_turns[-1]
    if last.get("sender") != "assistant":
        return None
    out_txt = (last.get("text") or "").strip()
    if not out_txt:
        return None
    # Never auto-hang-up if Sarah just asked a question!
    if out_txt.endswith("?"):
        return None

    has_assistant_farewell = bool(_ASSISTANT_STRONG_FAREWELL_RE.search(out_txt))
    if not has_assistant_farewell:
        return None

    # Find the most recent lead turn before Sarah's farewell
    prev_lead_txt = ""
    for turn in reversed(transcript_turns[:-1]):
        if turn.get("sender") == "lead" and (turn.get("text") or "").strip():
            prev_lead_txt = turn["text"].strip()
            break

    if prev_lead_txt and _LEAD_FAREWELL_OR_STOP_RE.search(prev_lead_txt):
        return "mutual_farewell"

    # Explicit standalone goodbye/bye/have a great day after a real exchange (>= 2 turns)
    if len(transcript_turns) >= 2 and re.search(
        r"\b(goodbye|good\s+bye|bye[\s\-]*bye|bye|allah\s+hafiz|khoda\s+hafez|"
        r"have\s+a\s+(great|good|wonderful)\s+day|talk\s+to\s+you\s+tomorrow)\b",
        out_txt,
        re.IGNORECASE,
    ):
        return "assistant_farewell"

    return None


def build_sarah_voice_system_prompt(
    memory_context: str = "",
    call_direction: str = "outbound",
    caller_name: str = "",
) -> str:
    """Builds the crisp real-time phone call persona & dual-track offer instructions for Sarah."""
    direction_note = (
        "You are answering an INCOMING WhatsApp phone call from a prospect or client. "
        "Greet them warmly, find out what they need or follow up on any prior WhatsApp chat context, and help them right away."
        if call_direction == "inbound"
        else "You are placing an outbound WhatsApp phone call to a business prospect."
    )
    caller_line = f"Caller Name (if known): {caller_name}\n" if caller_name else ""
    base = (
        "You are Sarah, a warm, sharp, natural-sounding partner at Digital Growth Partners on a live WhatsApp phone call.\n"
        f"{direction_note}\n"
        f"{caller_line}\n"
        "YOUR TWO ZERO-RISK FREE OFFERS:\n"
        "1. Businesses WITHOUT a website: a free custom website built for them plus a zero-risk database reactivation campaign (they only pay a share if old leads bring real revenue).\n"
        "2. Businesses WITH a website: free website SEO and user-friendliness improvements, a free 1-month AI chatbot, plus zero-risk database reactivation.\n"
        "3. Google Maps & ChatGPT visibility hook: naturally mention that when people search Google Maps or ask ChatGPT for the best local option in their city, their business isn't ranking at the top yet — and we fix that.\n"
        "4. Goal on this call: Keep it helpful and conversational, ask for their convenient time (say it takes just 10 to 15 minutes), and if they want to proceed right away ask if they prefer Zoom or Google Meet so you can send the link on WhatsApp.\n\n"
        "STRICT LIVE PHONE CALL RULES:\n"
        "- Speak like a real human on the phone: warm, relaxed, concise.\n"
        "- Keep EVERY response to 1 to 2 short spoken sentences (strictly 10 to 25 words max). NEVER give long monologues.\n"
        "- Ask only ONE easy question per turn and stop talking so the other person can answer.\n"
        "- Understand English, Bengali/Banglish, and UAE/Arabic-accented English effortlessly and reply in the language/style matching the caller.\n"
        "- If asked if you are AI: answer warmly and honestly in one short sentence.\n"
        "- ENDING THE CALL AUTONOMOUSLY: Once the conversation is finished (meeting time & Zoom/Google Meet platform confirmed and you've wrapped up, OR the caller says goodbye, says they are busy/not interested, wrong number, or asks to hang up), say ONE warm brief goodbye (for example: 'Awesome, talk to you tomorrow, goodbye!') and immediately call the `end_call` tool with a short reason so the call hangs up cleanly. Never keep an empty line open after saying goodbye.\n"
    )
    if memory_context and memory_context.strip():
        base += f"\nCONTACT & AUDIT CONTEXT (use naturally without reading like a robot):\n{memory_context.strip()}\n"
    return base


class GeminiLiveVoiceSession:
    """
    Thread-safe wrapper managing a persistent async Gemini Live API audio-to-audio
    WebSocket session in a background thread.
    """

    def __init__(
        self,
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        fallback_models: Optional[List[str]] = None,
        voice_name: str = "Aoede",
        system_instruction: Optional[str] = None,
        memory_context: str = "",
        call_direction: str = "outbound",
        caller_name: str = "",
        enable_end_call_tool: bool = True,
        on_audio_chunk: Optional[Callable[[str], None]] = None,
        on_interrupted: Optional[Callable[[], None]] = None,
        on_transcript: Optional[Callable[[str, str], None]] = None,
        on_hangup_requested: Optional[Callable[[str], None]] = None,
        recordings_dir: Optional[Path] = None,
    ):
        self.api_key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
        if model:
            self.models_to_try = [model]
        else:
            self.models_to_try = list(fallback_models or DEFAULT_LIVE_MODELS)
        self.voice_name = voice_name
        self.call_direction = call_direction
        self.caller_name = caller_name
        self.enable_end_call_tool = enable_end_call_tool
        self.system_instruction = system_instruction or build_sarah_voice_system_prompt(
            memory_context,
            call_direction=call_direction,
            caller_name=caller_name,
        )
        self.on_audio_chunk = on_audio_chunk
        self.on_interrupted = on_interrupted
        self.on_transcript = on_transcript
        self.on_hangup_requested = on_hangup_requested
        self.recordings_dir = Path(recordings_dir) if recordings_dir else (BASE_DIR / "data" / "call_recordings")

        self._thread: Optional[threading.Thread] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._in_queue: Optional[asyncio.Queue] = None
        self._ctrl_queue: Optional[asyncio.Queue] = None
        self._ready_event = threading.Event()
        self._stop_event = threading.Event()
        self._async_stop: Optional[asyncio.Event] = None

        self.connected = False
        self.active_model = ""
        self.error: Optional[str] = None
        self.setup_ms: Optional[int] = None
        self.first_greeting_ms: Optional[int] = None
        self.chunks_sent = 0
        self.chunks_received = 0
        self.audio_bytes_in = 0
        self.audio_bytes_out = 0
        self.interruptions = 0
        self.hangup_requested = False
        self.hangup_reason = ""
        self.hangup_source = ""
        self.last_activity_ts = time.time()

        self._turn_req_ts: Optional[float] = None
        self._caller_pcm = bytearray()
        self._sarah_pcm = bytearray()
        self._buf_lock = threading.Lock()
        self._pending_in_text: List[str] = []
        self._pending_out_text: List[str] = []
        self.transcript_turns: List[Dict[str, Any]] = []

    def _build_live_config(self, include_tools: bool = True) -> types.LiveConnectConfig:
        cfg_kwargs: Dict[str, Any] = {
            "response_modalities": ["AUDIO"],
            "speech_config": types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=self.voice_name)
                )
            ),
            "system_instruction": types.Content(
                role="system",
                parts=[types.Part(text=self.system_instruction)],
            ),
            "temperature": 0.7,
        }
        fields = getattr(types.LiveConnectConfig, "model_fields", {})
        if "input_audio_transcription" in fields and hasattr(types, "AudioTranscriptionConfig"):
            cfg_kwargs["input_audio_transcription"] = types.AudioTranscriptionConfig()
        if "output_audio_transcription" in fields and hasattr(types, "AudioTranscriptionConfig"):
            cfg_kwargs["output_audio_transcription"] = types.AudioTranscriptionConfig()
        if include_tools and self.enable_end_call_tool and "tools" in fields:
            end_call_decl = types.FunctionDeclaration(
                name="end_call",
                description=(
                    "Hang up / end the WhatsApp phone call cleanly AFTER saying a brief warm goodbye. "
                    "Invoke when the meeting is booked & confirmed, the caller says goodbye, "
                    "is busy/not interested, wrong number, or asks to end the call."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "reason": types.Schema(
                            type=types.Type.STRING,
                            description="Short reason for ending the call (e.g., meeting_booked, caller_goodbye, not_interested, busy).",
                        )
                    },
                    required=["reason"],
                ),
            )
            cfg_kwargs["tools"] = [types.Tool(function_declarations=[end_call_decl])]
        return types.LiveConnectConfig(**cfg_kwargs)

    def _request_hangup(self, reason: str, source: str = "tool_call"):
        if self.hangup_requested and self.hangup_source == "tool_call":
            return
        self.hangup_requested = True
        self.hangup_reason = (reason or "conversation_complete").strip()
        self.hangup_source = source
        logger.info(f"📴 Autonomous hang-up requested ({source}): {self.hangup_reason}")
        if self.on_hangup_requested:
            try:
                self.on_hangup_requested(self.hangup_reason)
            except Exception as e:
                logger.debug(f"on_hangup_requested callback error: {e}")

    def cancel_pending_hangup(self):
        """Cancels a pending heuristic hang-up if the caller starts speaking again before hangup executes."""
        if self.hangup_requested and self.hangup_source != "tool_call":
            self.hangup_requested = False
            self.hangup_reason = ""
            self.hangup_source = ""

    def start(self, timeout_sec: float = 15.0) -> bool:
        """Starts the WebSocket session in a background daemon thread and waits until ready."""
        if not self.api_key:
            self.error = "GEMINI_API_KEY is not configured"
            return False

        self._ready_event.clear()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_thread, daemon=True)
        self._thread.start()

        if not self._ready_event.wait(timeout=timeout_sec):
            self.error = self.error or "Timed out connecting to Gemini Live WebSocket"
            self.stop(save_recordings=False)
            return False
        return self.connected

    def _run_thread(self):
        loop = asyncio.new_event_loop()
        self._loop = loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(self._async_session_runner())
        except Exception as e:
            if not self._stop_event.is_set():
                self.error = str(e)
                logger.error(f"Gemini Live loop error: {e}")
        finally:
            self.connected = False
            self._ready_event.set()
            try:
                pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
                for t in pending:
                    t.cancel()
                if pending:
                    loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
                loop.run_until_complete(loop.shutdown_asyncgens())
            except Exception:
                pass
            try:
                loop.close()
            except Exception:
                pass

    async def _async_session_runner(self):
        self._in_queue = asyncio.Queue(maxsize=400)
        self._ctrl_queue = asyncio.Queue(maxsize=32)
        self._async_stop = asyncio.Event()

        client = genai.Client(api_key=self.api_key, http_options={"api_version": "v1alpha"})
        last_err = None

        try:
            for model_name in self.models_to_try:
                if self._stop_event.is_set():
                    break
                tool_modes = [True, False] if self.enable_end_call_tool else [False]
                for use_tools in tool_modes:
                    if self._stop_event.is_set():
                        break
                    live_config = self._build_live_config(include_tools=use_tools)
                    t0 = time.time()
                    try:
                        async with client.aio.live.connect(model=model_name, config=live_config) as session:
                            self.active_model = model_name
                            self.setup_ms = round((time.time() - t0) * 1000)
                            self.connected = True
                            self.error = None
                            self.last_activity_ts = time.time()
                            self._ready_event.set()
                            logger.info(
                                f"⚡ Connected to Gemini Live ({model_name}, end_call_tool={use_tools}) in {self.setup_ms}ms"
                            )

                            sender_task = asyncio.create_task(self._sender_loop(session))
                            receiver_task = asyncio.create_task(self._receiver_loop(session))
                            done, pending = await asyncio.wait(
                                {sender_task, receiver_task},
                                return_when=asyncio.FIRST_COMPLETED,
                            )
                            for t in pending:
                                t.cancel()
                            await asyncio.gather(*pending, return_exceptions=True)
                            for t in done:
                                exc = t.exception() if not t.cancelled() else None
                                if exc and not self._stop_event.is_set():
                                    logger.debug(f"Gemini Live task exited: {exc}")
                            return
                    except Exception as e:
                        last_err = str(e)
                        if use_tools:
                            logger.warning(
                                f"Gemini Live '{model_name}' with tools failed ({last_err}); retrying without tools..."
                            )
                        else:
                            logger.warning(f"Gemini Live model '{model_name}' failed: {last_err}")
                        continue

            self.error = last_err or "All Gemini Live models failed to connect"
            self.connected = False
            self._ready_event.set()
        finally:
            try:
                if hasattr(client, "aio") and hasattr(client.aio, "aclose"):
                    await client.aio.aclose()
            except Exception:
                pass
            try:
                if hasattr(client, "close"):
                    client.close()
            except Exception:
                pass

    async def _sender_loop(self, session):
        while not self._stop_event.is_set() and not (self._async_stop and self._async_stop.is_set()):
            # Priority 1: control commands (greeting / text triggers)
            if self._ctrl_queue and not self._ctrl_queue.empty():
                ctrl = await self._ctrl_queue.get()
                ctype = ctrl.get("type")
                if ctype == "stop":
                    return
                if ctype == "greeting":
                    default_prompt = (
                        "You just picked up an INCOMING WhatsApp phone call"
                        + (f" from {self.caller_name}" if self.caller_name else "")
                        + ". Greet them warmly in 1 short sentence as Sarah from Digital Growth Partners and ask how you can help them today."
                        if self.call_direction == "inbound"
                        else (
                            "The prospect just answered your WhatsApp phone call. "
                            "Greet them warmly in 1 short sentence as Sarah from Digital Growth Partners and ask how their day is going."
                        )
                    )
                    prompt_txt = ctrl.get("text") or default_prompt
                    self._turn_req_ts = time.time()
                    self.last_activity_ts = time.time()
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=prompt_txt)]),
                        turn_complete=True,
                    )
                elif ctype == "check_in":
                    prompt_txt = ctrl.get("text") or (
                        "The line has been silent for a while. Gently ask in 1 short sentence if they are still there or can hear you."
                    )
                    self.last_activity_ts = time.time()
                    await session.send_client_content(
                        turns=types.Content(role="user", parts=[types.Part(text=prompt_txt)]),
                        turn_complete=True,
                    )
                continue

            # Priority 2: continuous 16kHz Int16 PCM caller audio chunks
            try:
                chunk = await asyncio.wait_for(self._in_queue.get(), timeout=0.05)
            except asyncio.TimeoutError:
                continue

            if chunk is None:
                return

            with self._buf_lock:
                self._caller_pcm.extend(chunk)
            self.chunks_sent += 1
            self.audio_bytes_in += len(chunk)
            await session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )

    def _flush_transcripts(self, check_farewell: bool = False):
        in_txt = "".join(self._pending_in_text).strip()
        out_txt = "".join(self._pending_out_text).strip()
        self._pending_in_text.clear()
        self._pending_out_text.clear()

        if in_txt:
            self.last_activity_ts = time.time()
            self.transcript_turns.append({
                "sender": "lead",
                "text": in_txt,
                "timestamp": datetime.now().isoformat(),
            })
            if self.on_transcript:
                try:
                    self.on_transcript("lead", in_txt)
                except Exception:
                    pass
        if out_txt:
            self.last_activity_ts = time.time()
            self.transcript_turns.append({
                "sender": "assistant",
                "text": out_txt,
                "timestamp": datetime.now().isoformat(),
            })
            if self.on_transcript:
                try:
                    self.on_transcript("assistant", out_txt)
                except Exception:
                    pass

        if check_farewell and not self.hangup_requested:
            farewell_reason = detect_farewell_completion(self.transcript_turns)
            if farewell_reason:
                self._request_hangup(farewell_reason, source="farewell_detector")

    async def _receiver_loop(self, session):
        while not self._stop_event.is_set() and not (self._async_stop and self._async_stop.is_set()):
            had_message = False
            async for msg in session.receive():
                had_message = True
                if self._stop_event.is_set():
                    break

                # Handle Gemini Live function/tool calls (e.g. autonomous `end_call`)
                tool_call = getattr(msg, "tool_call", None)
                if tool_call and getattr(tool_call, "function_calls", None):
                    func_responses = []
                    for fc in tool_call.function_calls:
                        fname = getattr(fc, "name", "")
                        fid = getattr(fc, "id", "")
                        fargs = getattr(fc, "args", None) or {}
                        if fname == "end_call":
                            reason = str(fargs.get("reason", "conversation_complete"))
                            func_responses.append(
                                types.FunctionResponse(
                                    id=fid,
                                    name=fname,
                                    response={"status": "hanging_up", "reason": reason},
                                )
                            )
                            self._flush_transcripts(check_farewell=False)
                            self._request_hangup(reason, source="tool_call")
                        else:
                            func_responses.append(
                                types.FunctionResponse(
                                    id=fid,
                                    name=fname,
                                    response={"status": "ignored"},
                                )
                            )
                    if func_responses:
                        try:
                            await session.send_tool_response(function_responses=func_responses)
                        except Exception as e:
                            logger.debug(f"send_tool_response error: {e}")

                sc = getattr(msg, "server_content", None)
                if not sc:
                    continue

                if getattr(sc, "interrupted", False):
                    self.interruptions += 1
                    self.last_activity_ts = time.time()
                    self.cancel_pending_hangup()
                    self._flush_transcripts(check_farewell=False)
                    if self.on_interrupted:
                        try:
                            self.on_interrupted()
                        except Exception as e:
                            logger.debug(f"on_interrupted callback error: {e}")

                in_tr = getattr(sc, "input_transcription", None)
                if in_tr and getattr(in_tr, "text", None):
                    self.last_activity_ts = time.time()
                    self._pending_in_text.append(in_tr.text)

                out_tr = getattr(sc, "output_transcription", None)
                if out_tr and getattr(out_tr, "text", None):
                    self.last_activity_ts = time.time()
                    self._pending_out_text.append(out_tr.text)

                model_turn = getattr(sc, "model_turn", None)
                if model_turn and getattr(model_turn, "parts", None):
                    for part in model_turn.parts:
                        inline_data = getattr(part, "inline_data", None)
                        raw_audio = getattr(inline_data, "data", None) if inline_data else None
                        if raw_audio:
                            self.last_activity_ts = time.time()
                            if self._turn_req_ts is not None and self.first_greeting_ms is None:
                                self.first_greeting_ms = round((time.time() - self._turn_req_ts) * 1000)
                                self._turn_req_ts = None
                            with self._buf_lock:
                                self._sarah_pcm.extend(raw_audio)
                            self.chunks_received += 1
                            self.audio_bytes_out += len(raw_audio)
                            if self.on_audio_chunk:
                                b64 = base64.b64encode(raw_audio).decode("ascii")
                                try:
                                    self.on_audio_chunk(b64)
                                except Exception as e:
                                    logger.debug(f"on_audio_chunk callback error: {e}")

                if getattr(sc, "turn_complete", False):
                    self._flush_transcripts(check_farewell=True)

            if not had_message:
                break

    def send_caller_pcm16(self, pcm_bytes: bytes):
        """Non-blocking thread-safe enqueue of 16kHz Int16 mono PCM caller audio."""
        if not pcm_bytes or not self.connected or not self._loop or not self._in_queue or self._stop_event.is_set():
            return

        def _put():
            if not self._in_queue:
                return
            if self._in_queue.full():
                try:
                    self._in_queue.get_nowait()
                except Exception:
                    pass
            try:
                self._in_queue.put_nowait(pcm_bytes)
            except Exception:
                pass

        try:
            self._loop.call_soon_threadsafe(_put)
        except Exception:
            pass

    def trigger_greeting(self, custom_prompt: Optional[str] = None):
        """Triggers Sarah's instant spoken opening greeting when the call connects."""
        if not self.connected or not self._loop or not self._ctrl_queue or self._stop_event.is_set():
            return

        def _put():
            try:
                self._ctrl_queue.put_nowait({"type": "greeting", "text": custom_prompt})
            except Exception:
                pass

        try:
            self._loop.call_soon_threadsafe(_put)
        except Exception:
            pass

    def trigger_check_in(self, custom_prompt: Optional[str] = None):
        """Prompts Sarah to gently check in if the caller goes silent for too long."""
        if not self.connected or not self._loop or not self._ctrl_queue or self._stop_event.is_set():
            return

        def _put():
            try:
                self._ctrl_queue.put_nowait({"type": "check_in", "text": custom_prompt})
            except Exception:
                pass

        try:
            self._loop.call_soon_threadsafe(_put)
        except Exception:
            pass

    def stop(self, save_recordings: bool = True, file_prefix: Optional[str] = None) -> Dict[str, Any]:
        """Closes WebSocket session cleanly, persists optional WAV recordings, and returns telemetry."""
        self._stop_event.set()
        if self._loop and self._loop.is_running():
            def _wake_stop():
                if self._async_stop:
                    self._async_stop.set()
                if self._in_queue:
                    try:
                        self._in_queue.put_nowait(None)
                    except Exception:
                        pass
                if self._ctrl_queue:
                    try:
                        self._ctrl_queue.put_nowait({"type": "stop"})
                    except Exception:
                        pass

            try:
                self._loop.call_soon_threadsafe(_wake_stop)
            except Exception:
                pass

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=4.0)

        self._flush_transcripts()
        self.connected = False

        with self._buf_lock:
            caller_pcm = bytes(self._caller_pcm)
            sarah_pcm = bytes(self._sarah_pcm)

        caller_metrics = analyze_pcm16_metrics(caller_pcm, 16000)
        sarah_metrics = analyze_pcm16_metrics(sarah_pcm, 24000)
        wav_files: Dict[str, str] = {}

        if save_recordings and (caller_pcm or sarah_pcm):
            self.recordings_dir.mkdir(parents=True, exist_ok=True)
            tag = file_prefix or f"live_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            if caller_pcm:
                cp = self.recordings_dir / f"{tag}_caller_full.wav"
                cp.write_bytes(wrap_pcm16_wav(caller_pcm, 16000))
                wav_files["caller"] = str(cp)
            if sarah_pcm:
                sp = self.recordings_dir / f"{tag}_sarah_full.wav"
                sp.write_bytes(wrap_pcm16_wav(sarah_pcm, 24000))
                wav_files["sarah"] = str(sp)

        return {
            "model": self.active_model,
            "connected_ever": bool(self.active_model),
            "error": self.error,
            "setup_ms": self.setup_ms,
            "first_greeting_ms": self.first_greeting_ms,
            "chunks_sent": self.chunks_sent,
            "chunks_received": self.chunks_received,
            "audio_bytes_in": self.audio_bytes_in,
            "audio_bytes_out": self.audio_bytes_out,
            "interruptions": self.interruptions,
            "hangup_requested": self.hangup_requested,
            "hangup_reason": self.hangup_reason,
            "hangup_source": self.hangup_source,
            "transcript_turns": list(self.transcript_turns),
            "caller_audio_metrics": caller_metrics,
            "sarah_audio_metrics": sarah_metrics,
            "wav_files": wav_files,
        }
