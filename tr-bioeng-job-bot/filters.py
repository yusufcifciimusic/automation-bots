import re
import unicodedata

from sources import TrBioJobItem


def _normalize(text: str) -> str:
    text = (text or "").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def _contains_term(text: str, term: str) -> bool:
    return re.search(r"\b" + re.escape(_normalize(term)) + r"\b", text) is not None


def matches_config(job: TrBioJobItem, config: dict) -> tuple[bool, list[str]]:
    title_norm = _normalize(job.title)
    full_norm = _normalize(f"{job.title} {job.summary}")

    for bad in config.get("keywords_exclude", []):
        if _normalize(bad) in full_norm:
            return False, []

    # General quality/control terms alone must not match unless a bio/medtech term is also present
    bio_core = {
        "biyomuhendis", "biyomuhendislik", "biyomedikal", "biyomedikal muhendisi",
        "biyoteknoloji", "biyofarma", "biotech", "bioengineer", "bioengineering",
        "biomedical engineer", "biomedical", "bioprocess", "bioinformatics",
        "biyoinformatik", "tibbi cihaz", "medikal cihaz", "medical device",
        "klinik muhendis", "biyomalzeme", "doku muhendisligi", "hucre terapisi",
    }
    matched = [kw for kw in config.get("keywords_include", []) if _contains_term(full_norm, kw)]
    if not matched:
        return False, []
    if not any(_normalize(m) in bio_core for m in matched):
        return False, []

    # Must be an actual job/internship/hiring announcement, not a generic news article
    is_board = any(k in job.source.lower() for k in ("linkedin jobs", "kariyer.net"))
    if not is_board:
        hiring_signal = re.search(
            r"\b(is ilani|ilan|staj|stajyer|intern|hiring|ariyoruz|araniyor|alacak|alimi|personel|bursiyer|muhendisi|uzmani|specialist|engineer|kariyer\.net|youthall|secretcv|eleman\.net)\b",
            full_norm,
        )
        if not hiring_signal:
            return False, []

    return True, matched[:5]
