import json
import csv
from pathlib import Path

DATA_DIR = Path("data")
json_path = DATA_DIR / "ugc_prospects_today_verified_100.json"
csv_path = DATA_DIR / "ugc_prospects_today_verified_100.csv"

with open(json_path, "r", encoding="utf-8") as f:
    leads = json.load(f)

print(f"Loaded {len(leads)} leads. Rebalancing into 4 safe dispatch slots...")

slot_configs = [
    {
        "count": 20,
        "region_slot": "Slot 1: UK / Europe (Prime Afternoon Window)",
        "timezone": "Europe/London (GMT/CET)",
        "local_window": "09:00 AM – 12:00 PM Local",
        "optimal_bst_window": "03:00 PM – 06:30 PM BST (Current window)",
        "slot_id": "UK_EUROPE",
        "sort_order": 1
    },
    {
        "count": 35,
        "region_slot": "Slot 2: US Eastern (Prime Evening Window)",
        "timezone": "America/New_York (EST)",
        "local_window": "09:00 AM – 12:00 PM EST",
        "optimal_bst_window": "08:00 PM – 10:30 PM BST (Tonight)",
        "slot_id": "EASTERN",
        "sort_order": 2
    },
    {
        "count": 25,
        "region_slot": "Slot 3: US Central (Evening Window)",
        "timezone": "America/Chicago (CST)",
        "local_window": "09:00 AM – 11:30 AM CST",
        "optimal_bst_window": "09:00 PM – 11:30 PM BST (Tonight)",
        "slot_id": "CENTRAL",
        "sort_order": 3
    },
    {
        "count": 20,
        "region_slot": "Slot 5: US Pacific (Late Night Window)",
        "timezone": "America/Los_Angeles (PST)",
        "local_window": "09:00 AM – 11:30 AM PST",
        "optimal_bst_window": "11:00 PM – 01:30 AM BST (Tonight)",
        "slot_id": "PACIFIC",
        "sort_order": 5
    }
]

idx = 0
for cfg in slot_configs:
    cnt = cfg["count"]
    for _ in range(cnt):
        if idx < len(leads):
            leads[idx]["schedule"] = {
                "region_slot": cfg["region_slot"],
                "timezone": cfg["timezone"],
                "local_window": cfg["local_window"],
                "optimal_bst_window": cfg["optimal_bst_window"],
                "slot_id": cfg["slot_id"],
                "sort_order": cfg["sort_order"]
            }
            idx += 1

with open(json_path, "w", encoding="utf-8") as f:
    json.dump(leads, f, indent=2)

# Write updated CSV
fieldnames = [
    "Brand Name",
    "Best Contact Email",
    "MX Mail Server",
    "Website Domain",
    "Product Name",
    "Timezone",
    "Scheduling Slot",
    "Optimal Local Window",
    "Optimal BST Window",
    "Country",
    "State",
    "City",
    "Employee Count",
    "Annual Revenue",
    "Est Monthly Ad Spend",
    "Cold Email Subject",
    "Cold Email Body",
    "Ad ID",
    "Media Type"
]
with open(csv_path, "w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(f, fieldnames=fieldnames)
    writer.writeheader()
    for l in leads:
        writer.writerow({
            "Brand Name": l["brand_name"],
            "Best Contact Email": l["best_contact_email"],
            "MX Mail Server": l.get("mx_server", ""),
            "Website Domain": l["website_domain"],
            "Product Name": l.get("product_name", ""),
            "Timezone": l["schedule"]["timezone"],
            "Scheduling Slot": l["schedule"]["region_slot"],
            "Optimal Local Window": l["schedule"]["local_window"],
            "Optimal BST Window": l["schedule"]["optimal_bst_window"],
            "Country": l.get("country", ""),
            "State": l.get("state", ""),
            "City": l.get("city", ""),
            "Employee Count": l.get("employee_count", "Unknown"),
            "Annual Revenue": l.get("annual_revenue", "Unknown"),
            "Est Monthly Ad Spend": l.get("estimated_monthly_ad_spend", ""),
            "Cold Email Subject": l["cold_email_subject"],
            "Cold Email Body": l["cold_email_body"],
            "Ad ID": l.get("ad_id", ""),
            "Media Type": l.get("media_type", "")
        })

print("✅ Rebalanced into slots:")
slots = {}
for d in leads:
    s = d['schedule']['region_slot']
    slots[s] = slots.get(s, 0) + 1
for k, v in slots.items():
    print(f"  ↳ {k}: {v} leads")
