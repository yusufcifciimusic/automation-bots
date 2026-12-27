import re
import unicodedata

from sources import GigItem


def _normalize(text: str) -> str:
    text = (text or "").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def _contains_term(text: str, term: str) -> bool:
    return re.search(r"\b" + re.escape(_normalize(term)) + r"\b", text) is not None


def matches_gig(gig: GigItem, config: dict) -> tuple[bool, list[str]]:
    title_norm = _normalize(gig.title)
    full_norm = _normalize(f"{gig.title} {gig.summary}")

    for bad in config.get("keywords_exclude", []):
        if _normalize(bad) in full_norm:
            return False, []

    broad_terms = {"audio", "mixing", "mastering", "composer", "jingle"}
    matched = []
    for kw in config.get("keywords_include", []):
        target = title_norm if _normalize(kw) in broad_terms else full_norm
        if _contains_term(target, kw):
            matched.append(kw)

    if not matched:
        return False, []

    return True, matched[:4]
