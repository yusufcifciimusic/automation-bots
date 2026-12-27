from dataclasses import dataclass
import hashlib
import re
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup
import feedparser
import requests

try:
    from curl_cffi import requests as cf_requests
except ImportError:
    cf_requests = None

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "tr-TR,tr;q=0.9,en-US;q=0.8,en;q=0.7",
}
TIMEOUT = 15


def _http_get(url: str) -> requests.Response:
    """Fetch URL using Chrome TLS impersonation when available to avoid datacenter 403s."""
    if cf_requests is not None:
        try:
            resp = cf_requests.get(
                url,
                headers=HEADERS,
                impersonate="chrome",
                timeout=TIMEOUT,
            )
            if resp.status_code < 400:
                return resp
        except Exception:
            pass
    resp = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    resp.raise_for_status()
    return resp


@dataclass
class DealItem:
    id: str
    source: str
    title: str
    url: str
    price_text: str = ""
    prev_price_text: str = ""
    image_url: str = ""
    discount_pct: int = 0
    price_diff_tl: int = 0
    seller_count: int = 0
    coupon: str = ""
    badge: str = ""
    summary: str = ""
    raw_boost: int = 0


def _make_id(source_group: str, canonical_key: str) -> str:
    raw = f"{source_group}|{canonical_key}".encode("utf-8", errors="ignore")
    return hashlib.sha256(raw).hexdigest()[:24]


def _parse_int_tr(val: str) -> int:
    digits = re.sub(r"[^\d]", "", val or "")
    return int(digits) if digits else 0


def _estimate_prev_price(price_text: str, discount_pct: int, diff_tl: int = 0) -> str:
    """Calculate previous/average price from price_text + discount_pct or diff_tl."""
    m = re.search(r"(\d[\d\.]*)", price_text or "")
    if not m:
        return ""
    cur_val = _parse_int_tr(m.group(1))
    if cur_val <= 0:
        return ""
    if diff_tl > 0:
        prev_val = cur_val + diff_tl
        return f"{prev_val:,} TL".replace(",", ".")
    if 5 <= discount_pct < 95:
        prev_val = round(cur_val / (1.0 - discount_pct / 100.0))
        return f"~{prev_val:,} TL".replace(",", ".")
    return ""


def _normalize_img_url(src: str, base_url: str) -> str:
    src = (src or "").strip()
    if not src or src.startswith("data:"):
        return ""
    if src.startswith("//"):
        return "https:" + src
    return urljoin(base_url, src)


def fetch_onual() -> list[DealItem]:
    """Fetch verified active deals from Onual.com (skipping expired/price-up cards)."""
    url = "https://onual.com/"
    items: list[DealItem] = []
    seen_paths: set[str] = set()
    try:
        resp = _http_get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        for a in soup.select("a.hero-deal-link, a.product-card"):
            href = (a.get("href") or "").strip()
            if "urun/" not in href:
                continue

            full_url = urljoin(url, href)
            parsed = urlparse(full_url)
            base_url = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if base_url in seen_paths:
                continue

            card_text = a.get_text(" ", strip=True)
            card_lower = card_text.lower()
            if any(
                dead in card_lower
                for dead in ("tükendi", "tukendi", "fiyat yükseldi", "fiyat yukseldi", "kod tükendi")
            ):
                continue

            frag_params = parse_qs(parsed.fragment)
            coupon = (frag_params.get("kupon", [""])[0] or "").strip()
            frag_price = (frag_params.get("fiyat", [""])[0] or "").strip()

            title_el = (
                a.select_one("p.hero-deal-title")
                or a.select_one(".product-title")
                or a.select_one(".product-name")
                or a.select_one("h3")
                or a.select_one("h2")
            )
            if title_el:
                title = title_el.get_text(" ", strip=True)
            else:
                body = a.select_one(".product-info-body")
                raw_body = body.get_text(" | ", strip=True) if body else card_text
                parts = [
                    p.strip()
                    for p in raw_body.split("|")
                    if len(p.strip()) >= 10
                    and not re.fullmatch(r"[\d\.,\s]+(TL|₺)?", p.strip(), flags=re.I)
                    and "yorum" not in p.lower()
                ]
                title = parts[0] if parts else ""

            title = re.sub(r"\s+\d[\d\.]*\s*TL.*$", "", title).strip()
            if len(title) < 6:
                continue

            price_el = a.select_one(".product-price")
            price_text = price_el.get_text(" ", strip=True) if price_el else ""
            if not price_text and frag_price.isdigit() and int(frag_price) > 0:
                price_text = f"{frag_price} TL"

            pct = 0
            m_pct = re.search(r"%\s*(\d+)\s*altında", card_lower)
            if m_pct:
                pct = int(m_pct.group(1))

            badges: list[str] = []
            if "6 ayın en düşük" in card_lower:
                badges.append("Son 6 Ayın En Düşüğü")
            if "bugünün en iyi" in card_lower or "en iyi fırsatı" in card_lower:
                badges.append("Günün En İyi Fırsatı")
            if pct > 0:
                badges.append(f"Ortalamanın %{pct} Altında")

            boost = 3 if badges else 2
            if "hero-deal-link" in (a.get("class") or []):
                boost += 2

            img_el = a.select_one("img")
            img_url = _normalize_img_url(
                (img_el.get("data-src") or img_el.get("src") or "") if img_el else "",
                url,
            )
            prev_price = _estimate_prev_price(price_text, pct)

            seen_paths.add(base_url)
            items.append(
                DealItem(
                    id=_make_id("onual", parsed.path),
                    source="Onual Sıcak Fırsat",
                    title=title,
                    url=full_url,
                    price_text=price_text,
                    prev_price_text=prev_price,
                    image_url=img_url,
                    discount_pct=pct,
                    coupon=coupon,
                    badge=" • ".join(badges),
                    raw_boost=boost,
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] Onual: {exc}")
    return items


def fetch_akakce_page(path: str, label: str, is_six_month_low: bool = False) -> list[DealItem]:
    """Fetch price-drop or 6-month-low products from Akakce."""
    base = "https://www.akakce.com"
    url = urljoin(base, path)
    items: list[DealItem] = []
    try:
        resp = _http_get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        for li in soup.find_all("li"):
            txt = " ".join(li.get_text(" ", strip=True).split())
            if "TL" not in txt or "%" not in txt or "En Ucuz" not in txt:
                continue
            a = li.find("a", href=True)
            if not a:
                continue
            href = a["href"].strip()
            if not href.endswith(".html") and "/en-ucuz-" not in href:
                continue

            full_url = urljoin(base, href)
            diff_tl = 0
            m_diff = re.search(r"([\d\.]+)\s*TL\s*fark", txt, flags=re.I)
            if m_diff:
                diff_tl = _parse_int_tr(m_diff.group(1))

            before_en_ucuz = txt.split("En Ucuz", 1)[0].strip()
            title = re.sub(r"^[\d\.]+\s*TL\s*fark\s*", "", before_en_ucuz, flags=re.I).strip()
            if a.get("title") and len(a["title"].strip()) >= 8:
                title = a["title"].strip()
            if len(title) < 6:
                continue

            after = txt.split("En Ucuz", 1)[1]
            m_pct = re.search(r"%\s*(\d+)", after)
            pct = int(m_pct.group(1)) if m_pct else 0

            m_price = re.search(r"(\d[\d\.]*)\s*(?:,\s*\d{2})?\s*TL", after)
            price_text = f"{m_price.group(1)} TL" if m_price else ""

            m_sellers = re.search(r"\+(\d+)\s*FİYAT", after, flags=re.I)
            sellers = (int(m_sellers.group(1)) + 1) if m_sellers else 1

            badges: list[str] = []
            if is_six_month_low:
                badges.append("6 Ayın En Ucuzu")
            if pct > 0:
                badges.append(f"%{pct} İndirim")
            if diff_tl >= 500:
                badges.append(f"En Yakın Satıcıdan {diff_tl:,} TL Ucuz".replace(",", "."))

            img_el = li.find("img")
            img_url = _normalize_img_url(
                (img_el.get("data-src") or img_el.get("src") or "") if img_el else "",
                base,
            )
            if "cdn.akakce.com/x/" in img_url:
                img_url = img_url.replace("/x/", "/z/")
            prev_price = _estimate_prev_price(price_text, pct, diff_tl=diff_tl)

            canonical = urlparse(full_url).path
            items.append(
                DealItem(
                    id=_make_id("akakce", canonical),
                    source=label,
                    title=title,
                    url=full_url,
                    price_text=price_text,
                    prev_price_text=prev_price,
                    image_url=img_url,
                    discount_pct=pct,
                    price_diff_tl=diff_tl,
                    seller_count=sellers,
                    badge=" • ".join(badges),
                    raw_boost=2 if is_six_month_low else 1,
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {label}: {exc}")
    return items


def fetch_donanimhaber(min_topic_id: int = 164300000) -> list[DealItem]:
    """Fetch fresh non-sticky hot deal threads from DonanimHaber Sicak Firsatlar."""
    base = "https://forum.donanimhaber.com"
    url = f"{base}/sicak-firsatlar--f193"
    items: list[DealItem] = []
    try:
        resp = _http_get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        for row in soup.select(".kl-icerik-satir"):
            classes = row.get("class") or []
            if "sabit-konu" in classes:
                continue
            row_txt = row.get_text(" ", strip=True)
            if "Sponsorlu İçerik" in row_txt or "Reklam:" in row_txt:
                continue

            chosen_title = ""
            chosen_href = ""
            topic_id = 0
            for a in row.find_all("a", href=True):
                href = a["href"].split("?")[0].strip()
                txt = " ".join(a.get_text(" ", strip=True).split())
                if not txt or txt == "Bağlantılar" or "Sayfa" in txt or txt.isdigit():
                    continue
                m_tid = re.search(r"--(\d+)$", href)
                if not m_tid:
                    continue
                topic_id = int(m_tid.group(1))
                chosen_title = txt
                chosen_href = href
                break

            if not chosen_title or topic_id < min_topic_id:
                continue

            full_url = urljoin(base, chosen_href)
            price_m = re.search(r"(\d[\d\.,]*\s*(?:TL|₺|\$|€))", chosen_title, flags=re.I)
            pct_m = re.search(r"%\s*(\d+)", chosen_title)
            items.append(
                DealItem(
                    id=_make_id("dh", str(topic_id)),
                    source="DonanımHaber Sıcak Fırsatlar",
                    title=chosen_title,
                    url=full_url,
                    price_text=price_m.group(1).strip() if price_m else "",
                    discount_pct=int(pct_m.group(1)) if pct_m else 0,
                    raw_boost=2,
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] DonanimHaber: {exc}")
    return items


def fetch_rss_deals(name: str, url: str) -> list[DealItem]:
    """Fetch community-verified deals from XenForo RSS feeds (Technopat, Techolay)."""
    items: list[DealItem] = []
    try:
        resp = _http_get(url)
        feed = feedparser.parse(resp.content)
        for entry in feed.entries[:20]:
            title = " ".join((entry.get("title") or "").split())
            link = (entry.get("link") or "").strip()
            if not title or not link:
                continue
            raw_sum = entry.get("summary") or entry.get("description") or ""
            clean_sum = BeautifulSoup(raw_sum, "html.parser").get_text(" ", strip=True)[:300]

            price_m = re.search(r"(\d[\d\.,]*\s*(?:TL|₺|\$|€))", f"{title} {clean_sum}", flags=re.I)
            pct_m = re.search(r"%\s*(\d+)", f"{title} {clean_sum}")
            badge = "Ücretsiz / Hediye" if re.search(r"\b(ücretsiz|ucretsiz|bedava)\b", title, flags=re.I) else ""

            items.append(
                DealItem(
                    id=_make_id("rss", urlparse(link).path or link),
                    source=name,
                    title=title,
                    url=link,
                    price_text=price_m.group(1).strip() if price_m else "",
                    discount_pct=int(pct_m.group(1)) if pct_m else 0,
                    badge=badge,
                    summary=clean_sum,
                    raw_boost=2,
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] {name}: {exc}")
    return items


def fetch_telegram_channel(name: str, slug: str) -> list[DealItem]:
    """Fetch instant flash deals from public Telegram web preview (t.me/s/<slug>)."""
    url = f"https://t.me/s/{slug}"
    items: list[DealItem] = []
    try:
        resp = _http_get(url)
        soup = BeautifulSoup(resp.text, "html.parser")

        for wrap in soup.select(".tgme_widget_message_wrap")[-12:]:
            msg_el = wrap.select_one(".tgme_widget_message")
            txt_el = wrap.select_one(".tgme_widget_message_text")
            if not msg_el or not txt_el:
                continue
            post_id = msg_el.get("data-post") or ""
            raw_lines = [
                line.strip()
                for line in txt_el.get_text("\n").splitlines()
                if line.strip()
            ]
            if not raw_lines:
                continue

            ext_links = [
                a["href"].strip()
                for a in txt_el.find_all("a", href=True)
                if a["href"].startswith("http") and "t.me/" not in a["href"]
            ]
            if not ext_links:
                continue

            full_text = " ".join(raw_lines)
            if "yoğun ilgi görüyor" in full_text.lower():
                continue

            # Pick first meaningful product line (not just 'Yeniden aktif' or bare URL)
            title = ""
            for line in raw_lines:
                cleaned = re.sub(r"https?://\S+", "", line).strip(" -–|:•🏷️🔥📣")
                if len(cleaned) < 8:
                    continue
                if cleaned.lower().startswith(("link:", "ürün linki", "fırsat linki")):
                    continue
                title = cleaned
                break
            if not title:
                continue

            price_m = re.search(r"(\d[\d\.]*(?:,\d{1,2})?\s*(?:TL|₺))", full_text, flags=re.I)
            pct_m = re.search(r"%\s*(\d+)", full_text)
            coup_m = re.search(r"(?:kupon|kod|kodu)\s*[:\-]?\s*([A-Z0-9]{4,20})", full_text, flags=re.I)

            ph = wrap.select_one(".tgme_widget_message_photo_wrap")
            img_url = ""
            if ph and ph.get("style"):
                m_img = re.search(r"url\(['\"]?(https?://[^'\")]+)['\"]?\)", ph["style"])
                if m_img:
                    img_url = m_img.group(1)

            badge = "Anlık Stok / Sıcak Fırsat" if "hızlı tükenir" in full_text.lower() else ""
            items.append(
                DealItem(
                    id=_make_id("tg", post_id or ext_links[0]),
                    source=f"{name} (Anlık)",
                    title=title[:160],
                    url=ext_links[0],
                    price_text=price_m.group(1).strip() if price_m else "",
                    prev_price_text=_estimate_prev_price(
                        price_m.group(1).strip() if price_m else "",
                        int(pct_m.group(1)) if pct_m else 0,
                    ),
                    image_url=img_url,
                    discount_pct=int(pct_m.group(1)) if pct_m else 0,
                    coupon=coup_m.group(1).upper() if coup_m else "",
                    badge=badge,
                    summary=full_text[:280],
                    raw_boost=2,
                )
            )
    except Exception as exc:
        print(f"[Kaynak Hatasi] Telegram/{slug}: {exc}")
    return items


def collect_all_deals(config: dict) -> list[DealItem]:
    src = config.get("sources", {})
    all_items: list[DealItem] = []

    if src.get("onual_web", True):
        all_items.extend(fetch_onual())

    if src.get("akakce_six_month_low", True):
        all_items.extend(
            fetch_akakce_page(
                "/son-alti-ayin-en-ucuz-fiyatli-urunleri/",
                "Akakçe (6 Ayın En Ucuzu)",
                is_six_month_low=True,
            )
        )
    if src.get("akakce_price_gap", True):
        all_items.extend(
            fetch_akakce_page(
                "/fark-atan-fiyatlar/",
                "Akakçe (Fark Atan Fiyat)",
                is_six_month_low=False,
            )
        )
    if src.get("akakce_price_drops", True):
        all_items.extend(
            fetch_akakce_page(
                "/fiyati-dusen-urunler/",
                "Akakçe (Fiyatı Düşen)",
                is_six_month_low=False,
            )
        )

    if src.get("donanimhaber_hot", True):
        min_tid = int(config.get("dh_min_topic_id", 164300000))
        all_items.extend(fetch_donanimhaber(min_topic_id=min_tid))

    for feed in src.get("rss_feeds", []):
        if feed.get("enabled", True):
            all_items.extend(fetch_rss_deals(feed["name"], feed["url"]))

    for ch in src.get("telegram_channels", []):
        if ch.get("enabled", True):
            all_items.extend(fetch_telegram_channel(ch["name"], ch["slug"]))

    return all_items


def fetch_akakce_market_prices(title: str, known_url: str = "") -> tuple[list[str], str]:
    """Fetch live prices across Turkish e-commerce stores + fallback image from Akakce."""
    prod_url = known_url if "akakce.com/" in (known_url or "") and ".html" in known_url else ""
    fallback_img = ""
    try:
        if not prod_url:
            clean_q = " ".join(re.findall(r"[A-Za-z0-9çğıöşüÇĞİÖŞÜ]+", title)[:6])
            if len(clean_q) < 4:
                return [], ""
            sr = _http_get(f"https://www.akakce.com/arama/?q={requests.utils.quote(clean_q)}")
            ss = BeautifulSoup(sr.text, "html.parser")
            for li in ss.find_all("li"):
                txt = " ".join(li.get_text(" ", strip=True).split())
                if "TL" not in txt or len(txt) > 260:
                    continue
                a = li.find("a", href=True)
                if a and ".html" in a["href"]:
                    prod_url = urljoin("https://www.akakce.com", a["href"])
                    img = li.find("img")
                    if img:
                        fallback_img = _normalize_img_url(img.get("data-src") or img.get("src") or "", "https://www.akakce.com")
                    break
        if not prod_url:
            return [], fallback_img

        pr = _http_get(prod_url)
        ps = BeautifulSoup(pr.text, "html.parser")
        if not fallback_img:
            og = ps.find("meta", property="og:image")
            if og and og.get("content"):
                fallback_img = og["content"].strip()

        offers: list[str] = []
        seen_prices: set[str] = set()
        for li in ps.select("#PL li, ul#PL li")[:8]:
            txt = " ".join(li.get_text(" ", strip=True).split())
            pm = re.search(r"(\d[\d\.]*(?:\s*,\s*\d{2})?\s*TL)", txt)
            if not pm:
                continue
            price_str = re.sub(r"\s*,\s*", ",", pm.group(1))
            seller_name = ""
            for im in li.find_all("img"):
                alt = (im.get("alt") or "").strip()
                if alt and len(alt) >= 2 and "akakce" not in alt.lower():
                    seller_name = alt
                    break
            if not seller_name:
                sp = li.select_one("span.v_v8, span[class*='v_']")
                if sp:
                    seller_name = sp.get_text(" ", strip=True)
            label = f"{seller_name}: {price_str}" if seller_name else price_str
            if label not in seen_prices:
                seen_prices.add(label)
                offers.append(label)
            if len(offers) >= 4:
                break
        return offers, fallback_img
    except Exception:
        return [], fallback_img
