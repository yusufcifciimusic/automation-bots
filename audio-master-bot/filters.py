import re
import unicodedata

from sources import MasterProgram

COUNTRY_MAP = [
    ("🇩🇪 Almanya", ("germany", "deutschland", "daad", "mygermanuniversity", "berlin", "munich", "weimar", "ilmenau", "stuttgart", "hamburg", "dresden", "cologne")),
    ("🇮🇹 İtalya", ("italy", "italia", "universitaly", "milan", "milano", "rome", "roma", "bologna", "turin", "torino", "padua", "padova")),
    ("🇵🇱 Polonya", ("poland", "polska", "study.gov.pl", "warsaw", "krakow", "wroclaw", "gdansk")),
    ("🇪🇺 Avrupa / Genel", ("europe", "erasmus", "netherlands", "austria", "vienna", "france", "paris", "spain", "barcelona", "sweden", "denmark", "finland", "switzerland", "belgium", "portugal", "ireland", "uk", "london", "mastersportal")),
]


def _normalize(text: str) -> str:
    text = (text or "").lower().translate(str.maketrans("çğıöşü", "cgiosu"))
    return "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )


def _contains_term(text: str, term: str) -> bool:
    return re.search(r"\b" + re.escape(_normalize(term)) + r"\b", text) is not None


def detect_country(text_norm: str, fallback: str = "") -> str:
    for label, hints in COUNTRY_MAP:
        if any(h in text_norm for h in hints):
            return label
    return fallback or "🇪🇺 Avrupa"


def matches_program(prog: MasterProgram, config: dict) -> tuple[bool, list[str], str]:
    title_norm = _normalize(prog.title)
    full_norm = _normalize(f"{prog.title} {prog.university} {prog.country} {prog.summary} {prog.url}")

    for bad in config.get("keywords_exclude", []):
        if _contains_term(title_norm, bad):
            return False, [], ""

    matched_domain = [
        kw for kw in config.get("keywords_include", []) if _contains_term(full_norm, kw)
    ]
    if not matched_domain:
        return False, [], ""

    # Must look like a Master's / university programme (or come from Mastersportal/Erasmus)
    is_portal = prog.source.startswith("Mastersportal") or prog.source.startswith("Erasmus")
    has_master_signal = is_portal or bool(
        re.search(r"\b(master|msc|m\.sc|m\.a|ma|graduate|admission|apply|deadline|university|hochschule|politecnico|conservatory)\b", full_norm)
    )
    if not has_master_signal:
        return False, [], ""

    # Require target country/Europe match unless from Erasmus/Mastersportal
    country_hits = [c for c in config.get("target_countries", []) if c in full_norm]
    if not is_portal and not country_hits:
        return False, [], ""

    country_label = detect_country(full_norm, prog.country)
    return True, matched_domain[:4], country_label
