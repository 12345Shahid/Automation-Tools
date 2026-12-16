# Agent Handoff Guide — VPS & Conversation Sync

**Owner:** Shahid Hasan  
**VPS:** `187.52.124.4` (`root` / `3xs4v7788H12-`)  
**Web Terminal:** `https://terminal.187.52.124.4.sslip.io`  
**Local Mac Workspace:** `/Users/shahidhasan/createHalal/browser-agent`

---

## Your Core Responsibilities

1. **Conversation Synchronization (On Request)**
   - Whenever the user asks you to synchronize conversations with the VPS, run:
     ```bash
     python3 /Users/shahidhasan/createHalal/browser-agent/art-engine/tools/sync_conversation_to_vps.py
     ```
   - Update `CONV_ID` in that script if syncing a new session, or sync `~/.gemini/antigravity/brain/<conversation-id>/.system_generated/logs/` directly to `/var/www/automation-tools/data/transcripts/` on `187.52.124.4`.

2. **VPS & New Project Development**
   - Manage services on `187.52.124.4` (`pm2 list`, Caddy at `/etc/caddy/Caddyfile`).
   - Antigravity CLI (`agy` `1.5.31`) is installed on the VPS and signed in as `halalsolutionshk@gmail.com` (**Google AI Pro**).
   - Build whatever new project the user requests next.
