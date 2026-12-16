#!/usr/bin/env python3
"""
Comprehensive Automated Test Suite for the 6-Hour Dual-Track One-Click WhatsApp Agent
(test_one_click_agent.py)
"""

import csv
from datetime import datetime
import inspect
import json
import sys
import tempfile
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from src.lead_harvester import (
    DEFAULT_PRESET,
    MARKET_PRESETS,
    _extract_from_html,
    build_pitch_angle,
    clean_company_name,
    generate_personalized_opener,
    infer_country_and_gl,
    normalize_phone_e164,
)
from src.lead_store import LocalLeadStore, MASTER_CSV_COLUMNS
from src.online_presence_audit import is_real_website, run_online_presence_audit
import one_click_agent
import whatsapp_reactivation_agent


def test_presets_and_country_inference():
    assert DEFAULT_PRESET == "dubai_dental"
    assert len(MARKET_PRESETS["dubai_dental"]["queries"]) >= 15
    assert "dubai_realestate" in MARKET_PRESETS
    assert "uk_dental" in MARKET_PRESETS
    assert "texas_roofers" in MARKET_PRESETS
    assert infer_country_and_gl("Dubai, UAE") == ("AE", "ae")
    assert infer_country_and_gl("London, UK") == ("GB", "gb")
    assert infer_country_and_gl("Dallas, TX") == ("US", "us")
    assert infer_country_and_gl("Dhaka, Bangladesh") == ("BD", "bd")
    print("  ✔ Presets & country inference passed")


def test_real_website_classification():
    assert is_real_website("https://elitesmile.ae") is True
    assert is_real_website("www.drpaulsdentalclinic.com") is True
    assert is_real_website("") is False
    assert is_real_website("https://instagram.com/someclinic") is False
    assert is_real_website("https://www.facebook.com/someclinic") is False
    assert is_real_website("https://linktr.ee/someclinic") is False
    print("  ✔ Real website vs social-only classification passed")


def test_phone_normalization_and_cleaning():
    e164, ptype, is_mob = normalize_phone_e164("+971 56 664 3427", "AE")
    assert e164 == "+971566643427" and ptype == "MOBILE" and is_mob is True

    e164_ll, ptype_ll, is_mob_ll = normalize_phone_e164("+971 4 355 8808", "AE")
    assert e164_ll == "+97143558808" and ptype_ll == "LANDLINE" and is_mob_ll is False

    e164_uk, _, is_mob_uk = normalize_phone_e164("07911 123456", "GB")
    assert e164_uk == "+447911123456" and is_mob_uk is True

    e164_us2, _, _ = normalize_phone_e164("(214) 748-3647", "US")
    assert e164_us2 == "+12147483647"

    assert clean_company_name("DREAM SMILE DENTAL CLINIC LLC") == "DREAM SMILE DENTAL CLINIC"
    assert clean_company_name("Pearl Dental Clinic - Business Bay") == "Pearl Dental Clinic"
    print("  ✔ Phone normalization & company cleaning passed")


def test_html_enrichment_extraction():
    sample_html = """
    <html>
      <head><title>Elite Smile Dental Clinic | Veneers & Implants Dubai</title></head>
      <body>
        <a href="https://wa.me/971566643427?text=Hi">WhatsApp Us</a>
        <a href="tel:+971529998877">Call Mobile</a>
        <a href="mailto:reception@elitesmile.ae">Email</a>
        <a href="https://instagram.com/elitesmiledubai/">IG</a>
        <a href="https://facebook.com/elitesmiledubai">FB</a>
        <a href="https://linkedin.com/company/elite-smile-dubai">LI</a>
        <img src="logo@2x.png" />
        <script>const err = "noop@sentry.io";</script>
        <a href="/contact-us">Contact Us</a>
        <button>Book Online</button>
      </body>
    </html>
    """
    parsed = _extract_from_html(sample_html, "https://elitesmile.ae/", "AE")
    assert "+971566643427" in parsed["wa_phones"]
    assert "+971529998877" in parsed["tel_mobiles"]
    assert parsed["emails"] == ["reception@elitesmile.ae"]
    assert parsed["instagram_url"] == "https://instagram.com/elitesmiledubai"
    assert parsed["has_whatsapp_widget"] is True
    assert parsed["has_booking_widget"] is True
    assert parsed["contact_url"] == "https://elitesmile.ae/contact-us"
    print("  ✔ Website HTML enrichment extraction passed")


def test_dual_track_openers_and_audit_trigger():
    no_site_lead = {
        "preset": "dubai_dental",
        "campaign_segment": "no_website",
        "industry": "Dental Clinic",
        "category": "Dental clinic",
        "location": "Dubai, UAE",
        "company_name": "Al Barsha Dental",
        "website": "",
    }
    has_site_lead = {
        "preset": "dubai_dental",
        "campaign_segment": "has_website",
        "industry": "Dental Clinic",
        "category": "Dental clinic",
        "location": "Dubai, UAE",
        "company_name": "Pearl Smile Clinic",
        "website": "https://pearlsmile.ae",
        "has_live_chat": "no",
        "has_booking_widget": "no",
    }
    assert build_pitch_angle(no_site_lead).startswith("no_website_")
    assert build_pitch_angle(has_site_lead).startswith("has_website_")

    op_no_site = generate_personalized_opener(no_site_lead, use_ai=False)
    op_has_site = generate_personalized_opener(has_site_lead, use_ai=False)

    assert "Al Barsha Dental" in op_no_site
    assert "Google Maps" in op_no_site and "ChatGPT" in op_no_site
    assert "free custom website" in op_no_site.lower()
    assert "database reactivation" in op_no_site.lower()

    assert "Pearl Smile Clinic" in op_has_site
    assert "Google Maps" in op_has_site and "ChatGPT" in op_has_site
    assert "seo" in op_has_site.lower() and "chatbot" in op_has_site.lower()
    assert "database reactivation" in op_has_site.lower()

    # On-demand audit should ONLY trigger when prospect is engaged, never on opt-outs
    assert whatsapp_reactivation_agent._should_trigger_online_audit("stop") is False
    assert whatsapp_reactivation_agent._should_trigger_online_audit("Not interested thanks") is False
    assert whatsapp_reactivation_agent._should_trigger_online_audit("no") is False
    assert whatsapp_reactivation_agent._should_trigger_online_audit("Yes tell me more about the free SEO") is True
    assert whatsapp_reactivation_agent._should_trigger_online_audit("Sure, how does the free website work?") is True
    print("  ✔ Dual-track openers (Maps/ChatGPT hook) & on-demand audit trigger passed")


def test_online_presence_audit_both_segments():
    # Segment 1: No website
    with patch("src.online_presence_audit._search_business_online_if_missing", return_value=""), \
         patch("src.online_presence_audit._check_serper_top_ranking", return_value={"query": "best dental clinic in Dubai", "maps_rank": None, "in_top_3": False}):
        res_no = run_online_presence_audit("Al Barsha Smile", website="", city="Dubai", category="Dental clinic")
        assert res_no["segment"] == "no_website"
        assert res_no["has_website"] is False
        assert "No dedicated website" in res_no["summary"]

    # Segment 2: Has website with SEO/schema/chat gaps
    fake_resp = MagicMock()
    fake_resp.status_code = 200
    fake_resp.text = "<html><head><title>Hi</title></head><body><p>Welcome</p></body></html>"
    with patch("src.online_presence_audit.requests.get", return_value=fake_resp), \
         patch("src.online_presence_audit._check_serper_top_ranking", return_value={"query": "best dental clinic in Dubai", "maps_rank": 7, "in_top_3": False}):
        res_yes = run_online_presence_audit("Pearl Smile", website="http://pearlsmile.ae", city="Dubai", category="Dental clinic")
        assert res_yes["segment"] == "has_website"
        assert res_yes["has_website"] is True
        assert any("HTTPS" in i for i in res_yes["issues"])
        assert any("schema" in i.lower() for i in res_yes["issues"])
        assert any("#7" in i for i in res_yes["issues"])
    print("  ✔ On-demand online presence audit (no_website & has_website) passed")


def test_local_csv_store_atomic_dedupe_and_phone_lookup():
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_file = Path(tmpdir) / "master_leads.csv"
        store = LocalLeadStore(csv_file)

        lead_a = {
            "preset": "dubai_dental",
            "campaign_segment": "has_website",
            "industry": "Dental & Aesthetic Clinics",
            "location": "Dubai, UAE",
            "country": "AE",
            "company_name": "Pearl Smile",
            "raw_title": "Pearl Smile Dental Clinic",
            "maps_phone": "+97143558808",
            "website_whatsapp_phone": "+971566643427",
            "candidate_phones": "+971566643427|+97143558808",
            "website": "https://pearlsmile.ae",
            "place_cid": "cid-111",
        }
        added, updated = store.upsert_leads([lead_a])
        assert added == 1 and updated == 0
        assert store.find_by_phone("971566643427") is not None

        lid = store.leads[0]["lead_id"]
        store.update_lead(lid, {
            "whatsapp_status": "verified",
            "whatsapp_verified_phone": "+971566643427",
            "outreach_status": "sent",
            "preferred_time": "Tomorrow 4pm",
            "meeting_platform": "Zoom",
        })

        reloaded = LocalLeadStore(csv_file)
        row = reloaded.leads[0]
        assert row["campaign_segment"] == "has_website"
        assert row["preferred_time"] == "Tomorrow 4pm"
        assert row["meeting_platform"] == "Zoom"

        with open(csv_file, "r", encoding="utf-8") as f:
            header = next(csv.reader(f))
        assert header == MASTER_CSV_COLUMNS
    print("  ✔ Atomic CSV store, phone lookup & meeting fields passed")


def test_full_dual_track_pipeline_and_interleaved_replies():
    with tempfile.TemporaryDirectory() as tmpdir:
        csv_file = Path(tmpdir) / "master_leads.csv"
        fake_leads = [
            {
                "lead_id": "lead001",
                "preset": "dubai_dental",
                "campaign_segment": "has_website",
                "industry": "Dental & Aesthetic Clinics",
                "location": "Dubai, UAE",
                "country": "AE",
                "company_name": "Has Site Clinic",
                "raw_title": "Has Site Clinic LLC",
                "category": "Dental clinic",
                "rating": "4.9",
                "review_count": "410",
                "address": "Dubai Marina",
                "website": "https://hassite.ae",
                "maps_phone": "+97141112222",
                "website_whatsapp_phone": "+971501112222",
                "candidate_phones": "+971501112222|+97141112222",
                "email": "info@hassite.ae",
                "place_cid": "cid1",
            },
            {
                "lead_id": "lead002",
                "preset": "dubai_dental",
                "campaign_segment": "no_website",
                "industry": "Dental & Aesthetic Clinics",
                "location": "Dubai, UAE",
                "country": "AE",
                "company_name": "No Site Clinic",
                "raw_title": "No Site Clinic",
                "category": "Dental clinic",
                "rating": "4.7",
                "review_count": "85",
                "address": "Al Barsha Dubai",
                "website": "",
                "maps_phone": "+971523334444",
                "website_whatsapp_phone": "",
                "candidate_phones": "+971523334444",
                "email": "",
                "place_cid": "cid2",
            },
            {
                "lead_id": "lead003",
                "preset": "dubai_dental",
                "campaign_segment": "no_website",
                "industry": "Dental & Aesthetic Clinics",
                "location": "Dubai, UAE",
                "country": "AE",
                "company_name": "Landline Only",
                "raw_title": "Landline Only",
                "category": "Dental clinic",
                "rating": "4.6",
                "review_count": "30",
                "address": "Deira",
                "website": "",
                "maps_phone": "+97149998888",
                "website_whatsapp_phone": "",
                "candidate_phones": "+97149998888",
                "email": "",
                "place_cid": "cid3",
            },
        ]

        mock_browser = MagicMock()
        mock_browser.is_logged_in = True
        mock_browser.page.is_closed.return_value = False
        mock_browser.get_dm_chats_snapshot.return_value = []

        def fake_verify(phone, open_chat_if_valid=False, timeout_sec=14.0):
            if phone in ("+971501112222", "+971523334444"):
                return {"exists": True, "phone": phone, "reason": "registered_inpage", "method": "inpage_query", "chat_open": open_chat_if_valid}
            return {"exists": False, "phone": phone, "reason": "not_on_whatsapp", "method": "web_url", "chat_open": False}

        mock_browser.verify_whatsapp_number.side_effect = fake_verify
        mock_browser.open_chat.return_value = True
        mock_browser.send_text_message.return_value = True

        mock_mem = MagicMock()
        mock_mem.is_opted_out.return_value = False
        mock_mem.has_prior_outreach.return_value = False

        mock_inbound = MagicMock()
        mock_inbound.poll_once.return_value = 0

        with patch.object(one_click_agent, "SCHEDULE_STATE_FILE", Path(tmpdir) / "scheduled_campaign.json"), \
             patch.object(one_click_agent, "harvest_google_maps_leads", return_value=fake_leads), \
             patch.object(one_click_agent, "_release_existing_listener_if_needed", return_value=False), \
             patch.object(one_click_agent, "WhatsAppBrowser", return_value=mock_browser), \
             patch.object(one_click_agent, "WhatsAppInboundSession", return_value=mock_inbound), \
             patch.object(one_click_agent, "_get_omni_memory", return_value=mock_mem), \
             patch.object(one_click_agent, "is_already_messaged", return_value=False), \
             patch.object(one_click_agent, "record_sent_message"):

            summary = one_click_agent.run_one_click_pipeline(
                preset="dubai_dental",
                count=3,
                max_send=2,
                duration_hours=0,
                finish_list=True,
                delay_min=0,
                delay_max=0,
                csv_path=csv_file,
                no_listen=True,
                use_ai_opener=False,
            )

        sched_file = Path(tmpdir) / "scheduled_campaign.json"
        assert sched_file.exists()
        sched_data = json.loads(sched_file.read_text(encoding="utf-8"))
        assert sched_data["status"] == "completed"
        assert sched_data["sent_so_far"] == 2

        assert summary["harvested_new"] == 3
        assert summary["verified_yes"] == 2
        assert summary["verified_no"] == 1
        assert summary["sent"] == 2
        assert summary["sent_has_website"] == 1
        assert summary["sent_no_website"] == 1
        assert mock_inbound.poll_once.call_count >= 2

        store = LocalLeadStore(csv_file)
        by_id = {r["lead_id"]: r for r in store.leads}
        assert "seo" in by_id["lead001"]["outreach_message"].lower()
        assert "free custom website" in by_id["lead002"]["outreach_message"].lower()
        assert by_id["lead003"]["outreach_status"] == "skipped_not_on_wa"

        sig = inspect.signature(whatsapp_reactivation_agent.run_listen_daemon)
        assert "existing_browser" in sig.parameters
        assert "inbound_session" in sig.parameters

    print("  ✔ Full dual-track pipeline + interleaved inbound polling passed")


def test_schedule_time_parsing():
    ref = datetime(2026, 12, 15, 16, 30, 0)
    # Future HH:MM today -> stays today
    t_future = one_click_agent.parse_schedule_time("17:00", now=ref)
    assert t_future == datetime(2026, 12, 15, 17, 0, 0)

    # Past HH:MM -> rolls to tomorrow
    t_past = one_click_agent.parse_schedule_time("15:00", now=ref)
    assert t_past == datetime(2026, 12, 16, 15, 0, 0)

    # Full date + time
    t_full = one_click_agent.parse_schedule_time("2026-12-15 18:15", now=ref)
    assert t_full == datetime(2026, 12, 15, 18, 15, 0)

    # Invalid format raises ValueError
    try:
        one_click_agent.parse_schedule_time("not-a-time", now=ref)
        raise AssertionError("Expected ValueError for invalid schedule time")
    except ValueError:
        pass
    print("  ✔ Schedule time parsing (today/tomorrow/full/invalid) passed")


def test_pause_for_active_conversations():
    mock_browser = MagicMock()
    mock_browser.page = None  # force time.sleep path cleanly in unit test
    mock_inbound = MagicMock()
    # Initial reply (1), follow-up reply (1), then quiet ticks (0, 0, ...)
    mock_inbound.poll_once.side_effect = [1, 1, 0, 0, 0, 0, 0]
    stop_ev = threading.Event()

    total = one_click_agent._pause_for_active_conversations(
        mock_browser,
        mock_inbound,
        stop_ev,
        convo_settle_sec=0.1,
    )
    assert total == 2
    assert mock_inbound.poll_once.call_count >= 3
    print("  ✔ Active conversation auto-pause & settle resumption passed")


def test_anti_bot_loop_guard():
    assert whatsapp_reactivation_agent._is_automated_bot_menu("Please select an option from above given choices!") is True
    assert whatsapp_reactivation_agent._is_automated_bot_menu("Welcome to Drs. Nicolas & Asp Centers, How can we help you today?") is True
    assert whatsapp_reactivation_agent._is_automated_bot_menu("Yes we are interested, tell me more about the free SEO") is False

    with tempfile.TemporaryDirectory() as tmpdir:
        sf = Path(tmpdir) / "listen_state.json"
        csv_f = Path(tmpdir) / "master_leads.csv"
        with patch.object(whatsapp_reactivation_agent, "DATA_DIR", Path(tmpdir)), \
             patch.object(whatsapp_reactivation_agent, "_get_omni_memory", return_value=None):
            sess = whatsapp_reactivation_agent.WhatsAppInboundSession(master_csv_path=csv_f)
            sess.state_file = sf

            mock_browser = MagicMock()
            mock_browser.page.is_closed.return_value = False
            mock_browser.get_dm_chats_snapshot.return_value = [{
                "chat_id": "97143400900@c.us",
                "phone": "97143400900",
                "title": "Oval Dental Clinic",
                "unread_count": 1,
                "latest_msg_id": "m2",
                "latest_from_me": False,
                "last_msg_t": 9999999999,
            }]
            mock_browser.open_chat_by_id.return_value = True
            mock_browser.get_conversation_history.return_value = [
                {"id": "m1", "sender": "assistant", "text": "Hi Oval Dental..."},
                {"id": "m2", "sender": "user", "text": "Please select an option from above given choices!"},
            ]
            replied = sess.poll_once(mock_browser)
            assert replied == 0
            assert mock_browser.send_text_message.call_count == 0
            assert "97143400900@c.us" in sess.bot_muted_chats
    print("  ✔ Anti-bot-loop & automated clinic menu guard passed")


if __name__ == "__main__":
    print("Running 6-Hour Dual-Track One-Click WhatsApp Agent Test Suite...")
    test_presets_and_country_inference()
    test_real_website_classification()
    test_phone_normalization_and_cleaning()
    test_html_enrichment_extraction()
    test_dual_track_openers_and_audit_trigger()
    test_online_presence_audit_both_segments()
    test_local_csv_store_atomic_dedupe_and_phone_lookup()
    test_full_dual_track_pipeline_and_interleaved_replies()
    test_schedule_time_parsing()
    test_pause_for_active_conversations()
    test_anti_bot_loop_guard()
    print("=== ALL 6-HOUR DUAL-TRACK ONE-CLICK AGENT TESTS PASSED ===")
