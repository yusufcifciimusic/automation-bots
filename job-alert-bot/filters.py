from dataclasses import dataclass
import re
import unicodedata


@dataclass
class JobItem:
    id: str
    source: str
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    published_at: str = ""


def _normalize(text: str) -> str:
    """Lowercase and strip accents/Turkish diacritics for resilient matching."""
    text = text.lower()
    replacements = str.maketrans("çğıöşü", "cgiosu")
    text = text.translate(replacements)
    return "".join(
        ch
        for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    )


def _contains_term(text: str, term: str) -> bool:
    """Match whole words/phrases using word boundaries."""
    pattern = r"\b" + re.escape(_normalize(term)) + r"\b"
    return re.search(pattern, text) is not None


def matches_config(job: JobItem, config: dict) -> tuple[bool, list[str]]:
    """Check if a job matches include keywords, optional location/type, and exclude list."""
    title_norm = _normalize(job.title)
    meta_norm = _normalize(f"{job.title} {job.company} {job.location}")
    full_norm = _normalize(f"{job.title} {job.company} {job.location} {job.description}")

    for bad in config.get("keywords_exclude", []):
        if _contains_term(title_norm, bad):
            return False, []

    # For Gmail digest emails, require the email subject/title itself to match an audio/sound keyword
    # so unrelated jobs sharing a multi-alert digest footer are never sent.
    is_gmail = job.source == "Gmail Alert"
    broad_terms = {"audio", "sound", "music", "composer", "foley", "sfx", "mix", "mixing"}
    matched_domain: list[str] = []
    for kw in config.get("keywords_include", []):
        kw_norm = _normalize(kw)
        target = title_norm if (is_gmail or kw_norm in broad_terms) else full_norm
        if _contains_term(target, kw):
            matched_domain.append(kw)

    if not matched_domain:
        return False, []

    loc_keywords = config.get("keywords_location_or_type", [])
    matched_loc = [kw for kw in loc_keywords if _contains_term(meta_norm, kw)]

    if config.get("require_location_match", False) and not matched_loc:
        return False, []

    return True, matched_domain + matched_loc
