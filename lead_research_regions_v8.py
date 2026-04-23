#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup

try:
    import yaml  # type: ignore
except Exception:
    yaml = None

try:
    from ddgs import DDGS  # type: ignore
    DDGS_AVAILABLE = True
except Exception:
    DDGS_AVAILABLE = False


USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)

EMAIL_RE = re.compile(r"([A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,})", re.I)
PHONE_RE = re.compile(r"(\+?\d[\d\-\s\(\)]{7,}\d)")
LINKEDIN_RE = re.compile(r'https?://(?:[\w]+\.)?linkedin\.com/[^\s"\']+', re.I)

BLOCKED_DOMAINS = {
    "alibaba.com", "made-in-china.com", "europages.co.uk", "europages.com", "kompass.com",
    "zoominfo.com", "yellowpages.com", "amazon.com", "ebay.com", "facebook.com", "instagram.com",
    "x.com", "twitter.com", "youtube.com", "wikipedia.org", "globalsources.com", "exporthub.com",
    "tradeindia.com", "bizvibe.com", "dnb.com", "crunchbase.com", "chemeurope.com",
    "specialchem.com", "cosmileeurope.eu", "cosdna.com", "imarcgroup.com",
    "chemicalresearchinsight.com", "sanudotrade.com", "blogulr.com",
    "maximizemarketresearch.com", "sphericalinsights.com", "industrystock.com",
    "formulatorsampleshop.eu", "shop.skinchakra.eu", "skinchakra.eu",
    "ec.europa.eu", "cbi.eu", "consent.yahoo.com", "yahoo.com",
    "openpr.com", "globenewswire.com", "prnewswire.com", "marketresearchfuture.com",
    "grandviewresearch.com", "fortunebusinessinsights.com", "marketsandmarkets.com",
    "premiumbeautynews.com", "shoeinfonet.com"
}

BLOCKED_TITLE_PATTERNS = [
    r"\bmarket report\b", r"\breport\b", r"\binsights\b", r"\btrends\b",
    r"\bdirectory\b", r"\bdatabase\b", r"\bblog\b", r"\bnews\b", r"\bwiki\b",
    r"\btop suppliers\b", r"\blargest suppliers\b", r"\bcompanies in\b",
    r"\bmanufacturer(s)? in the world\b", r"\bsupplier directory\b",
    r"\bforecast\b", r"\banalysis\b", r"\bresearch\b", r"\bcompare\b",
    r"\bbest\b", r"\blist of\b", r"\bprice trend\b", r"\bmarket size\b",
    r"\bgrowth\b", r"\btrends report\b", r"\bmarket insights\b",
    r"\breviews?\b", r"\bexperience\b", r"\btop 10\b", r"\btop ten\b",
    r"\balcohol\b", r"\bspirits\b", r"\bbeverage\b"
]

NEGATIVE_PAGE_PATTERNS = [
    r"\bprivacy policy\b", r"\bcookie\b", r"\bterms\b", r"\blogin\b",
    r"\bregister\b", r"\bshopping cart\b", r"\bcheckout\b", r"\bmagazine\b",
    r"\bpress release\b", r"\bnewsletter\b", r"\bpress\b",
    r"\balcohol\b", r"\bspirits\b", r"\bbeverage\b"
]

COMPANY_POSITIVE_PATTERNS = [
    r"\babout us\b", r"\bcompany profile\b", r"\bcontact us\b", r"\bcontact\b",
    r"\bproducts\b", r"\bproduct\b", r"\bsolutions\b", r"\bmanufacturer\b",
    r"\bsupplier\b", r"\bdistributor\b", r"\bfactory\b", r"\bplant\b",
    r"\bour company\b", r"\bwho we are\b", r"\bportfolio\b",
    r"\bapplications\b", r"\bingredients\b", r"\braw materials\b",
    r"\btechnical data\b", r"\bproduct range\b"
]

BAD_COMPANY_NAMES = {
    "about", "sitemap", "page", "home", "homepage", "official site", "official website",
    "contact", "products", "product", "solutions", "welcome", "index"
}

TITLE_SPLITTERS = [
    " | ", " - ", " – ", " — ", " :: ", " / "
]

COMPANY_SUFFIX_KEEP = re.compile(
    r"\b("
    r"gmbh|ag|kg|bv|nv|llc|inc|corp|corporation|limited|ltd|plc|s\.a\.|sa|sarl|spa|s\.r\.l\.|"
    r"s\.r\.o\.|sp\. z o\.o\.|oy|ab|aps|a/s"
    r")\b\.?",
    re.I
)

TYPE_RULES = {
    "Oleochemical manufacturer": [
        "oleochemical", "oleochemicals", "fatty acid", "glycerin", "glycerine",
        "surfactant", "emollient", "fats and oils", "triglyceride", "ester",
        "oleochemistry", "lipids", "specialty lipids", "industrial oils",
        "脂肪酸", "油脂"
    ],
    "Chemical distributor": [
        "chemical distributor", "specialty chemical distributor", "chemical distribution",
        "raw material distributor", "industrial chemicals distributor",
        "chemical trading", "specialty chemicals", "distribution"
    ],
    "Cosmetic ingredient supplier": [
        "cosmetic ingredients", "personal care ingredients", "beauty ingredients",
        "cosmetic raw materials", "emollients", "actives", "cosmetic ingredient",
        "personal care raw materials", "skin care ingredients",
        "化妆品 原料", "化粧品 原料"
    ],
    "Leather chemical supplier": [
        "leather chemicals", "tannery chemicals", "fatliquor", "fat liquor",
        "leather finishing", "leather auxiliaries", "shoe care raw materials",
        "制革 化工", "皮革 化工", "皮革 化学"
    ],
    "Veterinary ingredient supplier": [
        "animal health", "veterinary", "feed additive", "animal nutrition", "pet health"
    ],
    "Shoe/leather care manufacturer": [
        "shoe care", "shoe polish", "leather conditioner", "boot care", "leather balm",
        "mink oil", "dubbin", "shoe cream", "footwear care", "鞋油"
    ],
}

DEFAULT_CONFIG = {
    "queries": [],
    "max_results": 15,
    "sleep_min": 0.2,
    "sleep_max": 0.5,
    "ddgs_backend": "auto",
    "ddgs_region": "wt-wt",
    "include_keywords": [],
    "exclude_keywords": [
        "retail", "consumer", "store", "blog", "news",
        "market report", "directory", "analysis", "forecast",
        "alcohol", "spirits", "beverage"
    ],
    "blocked_domains": [],
    "strict_company_mode": True,
    "min_score_keep": 13,
    "drop_if_no_email_and_no_linkedin": False,
    "fetch_timeout_connect": 4,
    "fetch_timeout_read": 6,
    "max_contact_pages": 6,
    "prefer_domain_email": True,
    "region_name": "",
    "drop_country_mismatch": False,

    # NEW IN V8
    "skip_seen_domains": True,
    "seen_domains_file": "seen_domains.txt",
    "append_to_master": True,
    "master_csv": "master_companies.csv",
    "master_jsonl": "master_companies.jsonl",
    "seen_company_names_file": "",
    "skip_seen_company_names": False,
}


@dataclass
class LeadRow:
    company: str
    industry_type: str
    country: str
    website: str
    contact_url: str
    email: str
    phone: str
    linkedin: str
    score: int
    query: str
    reason: str
    source: str
    company_group: str
    manual_priority: str


def normalize_text(value: str | None) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def parsed(url: str):
    return urlparse(url)


def root_domain(url: str) -> str:
    try:
        return parsed(url).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def company_group_from_domain(dom: str) -> str:
    dom = (dom or "").lower()
    parts = [p for p in dom.split(".") if p]
    if len(parts) >= 2:
        return parts[-2]
    return dom


def normalize_company_key(name: str) -> str:
    name = normalize_text(name).lower()
    name = re.sub(r"[^a-z0-9а-яіїєёüöäß&\s]+", " ", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def has_blocked_domain(dom: str, extra_blocked: Iterable[str]) -> bool:
    dom = (dom or "").lower().strip()
    full_block = set(BLOCKED_DOMAINS) | set(extra_blocked or [])
    return any(dom == bad or dom.endswith("." + bad) for bad in full_block)


def count_hits(text: str, patterns: Iterable[str]) -> int:
    low = text.lower()
    return sum(1 for pat in patterns if re.search(pat, low, re.I))


def load_config(path: str) -> dict:
    if yaml is None:
        raise RuntimeError("Install pyyaml first: pip install pyyaml")
    cfg = dict(DEFAULT_CONFIG)
    user_cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    cfg.update(user_cfg)
    return cfg


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9,zh-CN;q=0.8,ja;q=0.7",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    return s


def search_ddgs(query: str, max_results: int, backend: str = "auto", region: str = "wt-wt") -> list[dict]:
    if not DDGS_AVAILABLE:
        raise RuntimeError("Package ddgs is not installed. Run: pip install -U ddgs")
    out = []
    with DDGS() as ddgs:
        kwargs = {"max_results": max_results, "region": region}
        if backend and backend != "auto":
            kwargs["backend"] = backend
        for r in ddgs.text(query, **kwargs):
            url = r.get("href") or r.get("url") or ""
            title = r.get("title") or ""
            snippet = r.get("body") or r.get("snippet") or ""
            if url:
                out.append({
                    "query": query,
                    "title": title,
                    "url": url,
                    "snippet": snippet,
                    "source": f"ddgs:{backend}",
                })
    return out


def search_serper(query: str, max_results: int) -> list[dict]:
    api_key = os.getenv("SERPER_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("SERPER_API_KEY is not set")
    r = requests.post(
        "https://google.serper.dev/search",
        headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
        json={"q": query, "num": max_results},
        timeout=(5, 15),
    )
    r.raise_for_status()
    data = r.json()
    out = []
    for item in data.get("organic", [])[:max_results]:
        link = item.get("link", "")
        if not link:
            continue
        out.append({
            "query": query,
            "title": item.get("title", ""),
            "url": link,
            "snippet": item.get("snippet", ""),
            "source": "serper",
        })
    return out


def search_results(provider: str, cfg: dict, query: str, max_results: int) -> list[dict]:
    provider = provider.lower()
    if provider == "ddgs":
        return search_ddgs(query, max_results, cfg.get("ddgs_backend", "auto"), cfg.get("ddgs_region", "wt-wt"))
    if provider == "serper":
        return search_serper(query, max_results)
    raise RuntimeError(f"Unknown provider: {provider}")


def fetch(sess: requests.Session, url: str, cfg: dict) -> tuple[str, int]:
    try:
        r = sess.get(
            url,
            timeout=(cfg.get("fetch_timeout_connect", 4), cfg.get("fetch_timeout_read", 6)),
            allow_redirects=True,
        )
        if r.status_code >= 400:
            return "", r.status_code
        if "html" not in r.headers.get("Content-Type", "").lower():
            return "", r.status_code
        return r.text, r.status_code
    except Exception:
        return "", 0


def meta_content(soup: BeautifulSoup, attr_name: str, attr_value: str) -> str:
    tag = soup.find("meta", attrs={attr_name: attr_value})
    if tag and tag.get("content"):
        return normalize_text(tag.get("content"))
    return ""


def find_brandish_text(soup: BeautifulSoup) -> str:
    selectors = [
        "[class*=logo]", "[id*=logo]",
        "[class*=brand]", "[id*=brand]",
        "header a", "header span", "header div",
        "nav a", ".navbar a", ".site-title", ".site-name"
    ]
    candidates = []
    seen = set()

    for sel in selectors:
        try:
            nodes = soup.select(sel)
        except Exception:
            nodes = []
        for node in nodes[:20]:
            txt = normalize_text(node.get_text(" ", strip=True))
            if not txt:
                continue
            if len(txt) > 60:
                continue
            low = txt.lower()
            if low in seen:
                continue
            seen.add(low)
            candidates.append(txt)

    for txt in candidates:
        low = txt.lower()
        if re.search(r"\b(menu|home|contact|products|solutions|search|login|register)\b", low):
            continue
        words = txt.split()
        if 1 <= len(words) <= 5:
            return txt

    return candidates[0] if candidates else ""


def clean_title_candidate(text: str) -> str:
    text = normalize_text(text)
    for sep in TITLE_SPLITTERS:
        parts = [p.strip() for p in text.split(sep) if p.strip()]
        if len(parts) >= 2:
            ranked = sorted(parts, key=lambda p: (len(p.split()) > 5, len(p)))
            text = ranked[0]
            break

    text = re.sub(r"\b(home|homepage|official site|official website)\b", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" |-–—:/")
    return text


def guess_company_from_domain(dom: str) -> str:
    base = dom.split(".")[0].replace("-", " ").replace("_", " ").strip()
    return " ".join(w.capitalize() for w in base.split())


def bad_company_name(name: str) -> bool:
    n = normalize_text(name).lower().strip(" ,.-")
    if n in BAD_COMPANY_NAMES:
        return True
    if len(n) <= 2:
        return True
    if re.fullmatch(r"page \d+", n):
        return True
    if re.search(r"\btop 10\b|\breviews?\b|\bmarket\b|\breport\b|\balcohol\b|\bspirits\b|\bbeverage\b", n):
        return True
    return False


def normalize_company_name(name: str) -> str:
    name = normalize_text(name)
    name = re.sub(r"\s*[\|\-–—]\s*.*$", "", name).strip()
    name = re.sub(r"\b(home|homepage|official site|official website)\b", "", name, flags=re.I).strip()
    return name.strip(" ,.-")


def extract_company_name(title: str, html: str, dom: str) -> str:
    soup = BeautifulSoup(html, "html.parser")

    candidates = []

    for key, value in [
        ("property", "og:site_name"),
        ("name", "application-name"),
        ("name", "apple-mobile-web-app-title"),
        ("name", "site_name"),
        ("property", "al:ios:app_name"),
    ]:
        c = meta_content(soup, key, value)
        if c:
            candidates.append(c)

    page_title = ""
    if soup.title and soup.title.string:
        page_title = clean_title_candidate(soup.title.string)
        if page_title:
            candidates.append(page_title)

    h1 = soup.find("h1")
    if h1:
        h1_text = normalize_text(h1.get_text(" ", strip=True))
        if h1_text and len(h1_text) <= 60:
            candidates.append(h1_text)

    brand_text = find_brandish_text(soup)
    if brand_text:
        candidates.append(brand_text)

    cleaned_title = clean_title_candidate(title)
    if cleaned_title:
        candidates.append(cleaned_title)

    best = ""
    best_score = -999

    for cand in candidates:
        cand = normalize_company_name(cand)
        if not cand:
            continue

        score = 0
        words = cand.split()
        low = cand.lower()

        if bad_company_name(cand):
            score -= 20

        if COMPANY_SUFFIX_KEEP.search(cand):
            score += 5

        if 1 <= len(words) <= 5:
            score += 4
        elif len(words) <= 8:
            score += 1
        else:
            score -= 4

        if len(cand) <= 35:
            score += 3
        elif len(cand) <= 60:
            score += 1
        else:
            score -= 3

        if re.search(r"\b(contact|about|products|solutions|home|welcome)\b", low):
            score -= 5

        if re.search(r"\bgroup\b", low):
            score += 1

        base = company_group_from_domain(dom)
        if base and base in re.sub(r"[^a-z0-9]", "", low):
            score += 5

        if re.search(r"\bmanufacturer\b|\bsupplier\b|\bdistributor\b", low) and len(words) > 4:
            score -= 3

        if score > best_score:
            best_score = score
            best = cand

    if not best or bad_company_name(best):
        return guess_company_from_domain(dom)

    return best


def classify_type(text: str) -> str:
    low = text.lower()
    best_type, best_score = "Needs review", 0
    for type_name, keys in TYPE_RULES.items():
        score = sum(1 for k in keys if k.lower() in low)
        if score > best_score:
            best_type, best_score = type_name, score
    return best_type


def infer_country(dom: str, text: str) -> str:
    suffix_map = {
        ".de": "Germany", ".fr": "France", ".it": "Italy", ".nl": "Netherlands", ".be": "Belgium",
        ".pl": "Poland", ".co.uk": "United Kingdom", ".uk": "United Kingdom", ".es": "Spain",
        ".cn": "China", ".jp": "Japan", ".kr": "South Korea", ".tw": "Taiwan", ".sg": "Singapore",
        ".my": "Malaysia", ".th": "Thailand", ".vn": "Vietnam", ".us": "USA", ".ca": "Canada"
    }
    for suffix, country in sorted(suffix_map.items(), key=lambda x: len(x[0]), reverse=True):
        if dom.endswith(suffix):
            return country

    low = text.lower()
    checks = [
        ("germany", "Germany"), ("france", "France"), ("italy", "Italy"), ("netherlands", "Netherlands"),
        ("belgium", "Belgium"), ("poland", "Poland"), ("united kingdom", "United Kingdom"),
        ("china", "China"), ("japan", "Japan"), ("korea", "South Korea"), ("taiwan", "Taiwan"),
        ("singapore", "Singapore"), ("malaysia", "Malaysia"), ("thailand", "Thailand"),
        ("vietnam", "Vietnam"), ("usa", "USA"), ("united states", "USA"), ("canada", "Canada"),
    ]
    for needle, country in checks:
        if needle in low:
            return country
    return ""


def choose_best_email(emails: list[str], dom: str, prefer_domain_email: bool) -> str:
    if not emails:
        return ""
    if not prefer_domain_email:
        return emails[0]
    domain_emails = [e for e in emails if e.lower().endswith("@" + dom)]
    if domain_emails:
        preferred = sorted(
            domain_emails,
            key=lambda e: (
                0 if e.lower().startswith(("sales@", "info@", "contact@", "business@", "office@", "export@")) else 1,
                len(e)
            )
        )
        return preferred[0]
    return emails[0]


def extract_mailto_emails(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if href.lower().startswith("mailto:"):
            email = href.split(":", 1)[1].split("?", 1)[0].strip()
            if email:
                out.append(email)
    return out


def unique_clean(values: Iterable[str]) -> list[str]:
    out, seen = [], set()
    for v in values:
        v2 = re.sub(r"\s+", "", (v or "").strip())
        if not v2:
            continue
        key = v2.lower()
        if key not in seen:
            seen.add(key)
            out.append(v2)
    return out


def extract_contacts(html: str, dom: str, prefer_domain_email: bool) -> tuple[str, str, str]:
    emails = unique_clean(EMAIL_RE.findall(html) + extract_mailto_emails(html))
    phones = unique_clean(PHONE_RE.findall(html))
    linkedins = [x for x in unique_clean(LINKEDIN_RE.findall(html)) if "/company/" in x or "/in/" in x]
    email = choose_best_email(emails, dom, prefer_domain_email)
    phone = phones[0] if phones else ""
    linkedin = linkedins[0] if linkedins else ""
    return email, phone, linkedin


def text_from_html(html: str, max_len: int = 14000) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ", strip=True))[:max_len]


def collect_candidate_contact_urls(base_url: str, html: str, limit: int) -> list[str]:
    urls, seen = [], set()
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        text = a.get_text(" ", strip=True).lower()
        href_l = href.lower()
        if any(x in href_l for x in ["contact", "about", "company", "kontakt", "contatti", "nous-contacter", "profile", "products"]) or \
           any(x in text for x in ["contact", "about", "company", "profile", "products", "kontakt", "contatti", "联系我们", "会社概要", "お問い合わせ"]):
            full = urljoin(base_url, href)
            if full not in seen:
                seen.add(full)
                urls.append(full)
    for path in ["/contact", "/contact-us", "/about", "/company", "/products", "/en/contact"]:
        full = urljoin(base_url, path)
        if full not in seen:
            seen.add(full)
            urls.append(full)
    return urls[:limit]


def pick_best_contact_page(sess: requests.Session, base_url: str, html: str, cfg: dict) -> tuple[str, str]:
    candidates = collect_candidate_contact_urls(base_url, html, int(cfg.get("max_contact_pages", 6)))
    best_url, best_html, best_score = base_url, html, 0
    for url in candidates:
        body, status = fetch(sess, url, cfg)
        if not body or status >= 400:
            continue
        low = body.lower()
        score = 0
        if "@" in low:
            score += 30
        if "linkedin.com" in low:
            score += 10
        if re.search(r"\bcontact\b|\bkontakt\b|联系我们|お問い合わせ", low):
            score += 10
        if re.search(r"\bcompany\b|\babout\b|会社概要", low):
            score += 8
        if score > best_score:
            best_url, best_html, best_score = url, body, score
    return best_url, best_html


def score_row(title: str, snippet: str, full_text: str, type_name: str, email: str, linkedin: str, contact_url: str, dom: str, cfg: dict) -> tuple[int, str]:
    score = 0
    reasons = []
    combined = f"{title} {snippet} {full_text}".lower()

    neg_title_hits = count_hits(f"{title} {snippet}", BLOCKED_TITLE_PATTERNS)
    if neg_title_hits:
        score -= neg_title_hits * 9
        reasons.append(f"neg_title={neg_title_hits}")

    neg_page_hits = count_hits(full_text, NEGATIVE_PAGE_PATTERNS)
    if neg_page_hits:
        score -= neg_page_hits * 4
        reasons.append(f"neg_page={neg_page_hits}")

    pos_hits = count_hits(full_text, COMPANY_POSITIVE_PATTERNS)
    if pos_hits:
        score += pos_hits * 2
        reasons.append(f"company_signals={pos_hits}")

    include_hits = sum(1 for k in (cfg.get("include_keywords", []) or []) if k.lower() in combined)
    exclude_hits = sum(1 for k in (cfg.get("exclude_keywords", []) or []) if k.lower() in combined)

    if include_hits:
        score += include_hits * 2
        reasons.append(f"include_hits={include_hits}")

    if exclude_hits:
        score -= exclude_hits * 3
        reasons.append(f"exclude_hits={exclude_hits}")

    if type_name != "Needs review":
        score += 6
        reasons.append("typed")

    if email:
        if dom and email.lower().endswith("@" + dom):
            score += 8
            reasons.append("domain_email")
        else:
            score += 3
            reasons.append("email")

    if linkedin:
        score += 2
        reasons.append("linkedin")

    if contact_url:
        score += 2
        reasons.append("contact_page")

    if re.search(r"\bproducts?\b|\bsolutions?\b|\bmanufacturer\b|\bsupplier\b|\bdistributor\b|\braw materials\b", full_text, re.I):
        score += 4
        reasons.append("company_words")

    return score, ",".join(reasons)


def bad_title_or_snippet(title: str, snippet: str) -> bool:
    return count_hits(f"{title} {snippet}", BLOCKED_TITLE_PATTERNS) >= 1


def manual_priority(score: int, email: str, linkedin: str, type_name: str) -> str:
    if score >= 19 and (email or linkedin) and type_name != "Needs review":
        return "A"
    if score >= 14:
        return "B"
    return "C"


def csv_header() -> list[str]:
    return [
        "company", "industry_type", "country", "website", "contact_url",
        "email", "phone", "linkedin", "score", "query", "reason", "source",
        "company_group", "manual_priority"
    ]


def ensure_csv(path: str):
    p = Path(path)
    if not p.exists():
        with p.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(csv_header())


def append_csv(path: str, row: LeadRow):
    ensure_csv(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([
            row.company, row.industry_type, row.country, row.website, row.contact_url,
            row.email, row.phone, row.linkedin, row.score, row.query, row.reason, row.source,
            row.company_group, row.manual_priority
        ])


def append_jsonl(path: str, row: LeadRow):
    Path(path).touch(exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(row), ensure_ascii=False) + "\n")


def append_raw_log(path: str, payload: dict):
    exists = Path(path).exists()
    with open(path, "a", newline="", encoding="utf-8") as f:
        fieldnames = ["query", "title", "url", "domain", "decision", "score", "reason", "source"]
        w = csv.DictWriter(f, fieldnames=fieldnames)
        if not exists:
            w.writeheader()
        w.writerow(payload)


def load_seen_values(path: str) -> set[str]:
    p = Path(path)
    if not p.exists():
        return set()
    return {
        line.strip().lower()
        for line in p.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def append_seen_value(path: str, value: str):
    value = (value or "").strip().lower()
    if not value:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(value + "\n")


def load_seen_domains_from_master_csv(path: str) -> set[str]:
    p = Path(path)
    if not p.exists():
        return set()
    seen = set()
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            dom = root_domain(row.get("website", "") or "")
            if dom:
                seen.add(dom)
    return seen


def load_seen_companies_from_master_csv(path: str) -> set[str]:
    p = Path(path)
    if not p.exists():
        return set()
    seen = set()
    with open(path, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            company = normalize_company_key(row.get("company", "") or "")
            if company:
                seen.add(company)
    return seen


def dedupe_rows(rows: list[dict]) -> list[dict]:
    out = []
    seen = set()

    for row in rows:
        dom = root_domain(row["website"])
        company = normalize_company_name(row["company"]).lower()
        group = row.get("company_group", "") or company_group_from_domain(dom)

        key_candidates = [
            ("dom_company", dom, company),
            ("group_company", group, company),
            ("group_type", group, row.get("industry_type", "")),
        ]

        if any(k in seen for k in key_candidates):
            continue

        for k in key_candidates:
            seen.add(k)

        out.append(row)

    return out


def dedupe_and_clean(csv_in: str, csv_out: str) -> int:
    rows = []

    with open(csv_in, "r", newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            rows.append(row)

    rows = dedupe_rows(rows)

    priority_order = {"A": 0, "B": 1, "C": 2}
    rows.sort(key=lambda r: (
        priority_order.get(r.get("manual_priority", "C"), 2),
        -int(float(r.get("score", "0") or 0)),
        r.get("company", "").lower()
    ))

    with open(csv_out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=csv_header())
        w.writeheader()
        for row in rows:
            w.writerow(row)

    return len(rows)


def region_mismatch(region_name: str, country: str) -> bool:
    if not region_name or not country:
        return False
    rn = region_name.lower().strip()
    c = country.lower().strip()

    region_map = {
        "europe": {
            "germany", "france", "italy", "netherlands", "belgium", "poland",
            "united kingdom", "spain", "switzerland", "austria", "czech republic",
            "czechia", "denmark", "sweden", "norway", "finland", "portugal", "romania"
        },
        "usa": {"usa", "united states", "canada"},
        "china": {"china"},
        "japan": {"japan"},
        "asia": {"china", "japan", "south korea", "taiwan", "singapore", "malaysia", "thailand", "vietnam", "india"},
    }

    allowed = region_map.get(rn)
    if not allowed:
        return False
    return c not in allowed


def bootstrap_seen_sets(cfg: dict) -> tuple[set[str], set[str]]:
    seen_domains = set()
    seen_companies = set()

    master_csv = cfg.get("master_csv", "master_companies.csv")
    seen_domains_file = cfg.get("seen_domains_file", "seen_domains.txt")
    seen_company_names_file = cfg.get("seen_company_names_file", "")

    if cfg.get("skip_seen_domains", True):
        seen_domains |= load_seen_domains_from_master_csv(master_csv)
        seen_domains |= load_seen_values(seen_domains_file)

    if cfg.get("skip_seen_company_names", False):
        seen_companies |= load_seen_companies_from_master_csv(master_csv)
        if seen_company_names_file:
            seen_companies |= load_seen_values(seen_company_names_file)

    return seen_domains, seen_companies


def save_to_master(cfg: dict, row: LeadRow):
    if not cfg.get("append_to_master", True):
        return
    append_csv(cfg.get("master_csv", "master_companies.csv"), row)
    append_jsonl(cfg.get("master_jsonl", "master_companies.jsonl"), row)


def remember_seen(cfg: dict, dom: str, company: str, seen_domains: set[str], seen_companies: set[str]):
    if cfg.get("skip_seen_domains", True):
        seen_file = cfg.get("seen_domains_file", "seen_domains.txt")
        if dom and dom not in seen_domains:
            append_seen_value(seen_file, dom)
            seen_domains.add(dom)

    if cfg.get("skip_seen_company_names", False):
        company_key = normalize_company_key(company)
        seen_company_names_file = cfg.get("seen_company_names_file", "")
        if company_key and company_key not in seen_companies:
            if seen_company_names_file:
                append_seen_value(seen_company_names_file, company_key)
            seen_companies.add(company_key)


def run(cfg: dict, provider: str, output_prefix: str):
    raw_csv = f"{output_prefix}_raw_kept.csv"
    clean_csv = f"{output_prefix}_clean.csv"
    jsonl_path = f"{output_prefix}.jsonl"
    raw_log_csv = f"{output_prefix}_raw_log.csv"

    ensure_csv(raw_csv)
    Path(jsonl_path).touch(exist_ok=True)

    sess = session()
    max_results = int(cfg.get("max_results", 15))
    sleep_min = float(cfg.get("sleep_min", 0.2))
    sleep_max = float(cfg.get("sleep_max", 0.5))
    region_name = cfg.get("region_name", "")

    seen_domains, seen_companies = bootstrap_seen_sets(cfg)

    print(f"[INFO] Provider: {provider}", flush=True)
    print(f"[INFO] strict_company_mode: {cfg.get('strict_company_mode', True)}", flush=True)
    print(f"[INFO] region_name: {region_name}", flush=True)
    print(f"[INFO] Queries: {len(cfg.get('queries', []))}", flush=True)
    print(f"[INFO] Seen domains loaded: {len(seen_domains)}", flush=True)
    print(f"[INFO] Seen companies loaded: {len(seen_companies)}", flush=True)

    kept = 0

    for query in cfg.get("queries", []):
        print(f"[INFO] Query: {query}", flush=True)
        try:
            results = search_results(provider, cfg, query, max_results)
        except Exception as exc:
            print(f"[WARN] Search failed: {exc}", flush=True)
            continue

        print(f"[INFO] Found results: {len(results)}", flush=True)

        for idx, result in enumerate(results, start=1):
            title = result.get("title", "")
            url = result.get("url", "")
            snippet = result.get("snippet", "")
            source = result.get("source", provider)
            dom = root_domain(url)

            print(f"[FETCH] {idx}/{len(results)} {url}", flush=True)

            if not dom:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": "",
                    "decision": "drop", "score": 0, "reason": "bad_domain", "source": source
                })
                continue

            if cfg.get("skip_seen_domains", True) and dom in seen_domains:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -999, "reason": "already_seen_domain", "source": source
                })
                continue

            if has_blocked_domain(dom, cfg.get("blocked_domains", []) or []):
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -100, "reason": "blocked_domain", "source": source
                })
                continue

            if bad_title_or_snippet(title, snippet):
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -20, "reason": "bad_title_or_snippet", "source": source
                })
                continue

            html, status = fetch(sess, url, cfg)
            if not html:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": 0, "reason": f"fetch_failed_status={status}", "source": source
                })
                continue

            base_url = f"{parsed(url).scheme or 'https'}://{dom}"
            contact_url, contact_html = pick_best_contact_page(sess, base_url, html, cfg)
            full_text = f"{text_from_html(html)} {text_from_html(contact_html, 6000)}"

            company = extract_company_name(title, html, dom)
            if bad_company_name(company):
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -15, "reason": "bad_company_name", "source": source
                })
                continue

            company_key = normalize_company_key(company)
            if cfg.get("skip_seen_company_names", False) and company_key and company_key in seen_companies:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -998, "reason": "already_seen_company", "source": source
                })
                continue

            type_name = classify_type(full_text)
            email, phone, linkedin = extract_contacts(
                html + "\n" + contact_html,
                dom,
                bool(cfg.get("prefer_domain_email", True))
            )
            country = infer_country(dom, full_text)

            if cfg.get("drop_country_mismatch", False) and region_mismatch(region_name, country):
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -10, "reason": f"country_mismatch:{country}", "source": source
                })
                continue

            score, reason = score_row(title, snippet, full_text, type_name, email, linkedin, contact_url, dom, cfg)

            if cfg.get("strict_company_mode", True):
                company_signals = count_hits(full_text, COMPANY_POSITIVE_PATTERNS)
                if company_signals < 1 and not email and not linkedin:
                    append_raw_log(raw_log_csv, {
                        "query": query, "title": title, "url": url, "domain": dom,
                        "decision": "drop", "score": score,
                        "reason": f"{reason},strict_no_company_signal".strip(","),
                        "source": source
                    })
                    continue

            if cfg.get("drop_if_no_email_and_no_linkedin", False) and not email and not linkedin:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": score,
                    "reason": f"{reason},no_email_no_linkedin".strip(","),
                    "source": source
                })
                continue

            if score < int(cfg.get("min_score_keep", 13)):
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": score, "reason": reason, "source": source
                })
                continue

            row = LeadRow(
                company=company,
                industry_type=type_name,
                country=country,
                website=base_url,
                contact_url=contact_url,
                email=email,
                phone=phone,
                linkedin=linkedin,
                score=score,
                query=query,
                reason=reason,
                source=source,
                company_group=company_group_from_domain(dom),
                manual_priority=manual_priority(score, email, linkedin, type_name),
            )

            append_csv(raw_csv, row)
            append_jsonl(jsonl_path, row)

            save_to_master(cfg, row)
            remember_seen(cfg, dom, company, seen_domains, seen_companies)

            append_raw_log(raw_log_csv, {
                "query": query, "title": title, "url": url, "domain": dom,
                "decision": "keep", "score": score, "reason": reason, "source": source
            })

            kept += 1
            print(f"[KEEP] {row.company} | {row.industry_type} | {row.country} | {row.manual_priority} | {row.website}", flush=True)
            time.sleep(random.uniform(sleep_min, sleep_max))

    final_rows = dedupe_and_clean(raw_csv, clean_csv)

    print(f"[DONE] Saved RAW kept CSV: {raw_csv}", flush=True)
    print(f"[DONE] Saved CLEAN CSV: {clean_csv}", flush=True)
    print(f"[DONE] Saved JSONL: {jsonl_path}", flush=True)
    print(f"[DONE] Saved RAW LOG: {raw_log_csv}", flush=True)
    print(f"[DONE] Raw kept rows before dedupe: {kept}", flush=True)
    print(f"[DONE] Final rows after dedupe/grouping: {final_rows}", flush=True)
    print(f"[DONE] Master CSV: {cfg.get('master_csv', 'master_companies.csv')}", flush=True)
    print(f"[DONE] Seen domains file: {cfg.get('seen_domains_file', 'seen_domains.txt')}", flush=True)


def main():
    p = argparse.ArgumentParser(description="Lead research v8: remembers previous searches and keeps only new leads")
    p.add_argument("--config", required=True)
    p.add_argument("--provider", choices=["ddgs", "serper"], default="ddgs")
    p.add_argument("--output-prefix", required=True)
    args = p.parse_args()

    cfg = load_config(args.config)
    run(cfg, args.provider, args.output_prefix)


if __name__ == "__main__":
    main()
