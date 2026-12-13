from dataclasses import dataclass
import re
import unicodedata

from sources import DealItem


@dataclass
class ScoredDeal:
    item: DealItem
    score: int
    category: str
    fingerprint: str


CATEGORY_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "🎮 Oyun & Dijital",
        (
            "steam",
            "epic games",
            "ps5",
            "playstation",
            "xbox",
            "nintendo",
            "game pass",
            "oyun",
            "bundle",
            "deluxe edition",
            "google ai",
            "chatgpt",
            "youtube premium",
            "spotify",
        ),
    ),
    (
        "💻 Elektronik & PC",
        (
            "rtx",
            "rx ",
            "radeon",
            "geforce",
            "ekran kart",
            "islemci",
            "ryzen",
            "intel",
            "anakart",
            "ssd",
            "nvme",
            "ram",
            "ddr5",
            "ddr4",
            "monitor",
            "laptop",
            "notebook",
            "macbook",
            "ipad",
            "tablet",
            "iphone",
            "samsung",
            "galaxy",
            "xiaomi",
            "poco",
            "telefon",
            "kulaklik",
            "airpods",
            "bluetooth",
            "hoparlor",
            "mikrofon",
            "ses kart",
            "powerbank",
            "anker",
            "sarj",
            "klavye",
            "mouse",
            "oyuncu",
            "gaming",
            "televizyon",
            "oled",
            "qled",
            "kasa",
            "psu",
        ),
    ),
    (
        "🏠 Ev, Mutfak & Yaşam",
        (
            "supurge",
            "roborock",
            "dyson",
            "philips",
            "bosch",
            "arzum",
            "karaca",
            "tefal",
            "kahve",
            "espresso",
            "lattego",
            "nespresso",
            "airfryer",
            "blender",
            "mikser",
            "tost",
            "bulasik",
            "camasir",
            "kurutma",
            "buzdolabi",
            "klima",
            "isitici",
            "kombi",
            "tencere",
            "tava",
            "termos",
            "stanley",
            "paspas",
            "mobilya",
            "koltuk",
            "sandalye",
            "kamp",
        ),
    ),
    (
        "👕 Giyim & Ayakkabı",
        (
            "ayakkabi",
            "sneaker",
            "new balance",
            "nike",
            "adidas",
            "puma",
            "bot",
            "mont",
            "ceket",
            "sweatshirt",
            "tisort",
            "gomlek",
            "pantolon",
            "esofman",
            "pijama",
            "tudors",
            "atki",
            "bere",
            "gozluk",
        ),
    ),
    (
        "🛒 Market & Kişisel Bakım",
        (
            "deterjan",
            "yumusatici",
            "kagit havlu",
            "tuvalet kagidi",
            "selpak",
            "solo",
            "familia",
            "finish",
            "fairy",
            "bingo",
            "vanish",
            "sampuan",
            "pantene",
            "dis macunu",
            "krem",
            "parfum",
            "deodorant",
            "kedi mamasi",
            "kopek mamasi",
            "bebek",
            "mama",
            "kahve cekirdek",
            "cikolata",
            "kek",
            "ton baligi",
            "zeytinyagi",
            "protein",
            "vitamin",
            "kolajen",
        ),
    ),
]

STOP_TOKENS = {
    "tl",
    "fiyat",
    "indirim",
    "firsat",
    "firsati",
    "sicak",
    "kampanya",
    "kampanyasi",
    "en",
    "ucuz",
    "adet",
    "alimda",
    "kargo",
    "bedava",
    "ozel",
    "son",
    "yeni",
    "aktif",
    "hizli",
    "tukenir",
}


def normalize_tr(text: str) -> str:
    text = (text or "").lower()
    text = text.translate(str.maketrans("çğıöşü", "cgiosu"))
    return "".join(
        ch
        for ch in unicodedata.normalize("NFKD", text)
        if not unicodedata.combining(ch)
    )


def make_fingerprint(title: str) -> str:
    """Create a cross-source product fingerprint so the same deal is not sent twice."""
    norm = normalize_tr(title)
    norm = re.sub(r"\b\d+(?:[\.,]\d+)?\s*(?:tl|usd|eur)\b", " ", norm)
    tokens = [
        tok
        for tok in re.findall(r"[a-z0-9]{2,}", norm)
        if tok not in STOP_TOKENS and not tok.isdigit()
    ]
    return "-".join(tokens[:6])


def detect_category(norm_text: str) -> str:
    for cat_name, keywords in CATEGORY_RULES:
        if any(kw in norm_text for kw in keywords):
            return cat_name
    return "🎁 Kupon & Genel Fırsat"


def evaluate_deal(item: DealItem, config: dict) -> ScoredDeal | None:
    """Score a candidate deal and filter out noise, minor %3-10 drops, or discussions."""
    norm_title = normalize_tr(item.title)
    norm_full = normalize_tr(f"{item.title} {item.badge} {item.summary}")

    if "?" in item.title and not re.search(r"\b(\d+\s*tl|%\s*\d+|ucretsiz|bedava)\b", norm_title):
        return None

    for bad in config.get("keywords_exclude", []):
        if normalize_tr(bad) in norm_title:
            return None

    # Source-specific strict quality rules to avoid spam
    if item.source.startswith("Akakçe"):
        if item.seller_count > 0 and item.seller_count < 3:
            return None
        min_pct = int(config.get("akakce_min_discount_pct", 18))
        hi_pct = int(config.get("akakce_high_ticket_min_pct", 12))
        hi_diff = int(config.get("akakce_high_ticket_diff_tl", 1500))
        qualifies_pct = item.discount_pct >= min_pct
        qualifies_gap = item.discount_pct >= hi_pct and item.price_diff_tl >= hi_diff
        if not (qualifies_pct or qualifies_gap):
            return None

    # Forum/RSS threads must have a concrete deal signal (price, %, free/gift, coupon, or store)
    if item.source in (
        "DonanımHaber Sıcak Fırsatlar",
        "Technopat İndirim Köşesi",
        "Techolay Sıcak Fırsatlar",
        "Techolay Oyun İndirimleri",
    ):
        has_signal = bool(
            item.price_text
            or item.discount_pct >= 15
            or re.search(
                r"\b(ucretsiz|bedava|hediye|kupon|kod|indirim|firsat|kampanya|puan|cashback|1\+1|2\.\s*urun)\b",
                norm_full,
            )
        )
        if not has_signal:
            return None

    score = item.raw_boost
    if item.discount_pct >= 40:
        score += 5
    elif item.discount_pct >= 25:
        score += 4
    elif item.discount_pct >= 18:
        score += 3
    elif item.discount_pct >= 12:
        score += 1

    if item.price_diff_tl >= 2000:
        score += 3
    elif item.price_diff_tl >= 750:
        score += 2

    if "6 ayin en" in norm_full:
        score += 2
    if "en iyi firsati" in norm_full:
        score += 2
    if re.search(r"\b(ucretsiz|bedava|fiyat hatasi|0\s*tl)\b", norm_full):
        score += 3
    if item.coupon:
        score += 1
    if item.price_text:
        score += 1

    min_score = int(config.get("min_score", 4))
    if score < min_score:
        return None

    category = detect_category(norm_full)
    fp = make_fingerprint(item.title)
    return ScoredDeal(item=item, score=score, category=category, fingerprint=fp)
