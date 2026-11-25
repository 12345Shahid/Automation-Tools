#!/usr/bin/env python3
"""
CEO Autonomous Outreach & Revenue Optimization Agent (ceo_outreach_agent.py)

Ingests decision-maker leads (Apollo CSV, B2B lists, or CRM exports),
verifies email deliverability via DNS MX records & normalizes phone numbers to WhatsApp E.164,
analyzes the company for ad spend & conversion leaks, generates a unified 4-pillar value-first pitch,
and dispatches cold emails or queues WhatsApp voice calls.
"""

import argparse
import csv
import datetime
import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.prompt import Confirm, Prompt
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn

# Core modules
from src.apollo_parser import ApolloLeadParser
from src.apollo_scraper import ApolloApiClient, ApolloChromeBrowserScraper
from src.contact_verifier import ContactVerifier
from src.company_audit_analyzer import CompanyAuditAnalyzer
from src.unified_pitch_generator import UnifiedPitchGenerator
from src.email_sender import EmailSender

console = Console()
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


class CEOOutreachPipeline:
    """End-to-end pipeline orchestrating lead ingestion, verification, audit, pitch generation, and dispatch."""

    def __init__(self, serper_key: Optional[str] = None):
        self.verifier = ContactVerifier()
        self.auditor = CompanyAuditAnalyzer(serper_api_key=serper_key)
        self.pitch_gen = UnifiedPitchGenerator()
        self.email_sender = EmailSender()

    def process_leads(
        self,
        file_path: Optional[Path] = None,
        leads_list: Optional[List[Dict[str, Any]]] = None,
        max_leads: Optional[int] = None,
        skip_audit: bool = False
    ) -> List[Dict[str, Any]]:
        """Executes full pipeline across ingested leads."""
        if leads_list is not None:
            raw_leads = leads_list
            source_desc = f"Direct Apollo Ingestion ({len(raw_leads)} leads)"
        elif file_path:
            console.print(Panel(
                f"[bold cyan]📥 Loading Leads from:[/bold cyan] {file_path.name}\n"
                f"[white]Format:[/white] Apollo CSV / B2B Contact Export",
                border_style="cyan"
            ))
            raw_leads = ApolloLeadParser.parse_file(file_path)
            source_desc = file_path.name
        else:
            raise ValueError("Either file_path or leads_list must be provided")

        if max_leads:
            raw_leads = raw_leads[:max_leads]

        total = len(raw_leads)
        console.print(f"[green]✔ Ingested [bold]{total}[/bold] unique contacts from {source_desc}[/green]\n")

        processed = []

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            TimeElapsedColumn(),
            console=console
        ) as progress:
            task = progress.add_task("[cyan]Verifying & Auditing Leads...", total=total)

            for idx, lead in enumerate(raw_leads):
                lead_name = lead.get("full_name") or lead.get("first_name", "Lead")
                company = lead.get("company", "Company")
                progress.update(task, description=f"[cyan]Analyzing ({idx+1}/{total}): [bold]{company}[/bold] ({lead_name})")

                # Step 1: Verify Contacts
                email = lead.get("email")
                phone = lead.get("phone")
                country = lead.get("country") or "US"

                contact_info = self.verifier.verify_lead_contact(email, phone=phone, country_hint=country)

                # Step 2: Digital Footprint & Ad Spend Leak Audit
                audit_info = {}
                if not skip_audit:
                    audit_info = self.auditor.conduct_full_audit(lead)
                else:
                    audit_info = {
                        "primary_revenue_leak": "Dormant past customer leads sitting idle in CRM",
                        "has_ad_spend": False,
                        "ad_platforms": [],
                        "rating": "N/A",
                        "reviews_count": 0,
                        "top_insight": f"{company}'s digital operations"
                    }

                # Step 3: Unified 4-in-1 Pitch Generation
                pitches = self.pitch_gen.generate_all_pitches(lead, audit_info)

                enriched_record = {
                    "lead_id": lead.get("lead_id", f"lead_{idx+1:04d}"),
                    "lead": lead,
                    "contact_verification": contact_info,
                    "company_audit": audit_info,
                    "pitches": pitches,
                    "status": "ready" if contact_info["is_contactable"] else "invalid_contact"
                }

                processed.append(enriched_record)
                progress.advance(task)

        return processed

    def display_summary_table(self, processed_records: List[Dict[str, Any]]):
        """Displays summary statistics of verified contacts and leaks."""
        table = Table(title="📊 Lead Verification & Revenue Audit Summary", border_style="bright_blue")
        table.add_column("ID", style="cyan", width=10)
        table.add_column("Contact / Title", style="white")
        table.add_column("Company", style="bold yellow")
        table.add_column("Email Status", style="green")
        table.add_column("Phone / WhatsApp", style="magenta")
        table.add_column("Identified Leak", style="red")

        for rec in processed_records:
            lead = rec["lead"]
            c_ver = rec["contact_verification"]
            audit = rec["company_audit"]

            email_res = c_ver["email_verification"]
            if email_res["is_deliverable"]:
                email_status = f"✅ Valid ({email_res['mx_provider']})"
            else:
                email_status = f"❌ {email_res['reason'][:25]}..."

            phone_res = c_ver["phone_verification"]
            if phone_res["is_valid"]:
                phone_status = f"📱 {phone_res['e164']} (WA Ready)"
            else:
                phone_status = "⚠️ No Mobile"

            leak = audit.get("primary_revenue_leak", "N/A")
            if len(leak) > 40:
                leak = leak[:37] + "..."

            name_title = f"{lead.get('full_name')}\n[dim]{lead.get('title')}[/dim]"
            table.add_row(
                rec["lead_id"],
                name_title,
                lead.get("company", ""),
                email_status,
                phone_status,
                leak
            )

        console.print(table)

    def display_lead_preview(self, rec: Dict[str, Any]):
        """Renders comprehensive breakdown card for an individual lead."""
        lead = rec["lead"]
        c_ver = rec["contact_verification"]
        audit = rec["company_audit"]
        pitches = rec["pitches"]

        email_v = c_ver["email_verification"]
        phone_v = c_ver["phone_verification"]

        body_preview = (
            f"[bold underline cyan]CONTACT VERIFICATION[/bold underline cyan]\n"
            f"• Email: [bold]{lead.get('email') or 'N/A'}[/bold] -> "
            f"[{'green' if email_v['is_deliverable'] else 'red'}]{email_v['reason']}[/]\n"
            f"• Phone: [bold]{phone_v['e164'] or phone_v['phone_raw'] or 'N/A'}[/bold] -> "
            f"[{'green' if phone_v['is_valid'] else 'yellow'}]{phone_v['reason']}[/]\n"
            f"• WhatsApp URL: [link={phone_v['whatsapp_url']}]{phone_v['whatsapp_url'] or 'N/A'}[/link]\n\n"
            f"[bold underline yellow]COMPANY AUDIT & LEAK DIAGNOSTIC[/bold underline yellow]\n"
            f"• Active Ad Spend: [{'red' if audit.get('has_ad_spend') else 'dim white'}]{', '.join(audit.get('ad_platforms', [])) or 'No active ad pixels detected'}[/]\n"
            f"• Rating / Reviews: {audit.get('rating', 'N/A')} ({audit.get('reviews_count', 0)} reviews)\n"
            f"• Primary Leak: [bold red]{audit.get('primary_revenue_leak')}[/bold red]\n\n"
            f"[bold underline green]UNIFIED 4-IN-1 OUTREACH COPY[/bold underline green]\n"
            f"[bold white]Subject:[/bold white] {pitches.get('email_subject')}\n"
            f"[bold white]Cold Email Body:[/bold white]\n[italic dim]{pitches.get('email_body')}[/italic dim]\n\n"
            f"[bold white]WhatsApp Pitch:[/bold white]\n{pitches.get('whatsapp_text')}\n\n"
            f"[bold white]Sarah Phone Call Prompt (live_voice_agent):[/bold white]\n"
            f"[bold magenta]\"{pitches.get('voice_opening_script')}\"[/bold magenta]"
        )

        console.print(Panel(
            body_preview,
            title=f"🎯 Lead: {lead.get('full_name')} — {lead.get('company')}",
            border_style="cyan"
        ))

    def export_whatsapp_calling_queue(self, records: List[Dict[str, Any]], export_path: Path):
        """Exports verified phone numbers and personalized prompts for the WhatsApp calling agent."""
        queue_items = []
        for rec in records:
            p_res = rec["contact_verification"]["phone_verification"]
            if p_res["is_valid"]:
                lead = rec["lead"]
                pitches = rec["pitches"]
                queue_items.append({
                    "lead_id": rec["lead_id"],
                    "name": lead.get("full_name"),
                    "company": lead.get("company"),
                    "phone_e164": p_res["e164"],
                    "whatsapp_url": p_res["whatsapp_url"],
                    "voice_script": pitches.get("voice_opening_script"),
                    "whatsapp_text": pitches.get("whatsapp_text"),
                    "created_at": datetime.datetime.now().isoformat()
                })

        with open(export_path, "w", encoding="utf-8") as f:
            json.dump(queue_items, f, indent=2)

        # Also write CSV format
        csv_path = export_path.with_suffix(".csv")
        if queue_items:
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(queue_items[0].keys()))
                writer.writeheader()
                writer.writerows(queue_items)

        console.print(f"[bold green]✔ Exported {len(queue_items)} verified WhatsApp calling targets to:[/bold green] {export_path.name}")

    def export_master_results(self, records: List[Dict[str, Any]], export_path: Path):
        """Saves entire enriched dataset with verification, audits, and pitches."""
        with open(export_path, "w", encoding="utf-8") as f:
            json.dump(records, f, indent=2)

        csv_path = export_path.with_suffix(".csv")
        flat_rows = []
        for r in records:
            lead = r["lead"]
            c_ver = r["contact_verification"]
            audit = r["company_audit"]
            pitches = r["pitches"]
            flat_rows.append({
                "lead_id": r["lead_id"],
                "full_name": lead.get("full_name"),
                "first_name": lead.get("first_name"),
                "title": lead.get("title"),
                "company": lead.get("company"),
                "email": lead.get("email"),
                "email_deliverable": c_ver["email_verification"]["is_deliverable"],
                "email_score": c_ver["email_verification"]["score"],
                "mx_provider": c_ver["email_verification"]["mx_provider"],
                "phone_e164": c_ver["phone_verification"]["e164"],
                "whatsapp_url": c_ver["phone_verification"]["whatsapp_url"],
                "has_ad_spend": audit.get("has_ad_spend", False),
                "ad_platforms": ", ".join(audit.get("ad_platforms", [])),
                "primary_leak": audit.get("primary_revenue_leak", ""),
                "email_subject": pitches.get("email_subject", ""),
                "email_body": pitches.get("email_body", ""),
                "whatsapp_text": pitches.get("whatsapp_text", ""),
                "voice_opening_script": pitches.get("voice_opening_script", "")
            })

        if flat_rows:
            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=list(flat_rows[0].keys()))
                writer.writeheader()
                writer.writerows(flat_rows)

        console.print(f"[bold green]✔ Saved master results to:[/bold green] {export_path.name} & {csv_path.name}")

    def dispatch_email_campaign(self, records: List[Dict[str, Any]], delay_range: tuple = (8, 14)):
        """Dispatches verified personalized emails via SMTP with safety delays."""
        deliverable_leads = [
            r for r in records
            if r["contact_verification"]["email_verification"]["is_deliverable"]
        ]

        if not deliverable_leads:
            console.print("[yellow]⚠️ No deliverable email addresses found to dispatch.[/yellow]")
            return

        console.print(Panel(
            f"[bold yellow]🚀 Initiating Automated Cold Email Dispatch[/bold yellow]\n"
            f"Deliverable Recipients: [bold cyan]{len(deliverable_leads)}[/bold cyan]\n"
            f"Sender: {self.email_sender.sender_name} <{self.email_sender.sender_email}>\n"
            f"Anti-Spam Delay: {delay_range[0]}s – {delay_range[1]}s between dispatches",
            border_style="yellow"
        ))

        # Test SMTP connection first
        ok, msg = self.email_sender.test_connection()
        if not ok:
            console.print(f"[bold red]❌ SMTP Connection Failed:[/bold red] {msg}")
            return

        sent_count = 0
        skipped_count = 0

        for idx, rec in enumerate(deliverable_leads):
            lead = rec["lead"]
            email = lead.get("email")
            pitches = rec["pitches"]
            subject = pitches.get("email_subject")
            body = pitches.get("email_body")

            if self.email_sender.is_already_sent(email):
                console.print(f"[dim]⏩ Skipping {email} (already emailed previously)[/dim]")
                skipped_count += 1
                continue

            console.print(f"[cyan]📤 ({idx+1}/{len(deliverable_leads)}) Dispatching to {email}...[/cyan]")
            res = self.email_sender.send_email(to_email=email, subject=subject, body_text=body)

            if res.get("status") == "sent":
                console.print(f"[green]✔ Sent successfully to {email}[/green]")
                sent_count += 1
            else:
                console.print(f"[red]❌ Error sending to {email}: {res.get('message')}[/red]")

            # Pause between emails to protect sender domain reputation
            if idx < len(deliverable_leads) - 1:
                wait_sec = random.randint(*delay_range) if 'random' in globals() else 10
                console.print(f"[dim]⏳ Waiting {wait_sec}s for deliverability hygiene...[/dim]")
                time.sleep(wait_sec)

        console.print(Panel(
            f"[bold green]✅ Campaign Dispatch Completed![/bold green]\n"
            f"Sent: [bold]{sent_count}[/bold] | Skipped: [bold]{skipped_count}[/bold]",
            border_style="green"
        ))


def main():
    parser = argparse.ArgumentParser(description="CEO Autonomous Outreach & Revenue Optimization Agent")
    parser.add_argument("--input", "-i", type=str, default=None, help="Path to input Apollo CSV, contact list, or JSON")
    parser.add_argument("--apollo-search", type=str, default=None, help="Query Apollo API for CEOs with keywords (e.g. 'roofing', 'dental')")
    parser.add_argument("--scrape-apollo-browser", action="store_true", help="Scrape contacts from active Apollo.io tab in Chrome (port 9222)")
    parser.add_argument("--location", type=str, default="United States", help="Location filter for Apollo search")
    parser.add_argument("--max", "-m", type=int, default=None, help="Limit number of leads to process")
    parser.add_argument("--dry-run", action="store_true", help="Preview verifications, audits, and pitches without sending")
    parser.add_argument("--send-emails", action="store_true", help="Dispatch personalized emails via SMTP")
    parser.add_argument("--skip-audit", action="store_true", help="Skip website and Serper crawl (faster test)")
    parser.add_argument("--interactive", action="store_true", help="Interactive step-by-step confirmation mode")

    args = parser.parse_args()

    console.print(Panel(
        f"[bold cyan]⚡ CEO Autonomous Outreach & Revenue Optimization Agent[/bold cyan]\n"
        f"[white]Pillars:[/white] Apollo Extraction • Ad Spend Audit • Lead Reactivation • 24/7 AI WhatsApp",
        border_style="bright_magenta"
    ))

    pipeline = CEOOutreachPipeline()
    direct_leads = None
    input_file = None

    if args.apollo_search:
        console.print(f"[cyan]🔍 Querying Apollo API for CEOs in [bold]{args.apollo_search}[/bold] ({args.location})...[/cyan]")
        apollo_client = ApolloApiClient()
        if not apollo_client.is_configured():
            console.print("[bold red]❌ APOLLO_API_KEY is not set in .env[/bold red]\nPlease add APOLLO_API_KEY=your_key to .env or pass an Apollo CSV via --input")
            sys.exit(1)
        count = args.max or 10
        direct_leads = apollo_client.search_leads(keywords=args.apollo_search, location=args.location, count=count)
    elif args.scrape_apollo_browser:
        console.print("[cyan]🌐 Connecting to Chrome (port 9222) to scrape active Apollo.io tab...[/cyan]")
        scraper = ApolloChromeBrowserScraper()
        try:
            direct_leads = scraper.scrape_active_apollo_tab()
        except Exception as e:
            console.print(f"[bold red]❌ Browser scraping failed:[/bold red] {e}")
            sys.exit(1)
    else:
        file_arg = args.input or "recipients.csv"
        input_file = Path(file_arg)
        if not input_file.exists():
            alt_path = DATA_DIR / file_arg
            if alt_path.exists():
                input_file = alt_path
            else:
                console.print(f"[bold red]❌ Input file not found:[/bold red] {input_file}")
                sys.exit(1)

    records = pipeline.process_leads(file_path=input_file, leads_list=direct_leads, max_leads=args.max, skip_audit=args.skip_audit)

    if not records:
        console.print("[yellow]No leads processed.[/yellow]")
        return

    # Display Summary
    pipeline.display_summary_table(records)

    # Preview First 2 Leads
    preview_count = min(2, len(records))
    console.print(f"\n[bold cyan]🔍 Detailed Preview of Sample Pitch(es):[/bold cyan]\n")
    for r in records[:preview_count]:
        pipeline.display_lead_preview(r)

    # Auto-export Master Dataset & WhatsApp Queue
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    results_path = DATA_DIR / f"ceo_outreach_results_{timestamp}.json"
    queue_path = DATA_DIR / f"whatsapp_calling_queue_{timestamp}.json"

    pipeline.export_master_results(records, results_path)
    pipeline.export_whatsapp_calling_queue(records, queue_path)

    # Dispatch logic
    if args.send_emails:
        if args.dry_run:
            console.print("[yellow]⚠️ --dry-run is active. Skipping live email dispatch.[/yellow]")
        elif args.interactive:
            if Confirm.ask("\n[bold yellow]Ready to dispatch emails to verified recipients via SMTP?[/bold yellow]"):
                pipeline.dispatch_email_campaign(records)
        else:
            pipeline.dispatch_email_campaign(records)
    elif args.interactive:
        if Confirm.ask("\n[bold yellow]Would you like to dispatch cold emails to verified recipients now?[/bold yellow]"):
            pipeline.dispatch_email_campaign(records)
    else:
        console.print(
            "\n[dim]Tip: Pass [bold]--send-emails[/bold] to dispatch outreach emails, or pass [bold]--interactive[/bold] for step-by-step confirmation.[/dim]"
        )


if __name__ == "__main__":
    main()
