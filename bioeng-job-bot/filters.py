from dataclasses import dataclass
import re
import unicodedata


@dataclass
class BioJobItem:
    id: str
    source: str
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    published_at: str = ""


def _normalize(text: str) -> str:
    text = (text or "").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def _contains_term(text: str, term: str) -> bool:
    return re.search(r"\b" + re.escape(_normalize(term)) + r"\b", text) is not None


def matches_config(job: BioJobItem, config: dict) -> tuple[bool, list[str]]:
    title_norm = _normalize(job.title)
    meta_norm = _normalize(f"{job.title} {job.company} {job.location} {job.description[:400]}")
    full_norm = _normalize(f"{job.title} {job.company} {job.location} {job.description}")

    for bad in config.get("keywords_exclude", []):
        if _contains_term(title_norm, bad):
            return False, []

    broad_terms = {"biotech", "biopharma", "biologics"}
    matched_domain: list[str] = []
    for kw in config.get("keywords_include", []):
        target = title_norm if _normalize(kw) in broad_terms else full_norm
        if _contains_term(target, kw):
            matched_domain.append(kw)

    if not matched_domain:
        return False, []

    loc_keywords = config.get("keywords_location", [])
    matched_loc = [kw for kw in loc_keywords if _contains_term(meta_norm, kw)]

    if config.get("require_location_match", True) and not matched_loc:
        return False, []

    return True, (matched_domain[:4] + matched_loc[:3])
