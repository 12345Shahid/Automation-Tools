"""
WhatsApp Audio Processor (src/whatsapp_audio_processor.py)
Handles:
1. Speech recognition for incoming WhatsApp voice messages (via faster-whisper on CPU)
2. Audio format conversion (OGG/Opus -> PCM) using ffmpeg
3. Speech synthesis for voice replies (via edge-tts)
"""

import os
import sys
import base64
import logging
import asyncio
import subprocess
import numpy as np
from typing import Optional

logger = logging.getLogger("whatsapp_audio")
_whisper_model = None


def get_whisper():
    """Initializes and returns cached faster-whisper model (prefers small.en for phone accuracy)."""
    global _whisper_model
    if _whisper_model is None:
        from faster_whisper import WhisperModel
        for model_name in ("small.en", "tiny.en"):
            try:
                logger.info(f"⏳ Initializing faster-whisper {model_name} model on CPU...")
                _whisper_model = WhisperModel(model_name, device="cpu", compute_type="int8")
                logger.info(f"✅ Faster-whisper ({model_name}) ready for transcription.")
                break
            except Exception as e:
                logger.warning(f"Could not load faster-whisper {model_name}: {e}")
    return _whisper_model


def decode_audio_bytes_to_pcm(audio_bytes: bytes) -> Optional[np.ndarray]:
    """Uses ffmpeg to decode any WhatsApp audio container (OGG, Opus, WebM) into 16kHz float32 PCM."""
    cmd = [
        "ffmpeg", "-v", "quiet",
        "-i", "pipe:0",
        "-f", "f32le",
        "-ar", "16000",
        "-ac", "1",
        "pipe:1"
    ]
    try:
        p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out, _ = p.communicate(input=audio_bytes)
        if len(out) == 0:
            return None
        return np.frombuffer(out, np.float32)
    except Exception as e:
        logger.error(f"ffmpeg audio decoding error: {e}")
        return None


def transcribe_voice_message_bytes(audio_bytes: bytes) -> Optional[str]:
    """
    Transcribes audio bytes from an incoming WhatsApp voice note.
    Returns cleaned text string or None if unparseable / silence.
    """
    if not audio_bytes or len(audio_bytes) < 1000:
        return None

    pcm = decode_audio_bytes_to_pcm(audio_bytes)
    if pcm is None or len(pcm) < 4000:  # < 0.25s of audio
        return None

    rms = float(np.sqrt(np.mean(pcm ** 2)))
    if rms < 0.015:
        logger.debug(f"Skipping ultra-quiet pulse before STT (RMS={rms:.4f})")
        return None

    model = get_whisper()
    if not model:
        return None

    try:
        segments, _ = model.transcribe(
            pcm,
            beam_size=5,
            condition_on_previous_text=False,
            vad_filter=True,
        )
        valid_parts = [
            s.text.strip()
            for s in segments
            if s.text and s.text.strip() and getattr(s, "no_speech_prob", 0.0) <= 0.65
        ]
        text = " ".join(valid_parts).strip()

        # Filter out trivial audio glitches or empty strings
        if len(text) < 2:
            return None

        logger.info(f"🗣️ [Voice Note Transcribed]: \"{text}\"")
        return text
    except Exception as e:
        logger.error(f"Transcription error: {e}")
        return None


def synthesize_speech_wav(
    text: str,
    voice: str = "en-US-JennyNeural",
    rate: str = "+12%",
    sample_rate: int = 16000
) -> Optional[str]:
    """
    Synthesizes speech via Edge-TTS and masters it to 16kHz mono telephony PCM WAV
    with warm dynamics compression (~ -15 dBFS active speech) so WhatsApp's MLow
    codec transmits crisp, non-robotic audio without DTX chopping.
    """
    import time
    temp_base = f"/tmp/sarah_turn_{int(time.time() * 1000)}"
    mp3_file = f"{temp_base}.mp3"
    wav_file = f"{temp_base}.wav"

    try:
        # 1. Fast in-process Edge-TTS synthesis (avoids CLI startup overhead)
        try:
            import edge_tts

            async def _synth():
                comm = edge_tts.Communicate(text, voice, rate=rate)
                await comm.save(mp3_file)

            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                loop = None

            if loop and loop.is_running():
                subprocess.run(
                    ["edge-tts", "--voice", voice, "--rate", rate, "--text", text, "--write-media", mp3_file],
                    check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
                )
            else:
                asyncio.run(_synth())
        except Exception:
            subprocess.run(
                ["edge-tts", "--voice", voice, "--rate", rate, "--text", text, "--write-media", mp3_file],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
            )

        # 2. Convert & master to telephony-matched 16kHz mono 16-bit PCM WAV
        af_chain = (
            "silenceremove=start_periods=1:start_silence=0.04:start_threshold=-45dB,"
            "highpass=f=90,lowpass=f=7400,"
            "acompressor=threshold=-22dB:ratio=4:attack=3:release=50:makeup=2dB,"
            "volume=2.2,alimiter=limit=0.92"
        )
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_file, "-af", af_chain, "-ar", str(sample_rate), "-ac", "1", wav_file],
            check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )

        # 3. Read and encode to base64
        with open(wav_file, "rb") as f:
            wav_bytes = f.read()

        try:
            os.remove(mp3_file)
            os.remove(wav_file)
        except Exception:
            pass

        return base64.b64encode(wav_bytes).decode("utf-8")
    except Exception as e:
        logger.error(f"Error synthesizing speech WAV: {e}")
        return None
