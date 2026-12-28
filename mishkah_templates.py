#!/usr/bin/env python3
"""
Mishkah AI — 100% LLM-Free Deterministic Multi-Variant Outreach Template Engine.

Generates natural, culturally tailored mosque outreach emails in English, German, and French
using pure Python deterministic hashing (zero OpenAI/Gemini/Claude/LLM dependencies, zero API cost).

Why multi-variant deterministic templates:
  - At 224 emails/day across 8 Gmail accounts, sending a single identical body creates a
    repetitive bulk-mail fingerprint.
  - Hashing the target key via SHA-256 deterministically selects across independent
    human-written variants (subject lines, openings, regional language-diversity hooks,
    product descriptions, QR-code explanations, CTAs, and sign-offs), producing thousands
    of natural combinations with zero hallucinations and zero LLM tokens.
"""

import hashlib
import re
from typing import Sequence, Tuple, TypeVar

T = TypeVar("T")

GENERIC_GEO_LABELS = {
    "",
    "europe",
    "asia",
    "africa",
    "americas",
    "north america",
    "south america",
    "latin america",
    "middle east",
    "world",
    "global",
    "international",
    "unknown",
}


def _clean_text(val: str) -> str:
    return re.sub(r"\s+", " ", (val or "").strip())


def _clean_geo(city: str, country: str) -> Tuple[str, str]:
    c = _clean_text(city)
    co = _clean_text(country)
    if c.lower() in GENERIC_GEO_LABELS:
        c = ""
    if co.lower() in GENERIC_GEO_LABELS:
        co = ""
    if c and co and c.lower() == co.lower():
        # Avoid treating a country name as a city
        c = ""
    return c, co


def _en_loc_clause(city: str, country: str) -> str:
    c, co = _clean_geo(city, country)
    if c:
        return f" in {c}"
    if co:
        if co.lower() in ("uk", "united kingdom", "uae", "united arab emirates", "netherlands", "philippines", "maldives", "bahamas", "seychelles"):
            return f" in the {co}"
        return f" in {co}"
    return ""


def _de_loc_clause(city: str, country: str) -> str:
    c, co = _clean_geo(city, country)
    if c:
        return f" in {c}"
    co_low = co.lower()
    if co_low in ("switzerland", "schweiz"):
        return " in der Schweiz"
    if co_low in ("austria", "österreich", "oesterreich"):
        return " in Österreich"
    if co_low in ("germany", "deutschland"):
        return " in Deutschland"
    if co_low in ("luxembourg", "luxemburg"):
        return " in Luxemburg"
    if co:
        return f" in {co}"
    return ""


def _fr_loc_clause(city: str, country: str) -> str:
    c, co = _clean_geo(city, country)
    if c:
        return f" à {c}"
    co_low = co.lower()
    fr_country_map = {
        "france": " en France",
        "belgium": " en Belgique",
        "belgique": " en Belgique",
        "switzerland": " en Suisse",
        "suisse": " en Suisse",
        "luxembourg": " au Luxembourg",
        "morocco": " au Maroc",
        "maroc": " au Maroc",
        "tunisia": " en Tunisie",
        "tunisie": " en Tunisie",
        "algeria": " en Algérie",
        "algérie": " en Algérie",
        "canada": " au Canada",
        "senegal": " au Sénégal",
        "sénégal": " au Sénégal",
    }
    if co_low in fr_country_map:
        return fr_country_map[co_low]
    if co:
        return f" ({co})"
    return ""


def _pick(options: Sequence[T], digest_int: int, shift_bits: int) -> T:
    return options[(digest_int >> shift_bits) % len(options)]


def _en_possessive_congregation(name: str) -> str:
    if len(name) <= 36 and not name.lower().endswith("s"):
        return f"{name}'s congregation"
    return name


def build_localized_pitch(
    name: str,
    city: str,
    country: str,
    lang: str = "en",
    seed_key: str = "",
    tourist_hook: str = "",
    entity_type: str = "mosque",
) -> Tuple[str, str]:
    """
    Generates culturally tailored Email #1 (zero pricing, free Friday Jumu'ah trial)
    using 100% deterministic multi-variant templates (zero LLMs).
    Serves as the primary zero-cost template engine AND automatic fallback when Gemini AI is unavailable.
    """
    clean_name = _clean_text(name) or "your mosque"
    key = (seed_key or f"{clean_name}|{city}|{country}|{lang}").strip().lower()
    h = int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16)

    lang_norm = (lang or "en").strip().lower()
    name_low = clean_name.lower()
    c_check = (country or "").strip().lower()
    # Rule-based multilingual refinement for multilingual countries (Switzerland, Belgium, Luxembourg, Canada, Europe)
    if lang_norm == "en" and c_check in ("switzerland", "schweiz", "germany", "austria", "luxembourg", "europe"):
        if any(w in name_low for w in ("moschee", "islamisches zentrum", "islamischer verein")):
            lang_norm = "de"
    if lang_norm == "en" and c_check in ("switzerland", "suisse", "belgium", "belgique", "luxembourg", "canada", "france", "morocco", "tunisia", "europe"):
        if any(w in name_low for w in ("mosquée", "mosquee", "centre islamique", "association islamique")):
            lang_norm = "fr"

    # -------------------------------------------------------------------------
    # GERMAN MULTI-VARIANT TEMPLATES
    # -------------------------------------------------------------------------
    if lang_norm == "de":
        loc = _de_loc_clause(city, country)
        subjects_de = [
            f"Live-Übersetzung der Freitagspredigt für {clean_name} (Kostenloser Test)",
            f"Mehrsprachige Khutbah-Live-Übersetzung für {clean_name} – Gratis Freitags-Test",
            f"Kurze Frage an den Vorstand von {clean_name} (Live-Khutbah-Übersetzung)",
            f"Khutbah in Echtzeit auf dem Smartphone für Besucher von {clean_name}",
        ]
        openings_de = [
            f"As-salamu alaykum liebes Team von {clean_name},\n\nich hoffe, diese Nachricht erreicht Sie und Ihre Gemeinde{loc} bei bester Gesundheit und im besten Iman.",
            f"As-salamu alaykum geehrter Vorstand und Team von {clean_name},\n\nich bete, dass es Ihnen und den Gemeindemitgliedern{loc} gesundheitlich und im Glauben bestens geht.",
            f"As-salamu alaykum liebe Verantwortliche von {clean_name},\n\nich hoffe, bei Ihnen und Ihrer Moscheegemeinde{loc} läuft alles wunderbar und gesegnet.",
        ]
        contexts_de = [
            f"Ich schreibe Ihnen, weil {clean_name} ein wichtiger Treffpunkt für vielfältige Familien, Jugendliche und internationale Besucher{loc} ist. Wenn Gemeindemitglieder Deutsch, Türkisch, Arabisch, Englisch, Bosnisch oder Urdu sprechen, ist es oft eine Herausforderung, dass jeder Besucher die Freitagspredigt (Khutbah) vollständig versteht.",
            f"Da {clean_name} jede Woche Menschen unterschiedlichster Herkunft, junge Generationen, Konvertiten und Gäste{loc} zum Freitagsgebet zusammenbringt, reicht eine einzelne Sprache bei der Khutbah oft nicht aus, um alle Herzen gleichermaßen zu erreichen.",
        ]
        solutions_de = [
            "Wir haben Mishkah AI speziell für Moscheen entwickelt: eine präzise KI-Live-Übersetzung der Khutbah (mit korrekter islamischer Fachterminologie) in über 30 Sprachen – direkt auf das Smartphone der Besucher oder auf Moschee-Bildschirme.\n\nBesucher scannen einfach einen QR-Code am Eingang, um die Live-Übersetzung mitzulesen oder über Kopfhörer anzuhören – komplett ohne Hardware-Installation und ohne Störung des Khatibs.",
            "Mit Mishkah AI haben wir eine speziell auf islamische Terminologie trainierte Echtzeit-Übersetzung für Moscheen geschaffen, die die Khutbah live in über 30 Sprachen auf die Smartphones der Gottesdienstbesucher oder auf Bildschirme überträgt.\n\nEin einfacher QR-Code-Scan am Eingang genügt: Es ist keinerlei zusätzliche Technik erforderlich und der Ablauf für den Imam bleibt völlig unverändert.",
            "Dafür haben wir Mishkah AI entwickelt: Während der Imam spricht, übersetzt das System die Khutbah live und terminologisch präzise in mehr als 30 Sprachen.\n\nGemeindemitglieder und Gäste scannen lediglich einen QR-Code mit ihrem Handy und lesen oder hören sofort in ihrer Muttersprache mit – ohne Hardware-Aufwand für Ihre Moschee.",
        ]
        ctas_de = [
            f"Gerne möchten wir {clean_name} einen komplett kostenlosen Test für ein kommendes Freitagsgebet (Dschumu'a) anbieten, damit Vorstand und Gemeinde es unverbindlich erleben können.\n\nHätten Sie Zeit für ein kurzes 10-Minuten-Gespräch oder eine kostenlose Live-Demo diesen Freitag?",
            f"Wir würden {clean_name} sehr gerne eine völlig kostenfreie Testrunde bei einem kommenden Freitagsgebet ermöglichen, damit Sie das Feedback Ihrer Gemeinde direkt sehen können.\n\nWären Sie offen für ein kurzes 10-minütiges Telefonat oder eine unverbindliche Freitags-Demo?",
            f"Um es Ihnen so einfach wie möglich zu machen, bieten wir {clean_name} einen 100 % kostenlosen Testlauf für ein Freitagsgebet an.\n\nPasst Ihnen diese Woche ein kurzer 10-Minuten-Austausch, damit wir Ihnen kurz zeigen können, wie es funktioniert?",
        ]
        closings_de = [
            "JazakAllahu Khayran,",
            "BarakAllahu feekum und herzliche Grüße,",
            "Mit besten Salam-Grüßen und JazakAllahu Khayran,",
        ]
        subject = _pick(subjects_de, h, 0)
        body = (
            f"{_pick(openings_de, h, 8)}\n\n"
            f"{_pick(contexts_de, h, 16)}\n\n"
            f"{_pick(solutions_de, h, 24)}\n\n"
            f"{_pick(ctas_de, h, 32)}\n\n"
            f"{_pick(closings_de, h, 40)}\n\n"
            "Shahid Hasan\nCo-Founder, Mishkah AI"
        )
        return subject, body

    # -------------------------------------------------------------------------
    # FRENCH MULTI-VARIANT TEMPLATES
    # -------------------------------------------------------------------------
    if lang_norm == "fr":
        loc = _fr_loc_clause(city, country)
        subjects_fr = [
            f"Traduction en direct de la Khutbah pour {clean_name} (Essai gratuit du vendredi)",
            f"Traduction multilingue en temps réel pour {clean_name} — Essai Jumu'ah offert",
            f"Question rapide pour l'équipe de {clean_name} (Khutbah en direct en +30 langues)",
            f"Aider tous les fidèles de {clean_name} à comprendre la Khutbah du vendredi",
        ]
        openings_fr = [
            f"As-salamu alaykum à toute l'équipe de {clean_name},\n\nJ'espère que ce message vous trouve, ainsi que votre communauté{loc}, en excellente santé et dans la meilleure foi.",
            f"As-salamu alaykum chers responsables de {clean_name},\n\nJe prie pour que vous et l'ensemble des fidèles de votre mosquée{loc} vous portiez à merveille.",
            f"As-salamu alaykum à la direction et à l'équipe de {clean_name},\n\nJ'espère que tout se passe pour le mieux au sein de votre communauté{loc}.",
        ]
        contexts_fr = [
            f"Je vous contacte car {clean_name} rassemble chaque semaine des familles, des jeunes, des convertis et des visiteurs d'horizons variés{loc}. Entre le français, l'arabe, l'anglais, le turc ou l'ourdou, permettre aux jeunes générations et aux non-arabophones de suivre pleinement la Khutbah du vendredi est souvent un véritable défi.",
            f"Chaque vendredi, {clean_name} accueille des fidèles locaux, des étudiants et des voyageurs internationaux{loc} parlant plusieurs langues. Offrir à chacun la possibilité de comprendre le rappel du Jumu'ah en temps réel renforce profondément le lien avec la mosquée.",
        ]
        solutions_fr = [
            "Nous avons créé Mishkah AI spécialement pour les mosquées : une traduction IA en temps réel de la Khutbah (respectant fidèlement la terminologie islamique) directement sur le téléphone des fidèles ou sur les écrans de la mosquée, dans plus de 30 langues.\n\nLes fidèles scannent simplement un QR code à l'entrée pour lire ou écouter la traduction en direct — aucune installation matérielle et aucune perturbation pour le Khatib.",
            "Pour répondre à ce besoin, nous avons développé Mishkah AI : un outil conçu pour les mosquées qui traduit la Khutbah en direct dans plus de 30 langues avec une grande précision sur le vocabulaire islamique.\n\nUn simple scan de QR code à l'entrée permet aux fidèles de suivre le sermon sur leur smartphone (texte ou audio), sans aucun équipement à installer pour votre équipe.",
            "Avec Mishkah AI, pendant que l'imam prononce la Khutbah, la traduction s'affiche et s'écoute instantanément en plus de 30 langues sur les téléphones des fidèles ou sur un écran.\n\nTout fonctionne via un simple QR code à l'entrée : zéro matériel requis et zéro changement pour l'imam.",
        ]
        ctas_fr = [
            f"Nous serions ravis d'offrir à {clean_name} un essai entièrement gratuit pour un prochain Jumu'ah afin que votre conseil et votre communauté puissent le tester concrètement.\n\nSeriez-vous disponible pour un bref échange de 10 minutes ou une démonstration gratuite ce vendredi ?",
            f"Nous aimerions proposer à {clean_name} un test 100 % gratuit lors d'une prochaine prière du vendredi, sans aucun engagement, pour que vos fidèles puissent l'expérimenter.\n\nAuriez-vous 10 minutes cette semaine pour un court appel de présentation ?",
            f"Pour vous permettre d'en juger sur place, nous offrons volontiers à {clean_name} une session d'essai gratuite lors d'un prochain vendredi.\n\nSeriez-vous ouvert à une courte démonstration de 10 minutes à votre convenance ?",
        ]
        closings_fr = [
            "JazakAllahu Khayran,",
            "BarakAllahu feekum et fraternelles salutations,",
            "Avec mes meilleures salutations et JazakAllahu Khayran,",
        ]
        subject = _pick(subjects_fr, h, 0)
        body = (
            f"{_pick(openings_fr, h, 8)}\n\n"
            f"{_pick(contexts_fr, h, 16)}\n\n"
            f"{_pick(solutions_fr, h, 24)}\n\n"
            f"{_pick(ctas_fr, h, 32)}\n\n"
            f"{_pick(closings_fr, h, 40)}\n\n"
            "Shahid Hasan\nCo-Founder, Mishkah AI"
        )
        return subject, body

    # -------------------------------------------------------------------------
    # ENGLISH MULTI-VARIANT TEMPLATES (9 Regional Diversity Profiles)
    # -------------------------------------------------------------------------
    loc = _en_loc_clause(city, country)
    poss_target = _en_possessive_congregation(clean_name)
    c_low = (country or "").strip().lower()

    if c_low in ("uae", "united arab emirates", "qatar", "bahrain", "oman", "kuwait", "saudi arabia", "jordan"):
        region_contexts = [
            f"I am reaching out because {clean_name} welcomes a wonderfully diverse Jumu'ah congregation{loc}—including local worshippers, expat professionals, and international visitors. When the Friday Khutbah is delivered in Arabic while many attendees speak English, Urdu, Malayalam, Bengali, Bahasa, Tagalog, or Turkish, helping every row understand the reminder in real time makes a huge impact.",
            f"Every Friday, {clean_name} brings together local residents, expat families, and international guests{loc} from dozens of linguistic backgrounds. Bridging Arabic with English, Urdu, Malayalam, Bengali, Bahasa, Tagalog, and Turkish during Jumu'ah lets every worshipper connect deeply with the Khutbah.",
        ]
        target_langs = "English, Urdu, Malayalam, Bengali, Bahasa, Tagalog, Turkish, French, and more"
    elif c_low == "malaysia":
        if entity_type in ("committee", "council"):
            region_contexts = [
                f"I am reaching out to {clean_name} because mosques{loc} welcome thousands of international Muslim tourists, travellers, students, and expats every week. When the Friday Khutbah is delivered in Bahasa Melayu, visiting worshippers from the Middle East, Europe, South Asia, China, and across the world often struggle to follow the message in real time.",
                f"Every Friday, the mosques under {clean_name}{loc} host both local Malaysian families and large numbers of international Muslim tourists and guests. Helping visiting Muslims follow the Bahasa Melayu Khutbah live in their own language makes their Jumu'ah experience deeply memorable.",
            ]
        else:
            region_contexts = [
                f"I am reaching out because {clean_name} is a cherished destination{loc} for both local worshippers and international Muslim tourists, travellers, and expat families. When the Friday Khutbah is delivered in Bahasa Melayu, international guests speaking English, Arabic, Urdu, Bengali, Turkish, Mandarin, or Tamil often miss the full message.",
                f"Because {clean_name}{loc} welcomes local congregants alongside international Muslim tourists and visitors from around the world, offering real-time Khutbah translation alongside the Bahasa Melayu sermon makes every visiting Muslim feel immediately at home.",
            ]
        target_langs = "English, Arabic, Bahasa, Urdu, Bengali, Mandarin, Tamil, Turkish, French, and more"
    elif c_low == "thailand":
        if entity_type in ("committee", "council"):
            region_contexts = [
                f"I am reaching out to {clean_name} because mosques{loc} welcome a huge number of international Muslim tourists every week—especially travellers from Malaysia, Indonesia, the Middle East, Europe, and South Asia. When the Friday Khutbah is delivered in Thai, visiting Muslim tourists rarely understand the reminder unless live translation is available.",
                f"With Thailand's booming halal tourism{loc}, mosques overseen by {clean_name} regularly host international Muslim visitors alongside local Thai worshippers. Bridging the Thai Friday Khutbah into Arabic, English, Bahasa, Urdu, and Turkish in real time makes Jumu'ah truly welcoming for every guest.",
            ]
        else:
            region_contexts = [
                f"I am reaching out because {clean_name}{loc} serves both local Thai Muslims and a large flow of international Muslim tourists and expats. When the Friday Khutbah is delivered in Thai while visitors speak English, Arabic, Bahasa Melayu/Indonesia, Urdu, Bengali, or Turkish, live translation lets every guest connect deeply with Jumu'ah.",
                f"At {clean_name}{loc}, Friday prayer brings together the local community and international Muslim travellers from across Asia, the Gulf, and Europe—making real-time Khutbah translation across 30+ languages extraordinarily impactful.",
            ]
        target_langs = "Thai, English, Arabic, Bahasa Melayu, Indonesian, Urdu, Turkish, Mandarin, and more"
    elif c_low == "maldives":
        if entity_type in ("committee", "council"):
            region_contexts = [
                f"I am reaching out to {clean_name} because mosques{loc} welcome growing numbers of international Muslim tourists and guesthouse visitors alongside the local Maldivian community. When the Friday Khutbah is delivered in Dhivehi, international Muslim guests from the Middle East, Europe, Southeast Asia, and South Asia would love to follow the sermon in real time.",
                f"As halal tourism continues to grow{loc}, the mosques under {clean_name} serve both local residents and visiting Muslim travellers from around the world. Bridging the Dhivehi Friday Khutbah live into English, Arabic, Bahasa, Urdu, Turkish, and French turns Jumu'ah into an unforgettable experience for visitors.",
            ]
        else:
            region_contexts = [
                f"I am reaching out because {clean_name}{loc} welcomes both local Maldivian worshippers and international Muslim tourists visiting the islands. While the Friday Khutbah is delivered in Dhivehi, helping visiting Muslims follow live in English, Arabic, Bahasa, Urdu, and French creates an extraordinary Jumu'ah experience.",
                f"Because {clean_name}{loc} hosts local residents alongside international Muslim travellers and resort/guesthouse visitors, making the Dhivehi Friday Khutbah accessible live in 30+ languages lets every guest benefit fully from Jumu'ah.",
            ]
        target_langs = "English, Arabic, Bahasa, Urdu, Bengali, Turkish, French, German, and more"
    elif c_low in ("singapore", "brunei", "indonesia"):
        region_contexts = [
            f"I am reaching out because {clean_name} welcomes both local worshippers and many international Muslim travellers, university students, and expat residents{loc}. With congregants speaking Bahasa, English, Arabic, Tamil, Bengali, Urdu, and Mandarin, helping visitors and non-local speakers follow every Friday Khutbah deepens the whole community's connection.",
            f"Because {clean_name} serves local families alongside international Muslim tourists, students, and expat professionals{loc}, a single Khutbah language often cannot reach attendees who speak English, Arabic, Bahasa, Tamil, Urdu, Bengali, or Mandarin.",
        ]
        target_langs = "English, Arabic, Bahasa, Mandarin, Tamil, Urdu, Bengali, and more"
    elif c_low in ("japan", "south korea", "korea", "taiwan", "philippines", "vietnam", "cambodia"):
        region_contexts = [
            f"I am reaching out because {clean_name} is a vital spiritual home{loc} for local Muslims alongside international Muslim tourists, students, and expat families from around the world. When one congregation brings together local speakers with Bahasa, English, Arabic, Urdu, Bengali, and Turkish speakers, no single language can reach every worshipper during Jumu'ah.",
            f"At {clean_name}{loc}, Friday prayer naturally unites local Muslims with international travellers, exchange students, and expat residents speaking Bahasa, English, Arabic, Urdu, Turkish, and local Asian languages—making live Khutbah accessibility extraordinarily valuable.",
        ]
        target_langs = "Japanese, Korean, English, Bahasa, Arabic, Urdu, Turkish, Mandarin, and more"
    elif c_low in ("nepal", "sri lanka", "mauritius", "seychelles"):
        region_contexts = [
            f"I am reaching out because {clean_name} serves both the local Muslim community and many international Muslim travellers and residents{loc}. Bridging local languages with English, Arabic, Urdu, Bahasa, and French during the Friday Khutbah makes visitors and younger congregants feel immediately included.",
            f"Because {clean_name} welcomes local worshippers as well as international Muslim visitors and guests{loc}, helping attendees follow the Friday Khutbah across local languages, English, Arabic, Urdu, Bahasa, and French creates a truly welcoming Jumu'ah experience.",
        ]
        target_langs = "English, Arabic, Urdu, Bahasa, Bengali, French, Turkish, and more"
    elif c_low in ("turkey", "türkiye", "bosnia", "bosnia and herzegovina", "albania", "kosovo", "north macedonia", "montenegro", "azerbaijan", "georgia", "cyprus"):
        region_contexts = [
            f"I am reaching out because {clean_name} welcomes not only local worshippers{loc}, but also many international Muslim travellers, students, and expat families speaking Arabic, English, Bahasa, Urdu, Russian, French, and German who would love to understand the Friday Khutbah in real time.",
            f"Every week, {clean_name}{loc} hosts local congregants alongside international visitors, students, and families speaking English, Arabic, Bahasa, Russian, Urdu, and European languages who often miss the full message of the Friday Khutbah.",
        ]
        target_langs = "English, Arabic, Bahasa, Urdu, Russian, French, German, and more"
    elif c_low in (
        "brazil", "mexico", "panama", "costa rica", "colombia", "argentina", "chile", "peru",
        "ecuador", "uruguay", "paraguay", "spain", "portugal", "trinidad and tobago", "guyana",
        "suriname", "barbados", "jamaica", "bahamas", "curacao",
    ):
        region_contexts = [
            f"I am reaching out because {clean_name} brings together local Spanish/Portuguese-speaking Muslims, new Muslims, diplomats, and international Muslim travellers{loc} speaking Arabic, English, Urdu, and French.",
            f"At {clean_name}{loc}, Jumu'ah brings together local community members, new converts, and international visitors speaking Spanish, Portuguese, Arabic, English, and French—making live Khutbah translation a wonderful bridge for every row.",
        ]
        target_langs = "Spanish, Portuguese, English, Arabic, French, Urdu, and more"
    elif c_low in ("italy", "greece", "malta"):
        region_contexts = [
            f"I am reaching out because {clean_name} serves a diverse community of local families, students, and international Muslim visitors{loc} speaking local European languages alongside Arabic, English, Bengali, Urdu, and French.",
            f"Each Friday, {clean_name}{loc} gathers long-time residents, youth, and international Muslim travellers speaking Italian/Greek, Arabic, English, Bengali, Urdu, and French—where one Khutbah language cannot reach everyone equally.",
        ]
        target_langs = "Italian, Greek, English, Arabic, Bengali, French, Urdu, and more"
    elif c_low in ("kenya", "tanzania", "uganda", "rwanda", "ethiopia", "south africa", "nigeria", "ghana", "egypt"):
        region_contexts = [
            f"I am reaching out because {clean_name} serves a vibrant community of local worshippers, youth, professionals, and international visitors{loc} speaking English, Arabic, Swahili, Urdu, French, and local languages.",
            f"Every Jumu'ah, {clean_name}{loc} welcomes families, youth, and international guests across multiple linguistic backgrounds—making real-time Khutbah comprehension in English, Arabic, Swahili, Urdu, and French hugely impactful.",
        ]
        target_langs = "English, Arabic, Swahili, Urdu, French, Somali, Turkish, and more"
    elif c_low == "canada":
        region_contexts = [
            f"I am reaching out because {clean_name} serves a multicultural community of families, youth, newcomers, and visitors{loc} speaking English, French, Arabic, Urdu, Somali, Turkish, and Bengali.",
            f"At {clean_name}{loc}, Friday prayer brings together multiple generations, newcomers, students, and guests speaking English, French, Arabic, Urdu, Turkish, Somali, and Bahasa.",
        ]
        target_langs = "English, French, Arabic, Urdu, Somali, Turkish, Bengali, and more"
    else:
        region_contexts = [
            f"I am reaching out because {clean_name} serves a diverse community of families, youth, residents, and international visitors{loc} speaking English, Arabic, Urdu, Bahasa, Turkish, Somali, and French—making it a constant challenge for everyone to follow the Friday Khutbah in one language.",
            f"Every Friday, {clean_name}{loc} brings together multi-generational families, converts, students, and international visitors speaking English, Arabic, Urdu, Turkish, Bahasa, and European languages who all benefit when the Khutbah is accessible in their own language.",
        ]
        target_langs = "English, Arabic, Urdu, Bahasa, Turkish, French, Somali, and more"

    if entity_type in ("committee", "council") and c_low in ("malaysia", "thailand", "maldives"):
        subjects_en = [
            f"Live Khutbah translation for Muslim tourists in {city or country} (Free Friday pilot)",
            f"Helping international Muslim tourists follow Jumu'ah in {city or country} — Free trial",
            f"Live QR-code Khutbah translation for tourist mosques under {clean_name}",
            f"Quick question for {clean_name} — multilingual live Jumu'ah translation",
        ]
        ctas_en = [
            f"We would love to offer {clean_name} a completely free pilot at one or two of your busiest tourist-area mosques for an upcoming Jumu'ah so your team can see visitor feedback firsthand.\n\nWould you be open to a quick 10-minute chat or a free Friday demo?",
            f"We would be honored to run a 100% complimentary Jumu'ah trial with {clean_name} at a key tourist-hub mosque{loc}, with zero hardware setup or obligation.\n\nWould you have 10 minutes this week to see a quick live demo?",
        ]
    else:
        subjects_en = [
            f"Live Khutbah translation for {poss_target} (Free Friday trial)",
            f"Real-time Friday Khutbah translation for {clean_name} (Free Jumu'ah trial)",
            f"Helping international & Muslim tourists at {clean_name} follow Jumu'ah" if c_low in ("malaysia", "thailand", "maldives") else f"Helping international & non-Arabic worshippers at {clean_name} follow Jumu'ah",
            f"Live QR-code Khutbah translation for {clean_name} — Free Friday trial",
            f"Quick question for {clean_name} — live multilingual Jumu'ah translation",
        ]
        ctas_en = [
            f"We would love to offer {clean_name} a completely free trial for an upcoming Jumu'ah so your board and congregation can experience it firsthand.\n\nWould you be open to a quick 10-minute chat or a free Jumu'ah demo this Friday?",
            f"We would be honored to give {clean_name} a 100% free trial for an upcoming Friday prayer so your committee and worshippers can test it live with no obligation.\n\nWould you have 10 minutes this week for a brief call or a free Friday demo?",
            f"To make it effortless to evaluate, we are offering {clean_name} a complimentary live trial for an upcoming Jumu'ah so you can hear direct feedback from your community.\n\nWould a quick 10-minute intro chat or a free trial setup for an upcoming Friday work for your team?",
            f"We would love to set up a completely free Friday Jumu'ah trial for {clean_name} so your leadership and community can see it in action.\n\nAre you open to a short 10-minute call this week to see a quick live demo?",
        ]

    openings_en = [
        f"As-salamu alaykum {clean_name} team,\n\nI hope this message finds you and your congregation{loc} in the best of health and iman.",
        f"As-salamu alaykum respected team at {clean_name},\n\nI pray you and your community{loc} are doing well and in the best of health and iman.",
        f"As-salamu alaykum {clean_name} leadership and team,\n\nI hope everything is going wonderfully with your mosque community{loc}.",
        f"As-salamu alaykum dear {clean_name} team,\n\nI pray this note reaches you and the worshippers at {clean_name}{loc} in good health and strong iman.",
    ]

    product_blocks_en = [
        f"We built Mishkah AI specifically for mosques to solve this—delivering accurate, real-time AI Khutbah translation (tuned for Islamic terminology) directly to congregants' phones or mosque screens in 30+ languages ({target_langs}).",
        f"To bridge that gap, we created Mishkah AI specifically for masjids: live, real-time Khutbah translation trained on authentic Islamic terminology across 30+ languages ({target_langs}), viewable right on worshippers' smartphones or display screens.",
        f"That is why we built Mishkah AI for mosques—it translates the live Khutbah in real time with accurate Islamic terminology into 30+ languages ({target_langs}) straight to attendees' phones or masjid screens.",
    ]

    qr_blocks_en = [
        "Congregants and visitors simply scan a QR code at the entrance to read or listen to the live translation on their own phone—requiring zero hardware installation and zero disruption to the Khatib.",
        "Worshippers just scan a simple QR code poster at the door to follow along in text or headphones on their phone—no special hardware to install and no change at all to how the Imam delivers the Khutbah.",
        "Setup takes minutes with a simple QR code at the entrance so attendees can read or listen live on their phones—zero new audio equipment needed and zero distraction for the Khatib.",
    ]

    closings_en = [
        "JazakAllahu Khayran,",
        "BarakAllahu feekum,",
        "Warm salams and JazakAllahu Khayran,",
    ]

    subject = _pick(subjects_en, h, 0)
    body = (
        f"{_pick(openings_en, h, 8)}\n\n"
        f"{_pick(region_contexts, h, 16)}\n\n"
        f"{_pick(product_blocks_en, h, 24)}\n\n"
        f"{_pick(qr_blocks_en, h, 32)}\n\n"
        f"{_pick(ctas_en, h, 40)}\n\n"
        f"{_pick(closings_en, h, 48)}\n\n"
        "Shahid Hasan\nCo-Founder, Mishkah AI"
    )
    return subject, body
