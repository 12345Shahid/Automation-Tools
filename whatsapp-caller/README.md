# OmniCall AI — WhatsApp Calling & Voice Agent System

This directory isolates all WhatsApp-based automated calling, voice notes, and messaging components.

## 📌 Architecture Overview
The WhatsApp Calling & Outreach subsystem consists of two operational pathways:
1. **Headless Chrome WebRTC Duplex Caller (`browser_agent.py`, `live_voice_agent.py`, `server.py`)**:
   - Automates WhatsApp Web (`web.whatsapp.com`) using Playwright.
   - Pairs via an 8-digit pairing code or QR code directly on phone.
   - Injects virtual microphone and speaker devices via PulseAudio / XVFB to enable bi-directional conversational audio.
   - Leverages faster-whisper (STT), Moonmath DeepSeek (conversational LLM), and Edge-TTS (voice synthesis) for live duplex phone-style calling.
   - Managed via a Flask Web UI and REST API on port `3002`.

2. **Baileys Gateway & Voice Outreach (`whatsapp-ai-agent/`, `whatsapp_voice_agent.py`)**:
   - Direct WebSocket connection to WhatsApp multi-device infrastructure via Node.js (`baileys_manager.js`, `multi_line_manager.js`).
   - Dispatches Push-to-Talk (PTT) realistic AI voice notes (`.ogg`/`.opus`) and automated text messages.
   - Fallback mechanism for unanswered calls.

3. **Inbound Context & Omnichannel Memory (`inbound_memory_agent.py`, `omnichannel_memory.py`)**:
   - Listens on port `3003` for inbound WhatsApp callbacks or incoming voice notes.
   - Retains conversation history and lead touchpoints in `omnichannel_memory.json` and Supabase.

---

## 🗂️ Component Directory
- `browser_agent.py`: Playwright driver for clicking WhatsApp Web calling buttons, audio streaming, and call control.
- `live_voice_agent.py`: Real-time voice processing worker (VAD, transcription, fast LLM response, TTS).
- `server.py`: Flask web portal (port `3002`) providing one-click calling, pairing code management, and live transcript view.
- `whatsapp_voice_agent.py`: Multi-line automated outreach agent executing voice note and message campaigns.
- `agent_worker.py`: Daemon managing background outreach campaigns.
- `master_orchestrator.py`: Multi-line supervisor coordinating leads, voice agent, and reporting.
- `pipeline_scraper.py`: Google Maps lead scraper for populating target outreach queues.
- `whatsapp-ai-agent/`: Node.js Baileys gateway service (port `3001`).
- `src/`: Supporting modules (`whatsapp_browser.py`, `whatsapp_audio_processor.py`, `whatsapp_chat_brain.py`).
- `data/`: Persistent browser profile (`whatsapp_browser_profile/`), audio files, and debug diagnostics.

---

## 🚀 Execution & Usage

### 1. Browser Caller Web Portal (Line 1)
```bash
python server.py
# Access dashboard at http://localhost:3002
```

### 2. Baileys Gateway Service
```bash
cd whatsapp-ai-agent
npm install
npm start
# Gateway listens on port 3001
```

### 3. Outbound Outreach Test
```bash
python test_outreach.py --to +1234567890 --name "John" --company "Acme Corp"
```
