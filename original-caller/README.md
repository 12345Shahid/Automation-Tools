# OmniCall AI — Original Telephony Calling Engine (LiveKit & SignalWire)

This directory contains the original **OmniCall AI / Voicepulse-AI** outbound telephony voice calling system.

## 📌 Overview
An autonomous voice AI outbound calling system engineered for high-volume sales outreach (e.g. pitching roofing contractor websites & automation hubs) with ultra-low latency, dynamic STIR/SHAKEN multi-line rotation, and inbound call detection.

## 🏗️ Architecture & Technology Stack
- **LiveKit Agents SDK (`agent.py`)**: Real-time WebRTC audio worker and room orchestrator.
- **SignalWire SIP Trunking (`dialer.py`)**: Places outbound PSTN calls to US phone numbers with line rotation.
- **Deepgram**: Real-time, low-latency Speech-to-Text (STT).
- **Google Gemini 1.5 Flash**: Fast conversational logic, objection handling, and qualification.
- **Cartesia & Azure Neural Speech**: Ultra-realistic text-to-speech (TTS) voice generation.
- **Supabase (`supabase_db.py`, `supabase_schema.sql`)**: Cloud persistence for lead queues, call status, and live transcripts.
- **Multi-Line Rotation (`phone_lines.py`, `phone_lines.json`)**: Rotates across caller IDs to avoid carrier spam reputation issues.
- **Missed Call Watcher (`missed_call_watcher.py`)**: Listens for roofer callbacks and triggers immediate inbound responses.

---

## 🚀 Getting Started

### 1. Install Dependencies
```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables
Ensure the following keys are set in your root `.env` or local environment:
```ini
LIVEKIT_URL=wss://your-livekit-url
LIVEKIT_API_KEY=your_key
LIVEKIT_API_SECRET=your_secret
SIGNALWIRE_SPACE=your-space.signalwire.com
SIGNALWIRE_PROJECT_KEY=your_project
SIGNALWIRE_TOKEN=your_token
SIGNALWIRE_SIP_ENDPOINT=sip:your-sip-endpoint
DEEPGRAM_API_KEY=your_deepgram_key
GEMINI_API_KEY=your_gemini_key
CARTESIA_API_KEY=your_cartesia_key
SUPABASE_URL=your_supabase_url
SUPABASE_KEY=your_supabase_anon_or_service_key
```

### 3. Running Services
- **Start the LiveKit Voice Agent Worker**:
  ```bash
  python agent.py start
  ```
- **Place Outbound Calls via Dialer**:
  ```bash
  python dialer.py --limit 10
  ```
- **Start Automated Services (Worker + Missed Call Watcher + Scheduler)**:
  ```bash
  ./start_services.sh
  ```
- **Run the Campaign Dashboard**:
  Open `dashboard.html` in any web browser to view active campaigns, line health, and lead statuses.

### 4. Running Tests
```bash
python test_livekit_connection.py
python test_multi_line.py
python test_system.py
```
