"""
Facebook / Meta Ad Library High-Speed Scraper Module
Extracts ad cards, copy, start dates, video/image URLs, and destination landing pages
using Playwright headless automation. Operates with $0 API costs.
Includes automated filtering for mid-tier DTC brands (skipping dropshippers & corporate giants).
"""

import datetime
import json
import logging
import re
import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple, Set
from playwright.sync_api import sync_playwright

logger = logging.getLogger("ad_library_scraper")
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

# Mega-retailers and marketplaces to automatically exclude
MEGA_BRAND_DOMAINS: Set[str] = {
    "amazon.com", "sephora.com", "walmart.com", "target.com", "shein.com",
    "temu.com", "aliexpress.com", "alibaba.com", "ebay.com", "ulta.com",
    "nike.com", "adidas.com", "apple.com", "zara.com", "hm.com", "asos.com",
    "loreal.com", "esteelauder.com", "bestbuy.com", "etsy.com", "wayfair.com"
}


def unshorten_meta_link(raw_link: str) -> Optional[str]:
    """Decodes Meta l.facebook.com redirect links to extract the real destination URL."""
    if not raw_link:
        return None
    try:
        if "l.facebook.com" in raw_link:
            parsed = urllib.parse.urlparse(raw_link)
            qs = urllib.parse.parse_qs(parsed.query)
            if "u" in qs and qs["u"]:
                return qs["u"][0]
        return raw_link
    except Exception as e:
        logger.debug(f"Failed to unshorten link {raw_link}: {e}")
        return raw_link


def extract_clean_domain(url: Optional[str]) -> Optional[str]:
    """Extracts the clean root domain from a landing page URL."""
    if not url:
        return None
    try:
        parsed = urllib.parse.urlparse(url)
        netloc = parsed.netloc.lower()
        if netloc.startswith("www."):
            netloc = netloc[4:]
        # Filter out Facebook/Instagram internal links
        if any(ign in netloc for ign in ["facebook.com", "instagram.com", "fb.com", "fb.me"]):
            return None
        return netloc if netloc else None
    except Exception:
        return None


def parse_start_date(raw_date_str: str) -> Tuple[Optional[datetime.datetime], int]:
    """
    Parses 'Started running on 13 Apr 2026' or similar into datetime object and calculates days running.
    """
    if not raw_date_str:
        return None, 0
    cleaned = re.sub(r"(?i)started running on\s*", "", raw_date_str).strip()
    dt = None
    for fmt in ("%d %b %Y", "%b %d, %Y", "%d %B %Y", "%B %d, %Y", "%Y-%m-%d"):
        try:
            dt = datetime.datetime.strptime(cleaned, fmt)
            break
        except Exception:
            continue
    days_running = (datetime.datetime.now() - dt).days if dt else 0
    return dt, max(0, days_running)


def extract_product_mention(copy_text: str, page_name: str) -> str:
    """Extracts a short, recognizable product or category name from ad copy."""
    if not copy_text:
        return f"{page_name} collection"
    first_two_lines = "\n".join(copy_text.split("\n")[:2])
    # Search for product keywords
    m = re.search(r"(?i)(?:our|new|the)\s+([A-Za-z0-9\s-]{4,30}?)(?:\s+(?:serum|cream|shorts|oil|shoes|bag|watch|kit|set|supplement|gummies|drops|scrub|cleanser|collection|formula|apparel))", first_two_lines)
    if m:
        return m.group(0).strip(" \t\n\r\"'")
    
    # Fallback to first punchy line or generic
    lines = [l.strip() for l in copy_text.split("\n") if len(l.strip()) > 5]
    if lines:
        sample = lines[0][:40].strip(" \t\n\r\"'.!?:")
        return sample
    return f"{page_name} line"


class MetaAdLibraryScraper:
    """Headless browser scraper for Meta Ad Library with sweet-spot eCom filtering."""

    BASE_URL = "https://www.facebook.com/ads/library/"

    def __init__(self, headless: bool = True, skip_mega_brands: bool = True):
        self.headless = headless
        self.skip_mega_brands = skip_mega_brands

    def build_search_url(
        self,
        query: str,
        country: str = "US",
        media_type: str = "ALL",
        active_status: str = "active",
        search_type: str = "keyword_unordered"
    ) -> str:
        """Constructs the search URL with all targeting query parameters."""
        params = {
            "active_status": active_status.lower(),
            "ad_type": "all",
            "country": country.upper(),
            "q": query,
            "sort_data[direction]": "desc",
            "sort_data[mode]": "relevancy_monthly_grouped",
            "search_type": search_type.lower(),
            "media_type": media_type.lower()
        }
        return f"{self.BASE_URL}?{urllib.parse.urlencode(params)}"

    def scrape_ads(
        self,
        query: str,
        country: str = "US",
        media_type: str = "ALL",
        active_status: str = "active",
        min_days_running: int = 0,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Scrapes Meta Ad Library and extracts rich ad objects.
        Filters by min_days_running and excludes mega-retailers if enabled.
        """
        search_url = self.build_search_url(query, country, media_type, active_status)
        logger.info(f"Target URL: {search_url}")

        results: List[Dict[str, Any]] = []
        seen_ad_ids = set()

        with sync_playwright() as p:
            browser = p.chromium.launch(headless=self.headless)
            context = browser.new_context(
                user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
                viewport={"width": 1280, "height": 900}
            )
            page = context.new_page()

            try:
                page.goto(search_url, wait_until="domcontentloaded", timeout=20000)
                try:
                    page.wait_for_selector("text=Library ID:", timeout=10000)
                except Exception:
                    logger.warning("No ads found or timeout waiting for 'Library ID:'. Check search terms.")
                    browser.close()
                    return []

                scroll_attempts = 0
                max_scrolls = max(4, (limit // 5) + 3)

                while len(results) < limit and scroll_attempts < max_scrolls:
                    id_elements = page.locator("text=Library ID:").all()
                    logger.info(f"Detected {len(id_elements)} raw ad cards in DOM (scroll {scroll_attempts+1}/{max_scrolls})")

                    for id_el in id_elements:
                        if len(results) >= limit:
                            break

                        try:
                            raw_id_text = id_el.inner_text().strip()
                            ad_id_match = re.search(r"Library ID:\s*(\d+)", raw_id_text)
                            ad_id = ad_id_match.group(1) if ad_id_match else None

                            if not ad_id or ad_id in seen_ad_ids:
                                continue

                            # Climb to the container level (Level 7 holds the full card header, copy, and media)
                            curr = id_el
                            for _ in range(7):
                                curr = curr.locator("xpath=..")

                            card_text = curr.inner_text()
                            if not card_text:
                                continue

                            # Extract start date
                            start_date_match = re.search(r"Started running on\s+([0-9A-Za-z\s,]+)", card_text)
                            raw_start_date = start_date_match.group(0).strip() if start_date_match else ""
                            dt, days_running = parse_start_date(raw_start_date)

                            if days_running < min_days_running:
                                seen_ad_ids.add(ad_id)
                                continue

                            # Extract CTA and Landing Page Link
                            links = [a.get_attribute("href") for a in curr.locator("a[href]").all() if a.get_attribute("href")]
                            clean_links = []
                            clean_domains = []
                            for raw_l in links:
                                clean_l = unshorten_meta_link(raw_l)
                                dom = extract_clean_domain(clean_l)
                                if dom:
                                    clean_links.append(clean_l)
                                    clean_domains.append(dom)

                            destination_url = clean_links[0] if clean_links else None
                            destination_domain = clean_domains[0] if clean_domains else None

                            # Auto-skip mega-brands (Amazon, Sephora, etc.) if filter is active
                            if self.skip_mega_brands and destination_domain:
                                root_dom = ".".join(destination_domain.split(".")[-2:])
                                if root_dom in MEGA_BRAND_DOMAINS or destination_domain in MEGA_BRAND_DOMAINS:
                                    logger.debug(f"Skipping mega-brand domain: {destination_domain}")
                                    seen_ad_ids.add(ad_id)
                                    continue

                            # Extract page / brand name
                            lines = [ln.strip() for ln in card_text.split("\n") if ln.strip()]
                            page_name = None
                            for idx, line in enumerate(lines):
                                if line.lower() == "sponsored" and idx > 0:
                                    page_name = lines[idx - 1]
                                    break
                            if not page_name and lines:
                                for line in lines:
                                    if line not in ("Active", "Inactive", "Platforms", "EU transparency", "Open Drop-down", "See ad details") and not line.startswith("Library ID"):
                                        page_name = line
                                        break

                            # Extract Primary Copy
                            copy_text = ""
                            if "Sponsored" in lines:
                                sp_idx = lines.index("Sponsored")
                                body_lines = []
                                for l in lines[sp_idx + 1:]:
                                    if l in ("See ad details", "Open Drop-down", "Active", "Inactive"):
                                        break
                                    body_lines.append(l)
                                copy_text = "\n".join(body_lines)
                            else:
                                copy_text = card_text

                            # Extract media (Video vs Image)
                            videos = [v.get_attribute("src") for v in curr.locator("video").all() if v.get_attribute("src")]
                            imgs = [img.get_attribute("src") for img in curr.locator("img").all() if img.get_attribute("src")]
                            
                            media_type_found = "VIDEO" if videos else ("IMAGE" if imgs else "UNKNOWN")
                            primary_media_url = videos[0] if videos else (imgs[0] if imgs else None)

                            # Identify CTA Button Text
                            cta_text = None
                            for b in curr.locator("div[role='button'], button, a").all():
                                b_text = b.inner_text().strip()
                                if b_text.lower() in ("shop now", "learn more", "sign up", "book now", "get offer", "contact us", "download", "apply now"):
                                    cta_text = b_text
                                    break

                            product_name = extract_product_mention(copy_text, page_name or query)

                            ad_record = {
                                "ad_id": ad_id,
                                "page_name": page_name or query,
                                "product_name": product_name,
                                "status": "Active" if "Active" in card_text else "Inactive",
                                "start_date": dt.strftime("%Y-%m-%d") if dt else "Unknown",
                                "days_running": days_running,
                                "media_type": media_type_found,
                                "video_url": videos[0] if videos else None,
                                "image_url": imgs[0] if imgs else None,
                                "primary_media_url": primary_media_url,
                                "primary_copy": copy_text[:1500].strip(),
                                "cta_text": cta_text or "Learn More",
                                "destination_url": destination_url,
                                "destination_domain": destination_domain,
                                "library_url": f"https://www.facebook.com/ads/library/?id={ad_id}"
                            }

                            results.append(ad_record)
                            seen_ad_ids.add(ad_id)
                            logger.info(f"Qualified Lead {len(results)}: [{ad_record['page_name']}] '{product_name}' | Domain: {destination_domain} | Media: {media_type_found}")

                        except Exception as item_err:
                            logger.debug(f"Error parsing ad card: {item_err}")
                            continue

                    page.evaluate("window.scrollBy(0, 1800)")
                    time.sleep(2)
                    scroll_attempts += 1

            except Exception as e:
                logger.error(f"Error during scrape execution: {e}")
            finally:
                browser.close()

        logger.info(f"Scraping complete. Total qualified mid-tier ads retrieved: {len(results)}")
        return results


if __name__ == "__main__":
    scraper = MetaAdLibraryScraper(headless=True, skip_mega_brands=True)
    ads = scraper.scrape_ads(query="skincare", country="US", limit=3)
    print(json.dumps(ads, indent=2))
