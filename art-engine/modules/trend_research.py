"""Module 1: Trend Research Engine.

Selects top daily art niches using seasonal weighting, 7-day rotation history,
and Google Gemini trend reasoning (with deterministic offline fallback).
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from modules import gemini_client

logger = logging.getLogger("art_engine.trend_research")

ENGINE_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_HISTORY_PATH = ENGINE_ROOT / "logs" / "niche_history.json"

SEASONAL_BOOSTS = {
    (11, 12, 1): {
        "keywords": ("christmas", "winter", "misty", "cozy", "night", "nordic", "barn", "forest"),
        "preferred_styles": ["antique oil painting", "vintage etching", "warm watercolor"],
        "season": "winter",
    },
    (2, 3, 4, 5): {
        "keywords": ("floral", "peony", "botanical", "cherry", "butterfly", "lavender", "meadow", "zen"),
        "preferred_styles": ["ethereal watercolor", "vintage botanical illustration", "impressionist painting"],
        "season": "spring",
    },
    (6, 7, 8): {
        "keywords": ("coastal", "seascape", "tropical", "palm", "coral", "desert", "underwater", "sunrise"),
        "preferred_styles": ["modern gouache", "sunlit oil painting", "minimalist fine art"],
        "season": "summer",
    },
    (9, 10): {
        "keywords": ("autumn", "mushroom", "forest", "rustic", "barn", "gold", "map", "countryside"),
        "preferred_styles": ["antique oil painting", "heritage botanical print", "textured impasto"],
        "season": "autumn",
    },
}

DEFAULT_STYLE_MAP = {
    "Misty Countryside": "antique oil painting",
    "Vintage Christmas": "vintage oil illustration",
    "Japanese Zen Garden": "ink wash watercolor",
    "Boho Wildflowers": "minimalist botanical watercolor",
    "Abstract Gold Geometric": "textured gold leaf modern art",
    "Coastal Seascape": "impressionist coastal oil painting",
    "Autumn Forest Path": "warm oil landscape painting",
    "Nordic Minimalist": "scandinavian matte gouache",
    "Victorian Botanical": "vintage naturalist illustration",
    "Celestial Moon Phase": "gold foil dark engraving",
    "Desert Landscape": "midcentury warm gouache",
    "Mountain at Sunrise": "atmospheric oil painting",
    "Tropical Palm Leaf": "sunlit botanical watercolor",
    "Vintage World Map": "antique sepia cartography print",
    "Abstract Fluid Art": "modern gallery impasto",
    "Cherry Blossom": "japanese woodblock watercolor",
    "Scandinavian Folk Art": "matte nordic gouache",
    "Farmhouse Rooster": "rustic oil painting",
    "Rustic Barn Scene": "heritage pastoral oil painting",
    "Art Deco Architecture": "art deco architectural ink & gold",
    "Watercolor Butterfly": "delicate naturalist watercolor",
    "Vintage Mushroom Illustration": "vintage mycology field plate",
    "Retro Typewriter": "midcentury editorial gouache",
    "Geometric Wildlife Portrait": "modern faceted fine art",
    "Underwater Coral Reef": "luminous marine watercolor",
    "Night Sky Milky Way": "deep oil nocturnal landscape",
    "French Countryside Lavender": "provencal impressionist oil",
    "Antique Botanical Fern": "archival botanical engraving",
    "Peony Floral Study": "classical floral oil still life",
    "Impressionist Paris Street": "rainy evening impressionist oil",
}


def _current_season_meta(now: datetime) -> dict[str, Any]:
    for months, meta in SEASONAL_BOOSTS.items():
        if now.month in months:
            return meta
    return {"keywords": (), "preferred_styles": ["antique oil painting"], "season": "neutral"}


def load_niche_history(history_path: Path = DEFAULT_HISTORY_PATH) -> list[dict[str, str]]:
    """Load prior niche selection history."""
    if not history_path.exists():
        return []
    try:
        with open(history_path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except Exception as exc:
        logger.warning("Could not read niche history (%s); starting fresh.", exc)
        return []


def record_niche_usage(
    niches: list[dict[str, Any]],
    history_path: Path = DEFAULT_HISTORY_PATH,
    now: datetime | None = None,
) -> None:
    """Append used niches to logs/niche_history.json for 7-day rotation tracking."""
    now = now or datetime.now()
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history = load_niche_history(history_path)
    cutoff = (now - timedelta(days=30)).isoformat()
    history = [h for h in history if h.get("used_at", "") >= cutoff]

    for item in niches:
        history.append(
            {
                "niche": item["niche"],
                "style": item.get("style", ""),
                "used_at": now.isoformat(timespec="seconds"),
            }
        )

    with open(history_path, "w", encoding="utf-8") as fh:
        json.dump(history, fh, indent=2)


def _filter_recent_niches(
    niche_pool: list[str],
    history: list[dict[str, str]],
    now: datetime,
    cooldown_days: int = 7,
) -> list[str]:
    cutoff = (now - timedelta(days=cooldown_days)).isoformat()
    recent = {h.get("niche", "").lower() for h in history if h.get("used_at", "") >= cutoff}
    eligible = [n for n in niche_pool if n.lower() not in recent]
    return eligible if eligible else list(niche_pool)


def _deterministic_rank(
    candidates: list[str],
    season_meta: dict[str, Any],
    count: int,
) -> list[dict[str, Any]]:
    scored: list[tuple[int, int, str]] = []
    kws = season_meta["keywords"]
    for idx, niche in enumerate(candidates):
        lower = niche.lower()
        score = sum(10 for kw in kws if kw in lower)
        # Rotate cleanly by day-of-year so consecutive days vary even inside the same season
        tie_breaker = (idx + datetime.now().timetuple().tm_yday) % max(len(candidates), 1)
        scored.append((-score, tie_breaker, niche))

    scored.sort()
    picks: list[dict[str, Any]] = []
    for _, _, niche in scored[:count]:
        style = DEFAULT_STYLE_MAP.get(niche, season_meta["preferred_styles"][0])
        picks.append(
            {
                "niche": niche,
                "style": style,
                "season": season_meta["season"],
                "orientation": "portrait",
                "source": "seasonal_rotation",
            }
        )
    return picks


def get_trending_niches(
    config: dict[str, Any],
    count: int = 3,
    history_path: Path = DEFAULT_HISTORY_PATH,
    now: datetime | None = None,
    record_usage: bool = False,
) -> list[dict[str, Any]]:
    """Return top trending niches from config pool, excluding last 7 days' picks."""
    now = now or datetime.now()
    niche_pool = config.get("niche_pool") or list(DEFAULT_STYLE_MAP.keys())
    default_orientation = config.get("default_orientation", "portrait")
    season_meta = _current_season_meta(now)

    history = load_niche_history(history_path)
    candidates = _filter_recent_niches(niche_pool, history, now)
    desired = max(1, min(count, len(niche_pool)))

    # If configured count exceeds unique pool, allow full pool replenishment
    if len(candidates) < desired:
        candidates = list(dict.fromkeys(candidates + niche_pool))

    prompt = (
        f"You are an ecommerce trend strategist for wall art and printable digital downloads "
        f"(Adobe Stock, Freepik, Creative Fabrica, Design Bundles).\n"
        f"Today's date is {now.strftime('%Y-%m-%d')} (current northern hemisphere season: {season_meta['season']}).\n"
        f"Choose exactly {desired} niches from the candidate list below that have the highest current buyer demand "
        f"and strong evergreen or seasonal gift/decor potential.\n"
        f"Candidate list: {json.dumps(candidates)}\n\n"
        f"Return ONLY valid JSON array of {desired} objects with keys:\n"
        f'[{{"niche": "<exact name from list>", "style": "<art medium e.g. antique oil painting, watercolor, minimalist gouache>", '
        f'"season": "{season_meta["season"]}", "orientation": "{default_orientation}"}}]'
    )

    picks: list[dict[str, Any]] = []
    raw_reply = gemini_client.generate_text(prompt, temperature=0.4, require_json=True)
    if raw_reply:
        try:
            parsed = gemini_client.extract_json_payload(raw_reply)
            if isinstance(parsed, list):
                valid_lookup = {c.lower(): c for c in candidates}
                seen: set[str] = set()
                for item in parsed:
                    if not isinstance(item, dict):
                        continue
                    niche_raw = str(item.get("niche", "")).strip()
                    matched = valid_lookup.get(niche_raw.lower())
                    if not matched or matched.lower() in seen:
                        continue
                    seen.add(matched.lower())
                    picks.append(
                        {
                            "niche": matched,
                            "style": str(
                                item.get("style") or DEFAULT_STYLE_MAP.get(matched, "antique oil painting")
                            ).strip(),
                            "season": str(item.get("season") or season_meta["season"]).strip(),
                            "orientation": str(item.get("orientation") or default_orientation).strip(),
                            "source": "gemini",
                        }
                    )
        except Exception as exc:
            logger.warning("Failed to parse Gemini trend response (%s); using seasonal rotation.", exc)

    if len(picks) < desired:
        fallback = _deterministic_rank(candidates, season_meta, desired)
        existing = {p["niche"].lower() for p in picks}
        for fb in fallback:
            if fb["niche"].lower() not in existing:
                fb["orientation"] = default_orientation
                picks.append(fb)
                existing.add(fb["niche"].lower())
            if len(picks) >= desired:
                break

    picks = picks[:desired]
    if record_usage and picks:
        record_niche_usage(picks, history_path=history_path, now=now)
    return picks
