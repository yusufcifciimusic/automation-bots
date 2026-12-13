from dataclasses import dataclass
import re
import unicodedata
from sources import TopicItem

PROOF_PATTERNS = [
    # Money / Revenue: $10k, $100k/year, $5,000/mo, $12 RPM
    r"\$\s?\d+(?:[.,]\d+)?\s?[kmbKMB]?(?:\s?/\s?(?:mo|month|yr|year|day|wk|week))?",
    # Views / Subscribers / Watch hours: 1.5M views, 50k subscribers, 100K subs
    # Allows up to 2 words in between, e.g. "500K TikTok followers", "2M YouTube subscribers"
    r"\b\d+(?:[.,]\d+)?\s?[kmbKMB]\+?\s*(?:[A-Za-z]+\s+){0,2}(?:views?|subs?|subscribers?|followers?|watch\s*hours?|impressions?)\b",
    r"\b\d{1,3}(?:,\d{3})+\s*(?:views?|subs?|subscribers?)\b",
    # RPM / CPM / CTR / Percentage metrics
    r"\b(?:rpm|cpm|ctr|avd)\s*(?:of|is|:|=)?\s*\$?\d+(?:[.,]\d+)?%?",
    r"\b\d+(?:[.,]\d+)?%\s*(?:ctr|retention|avd|growth|engagement)\b",
    # Timeframe + milestone: in 30 days, in 3 months
    r"\bin\s+\d+\s+(?:days?|weeks?|months?|years?)\b",
]

_TIMEFRAME_ONLY_RE = re.compile(r"^in\s+\d+\s+(?:days?|weeks?|months?|years?)$", re.IGNORECASE)
PROFILE_ONLY_RE = re.compile(r"^.{1,60}(?:\(@[A-Za-z0-9_]+\)(?:\s+on\s+X)?)?\s*-\s*X\s*$", re.IGNORECASE)
TR_CHARS_RE = re.compile(r"[çğıöşüÇĞİÖŞÜ]")


@dataclass
class AnalyzedTopic:
    item: TopicItem
    niche_name: str
    video_angle: str
    language_reach: str
    proof_metrics: list[str]
    matched_tags: list[str]
    score: int


def _normalize(text: str) -> str:
    text = text.lower()
    text = text.translate(str.maketrans("çğıöşü", "cgiosu"))
    return "".join(
        ch
        for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    )


def _contains_term(text: str, term: str) -> bool:
    pattern = r"\b" + re.escape(_normalize(term)) + r"\b"
    return re.search(pattern, text) is not None


def _is_profile_or_empty(title: str) -> bool:
    cleaned = re.sub(r"\s*-\s*X\s*$", "", title).strip()
    if len(cleaned.split()) < 6:
        return True
    if PROFILE_ONLY_RE.match(title) and len(cleaned.split()) <= 7:
        return True
    return False


def extract_proof_metrics(text: str) -> list[str]:
    """Extract concrete numbers/metrics proving YouTube success or RPM."""
    found: list[str] = []
    for pat in PROOF_PATTERNS:
        for match in re.finditer(pat, text, flags=re.IGNORECASE):
            val = match.group(0).strip()
            if val and val.lower() not in {x.lower() for x in found}:
                found.append(val)
    return found


def detect_language_and_reach(text: str, source: str) -> str:
    if "TR" in source or TR_CHARS_RE.search(text):
        return "Türkçe — Yerel Pazar (Düşük Rekabet)"
    return "İngilizce — Global Pazar (Yüksek RPM Potansiyeli)"


def analyze_topic(item: TopicItem, config: dict) -> AnalyzedTopic | None:
    """Filter, extract proven metrics, and score an X or YouTube Outlier niche post."""
    is_yt_outlier = item.source.startswith("YouTube Outlier")
    if not is_yt_outlier and _is_profile_or_empty(item.title):
        return None

    combined = f"{item.title} {item.summary}"
    text_norm = _normalize(combined)

    for bad in config.get("keywords_exclude", []):
        if _contains_term(text_norm, bad):
            return None

    if not is_yt_outlier:
        # Must be related to YouTube / faceless / niche / shorts / RPM
        yt_core = {"youtube", "faceless", "niche", "shorts", "rpm", "cpm", "ctr", "subscribers", "monetized", "izlenme", "otomasyon"}
        if not any(_contains_term(text_norm, term) for term in yt_core):
            return None

    proof_metrics = [item.metric] if is_yt_outlier and item.metric else extract_proof_metrics(combined)
    if config.get("require_proof", True) and not proof_metrics:
        return None

    # A bare timeframe ("in 6 months") is not proof of success on its own.
    if not is_yt_outlier and proof_metrics and all(_TIMEFRAME_ONLY_RE.match(m) for m in proof_metrics):
        return None

    best_niche = "YT Otomasyon & Faceless Strateji"
    best_angle = "Kanıtlanmış Faceless Kanal & Niş Modeli"
    best_tags: list[str] = []

    for niche in config.get("niches", []):
        tags = [kw for kw in niche.get("keywords", []) if _contains_term(text_norm, kw)]
        if len(tags) > len(best_tags):
            best_tags = tags
            best_niche = niche["name"]
            best_angle = niche.get("angle", best_angle)

    # Score based on proven metrics + niche specificity
    has_money = any("$" in m or "rpm" in m.lower() or "cpm" in m.lower() for m in proof_metrics)
    score = len(proof_metrics) * 3 + len(best_tags) * 2 + (3 if has_money else 0)

    min_score = int(config.get("min_score", 4))
    if score < min_score:
        return None

    return AnalyzedTopic(
        item=item,
        niche_name=best_niche,
        video_angle=best_angle,
        language_reach=detect_language_and_reach(combined, item.source),
        proof_metrics=proof_metrics,
        matched_tags=best_tags,
        score=score,
    )
