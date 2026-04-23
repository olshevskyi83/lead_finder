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

CORPORATE_EMAIL_PREFIXES = (
    "sales@", "info@", "contact@", "office@", "business@", "export@", "marketing@"
)

GENERIC_FREE_EMAIL_DOMAINS = {
    "gmail.com", "outlook.com", "hotmail.com", "yahoo.com", "icloud.com",
    "aol.com", "proton.me", "protonmail.com", "gmx.de", "gmx.com", "mail.com"
}

BLOCKED_DOMAINS = {
    "alibaba.com", "made-in-china.com", "europages.com", "europages.co.uk", "kompass.com",
    "wlw.de", "wlw.at", "wlw.ch", "wlw.com",
    "zoominfo.com", "yellowpages.com", "yellowpages.ca",
    "amazon.com", "amazon.de", "ebay.com",
    "facebook.com", "instagram.com", "x.com", "twitter.com", "youtube.com",
    "pinterest.com", "tiktok.com", "vk.com",
    "wikipedia.org", "globalsources.com", "exporthub.com", "tradeindia.com", "bizvibe.com",
    "dnb.com", "crunchbase.com", "chemeurope.com", "specialchem.com",
    "cosdna.com", "cosmileeurope.eu", "imarcgroup.com", "mordorintelligence.com",
    "chemicalresearchinsight.com", "sanudotrade.com", "blogulr.com",
    "maximizemarketresearch.com", "sphericalinsights.com", "industrystock.com",
    "formulatorsampleshop.eu", "shop.skinchakra.eu", "skinchakra.eu",
    "ec.europa.eu", "cbi.eu", "consent.yahoo.com", "yahoo.com",
    "openpr.com", "globenewswire.com", "prnewswire.com", "marketresearchfuture.com",
    "grandviewresearch.com", "fortunebusinessinsights.com", "marketsandmarkets.com",
    "premiumbeautynews.com", "shoeinfonet.com", "cosmeticindex.com",
    "thomasnet.com", "listcompany.org", "companylist.org", "supplierlist.com",
    "dom.mail.ru", "bundestag.de", "museum-digital.de"
}

BLOCKED_SUBDOMAIN_PREFIXES = {
    "shop", "jobs", "job", "career", "careers", "blog", "news", "media",
    "magazine", "press", "help", "support", "forum", "wiki", "docs",
    "store", "cart", "checkout", "m", "amp"
}

HARD_BLOCK_TITLE_PATTERNS = [
    r"\bmarket report\b", r"\bforecast\b", r"\banalysis\b", r"\bresearch\b",
    r"\btop 10\b", r"\btop ten\b", r"\btop 9\b", r"\btop 5\b",
    r"\bfull list\b", r"\blist of\b", r"\bdirectory\b",
    r"\bjobs\b", r"\bcareer\b", r"\bkarriere\b", r"\bvacancy\b", r"\bvacancies\b",
    r"\bchemical distributor database\b", r"\bbuyer'?s guide\b"
]

SOFT_NEGATIVE_TITLE_PATTERNS = [
    r"\bmanufacturers?\b", r"\bsuppliers?\b", r"\bcompanies in\b",
    r"\bcompare\b", r"\bbest\b", r"\bnews\b", r"\bblog\b",
    r"\bcase study\b", r"\binsights?\b", r"\btrends?\b"
]

NEGATIVE_PAGE_PATTERNS = [
    r"\bprivacy policy\b", r"\bcookie\b", r"\bterms\b", r"\blogin\b",
    r"\bregister\b", r"\bregistrieren\b", r"\bmagazine\b",
    r"\bpress release\b", r"\bnewsletter\b", r"\bpress\b",
    r"\bnewsroom\b", r"\bresource center\b", r"\bdownload report\b",
    r"\bwhite paper\b", r"\btop \d+\b", r"\bfull list\b",
    r"\blargest\b", r"\bbest\b", r"\bcompare\b", r"\bmarket intelligence\b"
]

COMPANY_POSITIVE_PATTERNS = [
    r"\babout us\b", r"\bcompany profile\b", r"\bcontact us\b", r"\bcontact\b",
    r"\bproducts\b", r"\bproduct\b", r"\bsolutions\b", r"\bmanufacturer\b",
    r"\bsupplier\b", r"\bdistributor\b", r"\bfactory\b", r"\bplant\b",
    r"\bour company\b", r"\bwho we are\b", r"\bapplications\b",
    r"\bingredients\b", r"\braw materials\b", r"\btechnical data\b",
    r"\bproduct range\b", r"\bheadquarters\b", r"\bproduction\b",
    r"\bportfolio\b", r"\bcompany\b", r"\bmanufacturing\b",
    r"\bcontact details\b", r"\blocation\b", r"\baddress\b"
]

BUYER_ROLE_PATTERNS = [
    r"\bmanufacturer\b", r"\bproducer\b", r"\bsupplier\b", r"\bdistributor\b",
    r"\braw materials?\b", r"\bingredients?\b", r"\bspecialty chemicals?\b",
    r"\bchemical distribution\b", r"\bprivate label\b", r"\bwhite label\b",
    r"\boem\b", r"\bcontract manufacturer\b", r"\boleochemical\b",
    r"\bpersonal care ingredients\b", r"\bcosmetic raw materials\b",
    r"\bleather chemicals?\b", r"\bshoe care\b", r"\bleather care\b",
    r"\banimal health\b", r"\bveterinary\b"
]

DIRECTORY_OR_LIST_PATTERNS = [
    r"\bdirectory\b", r"\bmarketplace\b",
    r"\btop \d+\b", r"\bfull list\b", r"\blist of\b", r"\bcompare\b",
    r"\bwholesale\b", r"\bvendors?\b", r"\bcompanies in\b", r"\bbuyers guide\b",
    r"\bdatabase\b", r"\bcompany database\b", r"\bsupplier directory\b",
    r"\bmanufacturer directory\b"
]

ARTICLE_PATTERNS = [
    r"\bnews\b", r"\bblog\b", r"\barticle\b", r"\bpress\b", r"\bpress release\b",
    r"\binsight\b", r"\bresearch\b", r"\breport\b", r"\bcase study\b", r"\bmagazine\b"
]

JOB_PATTERNS = [
    r"\bjobs\b", r"\bjob\b", r"\bcareer\b", r"\bcareers\b", r"\bvacancy\b",
    r"\bvacancies\b", r"\bstellenangebot\b", r"\bkarriere\b", r"\brecruiting\b"
]

SHOP_PATTERNS = [
    r"\bshop\b", r"\bstore\b", r"\bbuy now\b", r"\badd to cart\b", r"\bcheckout\b",
    r"\bshopping basket\b", r"\bshopping cart\b", r"\bwarenkorb\b"
]

SOCIAL_PATTERNS = [
    r"\bfollow us\b", r"\bshare on\b", r"\bwatch on tiktok\b", r"\bpinterest\b", r"\bvk\b"
]

GOVERNMENT_PATTERNS = [
    r"\bministry\b", r"\bgovernment\b", r"\bparliament\b", r"\bbundestag\b",
    r"\bembassy\b", r"\bconsulate\b", r"\bcommission\b", r"\bpublic authority\b"
]

MEDIA_PATTERNS = [
    r"\bmagazine\b", r"\bjournal\b", r"\bnewspaper\b", r"\bpublisher\b", r"\bmedia\b"
]

CONTACT_PATH_HINTS = [
    "contact", "contact-us", "about", "company", "unternehmen", "kontakt",
    "contatti", "nous-contacter", "profile", "products", "about-us", "who-we-are",
    "azienda", "firma", "empresa", "chi-siamo", "societe", "maatschappij", "会社概要"
]

LEGAL_SUFFIXES = (
    "gmbh", "ag", "kg", "gbr", "ug", "bv", "nv", "llc", "inc", "corp",
    "corporation", "limited", "ltd", "plc", "sa", "sas", "sarl", "spa",
    "srl", "sro", "oy", "ab", "aps", "group", "holding", "holdings"
)

GENERIC_BAD_COMPANY_WORDS = {
    "about", "contact", "products", "solutions", "welcome", "index",
    "register", "registrieren", "entdecken", "premium", "news", "blog",
    "jobs", "career", "germany", "france", "italy", "spain", "poland",
    "netherlands", "belgium", "directory", "suppliers", "manufacturers",
    "full", "list", "mail", "shop", "warenkorb", "chemical", "distributor",
    "database", "museum", "google", "pinterest", "tiktok"
}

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
    "sleep_min": 0.15,
    "sleep_max": 0.35,
    "ddgs_backend": "auto",
    "ddgs_region": "wt-wt",
    "include_keywords": [],
    "exclude_keywords": [
        "retail", "consumer", "store", "blog", "news",
        "market report", "directory", "analysis", "forecast",
        "alcohol", "spirits", "beverage", "jobs", "career"
    ],
    "blocked_domains": [],
    "strict_company_mode": False,
    "min_score_keep": 10,
    "drop_if_no_email_and_no_linkedin": False,
    "fetch_timeout_connect": 4,
    "fetch_timeout_read": 6,
    "max_contact_pages": 4,
    "prefer_domain_email": True,
    "region_name": "",
    "drop_country_mismatch": False,

    "skip_seen_domains": False,
    "seen_domains_file": "seen_domains.txt",
    "append_to_master": True,
    "master_csv": "master_companies.csv",
    "master_jsonl": "master_companies.jsonl",
    "seen_company_names_file": "",
    "skip_seen_company_names": False,

    "require_company_like_name": True,
    "drop_directory_like_pages": True,
    "drop_article_like_pages": True,
    "drop_job_like_pages": True,
    "drop_shop_like_pages": True,
    "require_relevance_signal": True,
    "penalize_free_email_only": True,
    "require_company_identity": True,
    "require_buyer_role_signal": False,
    "fetch_retries": 2,
    "fallback_to_homepage_on_fetch_fail": True,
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


def split_host(url_or_domain: str) -> list[str]:
    dom = url_or_domain if "://" not in url_or_domain else root_domain(url_or_domain)
    return [p for p in dom.lower().split(".") if p]


def company_group_from_domain(dom: str) -> str:
    parts = split_host(dom)
    if len(parts) >= 2:
        return parts[-2]
    return dom.lower().strip()


def normalize_company_key(name: str) -> str:
    name = normalize_text(name).lower()
    name = re.sub(r"[^a-z0-9а-яіїєёüöäß&\s]+", " ", name, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip()
    return name


def text_from_html(html: str, max_len: int = 14000) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ", strip=True))[:max_len]


def count_hits(text: str, patterns: Iterable[str]) -> int:
    low = text.lower()
    return sum(1 for pat in patterns if re.search(pat, low, re.I))


def has_blocked_domain(dom: str, extra_blocked: Iterable[str]) -> bool:
    dom = (dom or "").lower().strip()
    full_block = set(BLOCKED_DOMAINS) | set(extra_blocked or [])
    if any(dom == bad or dom.endswith("." + bad) for bad in full_block):
        return True

    host_parts = split_host(dom)
    if host_parts and host_parts[0] in BLOCKED_SUBDOMAIN_PREFIXES:
        return True

    return False


def is_shop_or_jobs_host(dom: str) -> bool:
    parts = split_host(dom)
    return bool(parts and parts[0] in BLOCKED_SUBDOMAIN_PREFIXES)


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
    last_status = 0
    for _ in range(int(cfg.get("fetch_retries", 2)) + 1):
        try:
            r = sess.get(
                url,
                timeout=(cfg.get("fetch_timeout_connect", 4), cfg.get("fetch_timeout_read", 6)),
                allow_redirects=True,
            )
            last_status = r.status_code
            if r.status_code >= 400:
                time.sleep(0.4)
                continue
            ctype = r.headers.get("Content-Type", "").lower()
            if "html" not in ctype:
                return "", r.status_code
            return r.text, r.status_code
        except Exception:
            last_status = 0
            time.sleep(0.4)
            continue
    return "", last_status


def meta_content(soup: BeautifulSoup, attr_name: str, attr_value: str) -> str:
    tag = soup.find("meta", attrs={attr_name: attr_value})
    if tag and tag.get("content"):
        return normalize_text(tag.get("content"))
    return ""


def clean_title_candidate(text: str) -> str:
    text = normalize_text(text)
    for sep in [" | ", " - ", " – ", " — ", " :: ", " / "]:
        parts = [p.strip() for p in text.split(sep) if p.strip()]
        if len(parts) >= 2:
            ranked = sorted(parts, key=lambda p: (len(p.split()) > 5, len(p)))
            text = ranked[0]
            break
    text = re.sub(r"\b(home|homepage|official site|official website)\b", "", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip(" |-–—:/")
    return text


def domain_base_token(dom: str) -> str:
    base = company_group_from_domain(dom)
    return re.sub(r"[^a-z0-9]", "", base.lower())


def guess_company_from_domain(dom: str) -> str:
    base = company_group_from_domain(dom)
    base = base.replace("-", " ").replace("_", " ").strip()
    return " ".join(w.capitalize() for w in base.split())


def has_legal_suffix(name: str) -> bool:
    low = normalize_text(name).lower()
    compact = low.replace(".", "")
    return any(re.search(rf"\b{re.escape(s)}\b", compact) for s in LEGAL_SUFFIXES)


def looks_like_domain_string(name: str) -> bool:
    low = normalize_text(name).lower()
    return "." in low and re.search(r"\.[a-z]{2,}$", low) is not None


def looks_like_call_to_action(name: str) -> bool:
    low = normalize_text(name).lower()
    if low in GENERIC_BAD_COMPANY_WORDS:
        return True
    if re.search(r"^(register|registrieren|discover|entdecken|learn more|read more)\b", low):
        return True
    if re.search(r"\b(entdecken sie|learn more|read more|click here)\b", low):
        return True
    return False


def looks_like_phrase_not_brand(name: str) -> bool:
    low = normalize_text(name).lower()
    words = low.split()

    if looks_like_domain_string(name):
        return True
    if looks_like_call_to_action(name):
        return True
    if re.search(r"\btop \d+\b", low):
        return True
    if re.search(r"\bfull list\b|\blist of\b|\bbest\b|\blargest\b", low):
        return True
    if re.search(r"\bnews\b|\bblog\b|\breport\b|\bresearch\b|\binsight\b|\bjobs?\b|\bcareer\b", low):
        return True
    if len(words) >= 7 and not has_legal_suffix(name):
        return True
    return False


def bad_company_name(name: str) -> bool:
    n = normalize_text(name).lower().strip(" ,.-")
    if not n:
        return True
    if n in GENERIC_BAD_COMPANY_WORDS:
        return True
    if len(n) <= 2:
        return True
    if re.fullmatch(r"page \d+", n):
        return True
    if looks_like_phrase_not_brand(name):
        return True

    tokens = [t for t in re.split(r"[^a-z0-9]+", n) if t]
    if len(tokens) == 1 and tokens[0] in GENERIC_BAD_COMPANY_WORDS:
        return True
    return False


def normalize_company_name(name: str) -> str:
    name = normalize_text(name)
    name = re.sub(r"\s*[\|\-–—]\s*.*$", "", name).strip()
    name = re.sub(r"\b(home|homepage|official site|official website)\b", "", name, flags=re.I).strip()
    return name.strip(" ,.-")


def company_name_score(cand: str, dom: str) -> int:
    cand = normalize_company_name(cand)
    if not cand:
        return -999

    score = 0
    low = cand.lower()
    words = cand.split()
    dtoken = domain_base_token(dom)
    compact = re.sub(r"[^a-z0-9]", "", low)

    if bad_company_name(cand):
        score -= 35

    if has_legal_suffix(cand):
        score += 8

    if 1 <= len(words) <= 4:
        score += 9
    elif len(words) <= 5:
        score += 3
    else:
        score -= 8

    if len(cand) <= 35:
        score += 5
    elif len(cand) <= 55:
        score += 1
    else:
        score -= 8

    if dtoken and dtoken in compact:
        score += 10

    if looks_like_domain_string(cand):
        score -= 12

    if re.search(r"\b(contact|about|products|solutions|home|welcome|news|blog|jobs|career)\b", low):
        score -= 8

    if len(words) == 1 and not has_legal_suffix(cand) and dtoken not in compact:
        score -= 8

    return score


def find_brandish_text(soup: BeautifulSoup) -> str:
    selectors = [
        "[class*=logo]", "[id*=logo]", "[class*=brand]", "[id*=brand]",
        ".site-title", ".site-name", ".navbar-brand",
        "header a", "header span", "header div",
        "nav a"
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
        if re.search(r"\b(menu|home|contact|products|solutions|search|login|register|jobs|career)\b", low):
            continue
        words = txt.split()
        if 1 <= len(words) <= 5:
            return txt

    return candidates[0] if candidates else ""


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
        score = company_name_score(cand, dom)
        if score > best_score:
            best_score = score
            best = normalize_company_name(cand)

    if not best or best_score < 2:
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
    dom = dom.lower()
    suffix_map = {
        ".de": "Germany", ".fr": "France", ".it": "Italy", ".nl": "Netherlands", ".be": "Belgium",
        ".pl": "Poland", ".co.uk": "United Kingdom", ".uk": "United Kingdom", ".es": "Spain",
        ".cn": "China", ".jp": "Japan", ".kr": "South Korea", ".tw": "Taiwan", ".sg": "Singapore",
        ".my": "Malaysia", ".th": "Thailand", ".vn": "Vietnam", ".us": "USA", ".ca": "Canada",
        ".at": "Austria", ".ch": "Switzerland", ".cz": "Czech Republic", ".se": "Sweden",
        ".dk": "Denmark", ".fi": "Finland", ".pt": "Portugal", ".ro": "Romania"
    }
    for suffix, country in sorted(suffix_map.items(), key=lambda x: len(x[0]), reverse=True):
        if dom.endswith(suffix):
            return country

    low = text.lower()
    checks = [
        (" germany ", "Germany"), (" france ", "France"), (" italy ", "Italy"),
        (" netherlands ", "Netherlands"), (" belgium ", "Belgium"), (" poland ", "Poland"),
        (" united kingdom ", "United Kingdom"), (" china ", "China"), (" japan ", "Japan"),
        (" south korea ", "South Korea"), (" taiwan ", "Taiwan"), (" singapore ", "Singapore"),
        (" malaysia ", "Malaysia"), (" thailand ", "Thailand"), (" vietnam ", "Vietnam"),
        (" united states ", "USA"), (" usa ", "USA"), (" canada ", "Canada"),
    ]
    wrapped = f" {low} "
    for needle, country in checks:
        if needle in wrapped:
            return country
    return ""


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


def choose_best_email(emails: list[str], dom: str, prefer_domain_email: bool) -> str:
    if not emails:
        return ""

    def rank(email: str):
        email_l = email.lower()
        email_dom = email_l.split("@")[-1] if "@" in email_l else ""
        same_dom = int(email_dom == dom.lower())
        corporate_pref = int(email_l.startswith(CORPORATE_EMAIL_PREFIXES))
        free_penalty = int(email_dom in GENERIC_FREE_EMAIL_DOMAINS)
        return (-same_dom, -corporate_pref, free_penalty, len(email))

    if prefer_domain_email:
        emails = sorted(emails, key=rank)
        return emails[0]
    return emails[0]


def extract_contacts(html: str, dom: str, prefer_domain_email: bool) -> tuple[str, str, str]:
    emails = unique_clean(EMAIL_RE.findall(html) + extract_mailto_emails(html))
    phones = unique_clean(PHONE_RE.findall(html))
    linkedins = [x for x in unique_clean(LINKEDIN_RE.findall(html)) if "/company/" in x or "/in/" in x]
    email = choose_best_email(emails, dom, prefer_domain_email)
    phone = phones[0] if phones else ""
    linkedin = linkedins[0] if linkedins else ""
    return email, phone, linkedin


def collect_candidate_contact_urls(base_url: str, html: str, limit: int) -> list[str]:
    urls, seen = [], set()
    soup = BeautifulSoup(html, "html.parser")

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        text = a.get_text(" ", strip=True).lower()
        href_l = href.lower()

        if any(x in href_l for x in CONTACT_PATH_HINTS) or any(x in text for x in CONTACT_PATH_HINTS):
            full = urljoin(base_url, href)
            if full not in seen:
                seen.add(full)
                urls.append(full)

    for path in [
        "/contact", "/contact-us", "/about", "/about-us", "/company",
        "/products", "/en/contact", "/en/about", "/kontakt", "/unternehmen"
    ]:
        full = urljoin(base_url, path)
        if full not in seen:
            seen.add(full)
            urls.append(full)

    return urls[:limit]


def classify_page_flags(title: str, snippet: str, full_text: str, url: str) -> dict:
    text = f"{title} {snippet} {full_text}".lower()
    path = parsed(url).path.lower()

    return {
        "hard_block_title": count_hits(f"{title} {snippet}", HARD_BLOCK_TITLE_PATTERNS) > 0,
        "soft_negative_title_hits": count_hits(f"{title} {snippet}", SOFT_NEGATIVE_TITLE_PATTERNS),
        "directory_hits": count_hits(text, DIRECTORY_OR_LIST_PATTERNS),
        "article_hits": count_hits(text, ARTICLE_PATTERNS),
        "job_hits": count_hits(text, JOB_PATTERNS),
        "shop_hits": count_hits(text, SHOP_PATTERNS),
        "social_hits": count_hits(text, SOCIAL_PATTERNS),
        "government_hits": count_hits(text, GOVERNMENT_PATTERNS),
        "media_hits": count_hits(text, MEDIA_PATTERNS),
        "neg_page_hits": count_hits(full_text, NEGATIVE_PAGE_PATTERNS),
        "bad_path_article": bool(re.search(r"/blog/|/news/|/article/|/insights?/|/reports?/", path)),
        "bad_path_directory": bool(re.search(r"/suppliers?/|/manufacturers?/|/directory/|/companies/", path)),
        "bad_path_category": bool(re.search(r"/product-category/|/category/|/tag/", path)),
        "bad_path_jobs": bool(re.search(r"/jobs?/|/career|/careers|/karriere", path)),
        "bad_path_shop": bool(re.search(r"/shop|/store|/cart|/checkout", path)),
        "company_page_markers": bool(re.search(r"\babout us\b|\bcompany profile\b|\bwho we are\b|\bproducts\b|\bcontact us\b", text)),
    }


def detect_entity_type(dom: str, title: str, snippet: str, full_text: str, flags: dict) -> tuple[str, str]:
    low = f"{title} {snippet} {full_text}".lower()

    if is_shop_or_jobs_host(dom):
        return "ecommerce", "bad_subdomain"

    if flags["government_hits"] >= 1 or re.search(r"\b\.gov\b|bundestag|ministerium|embassy|consulate", dom):
        return "government", "government_signal"

    if flags["social_hits"] >= 1 or any(x in dom for x in ["tiktok", "pinterest", "vk", "facebook", "instagram", "youtube", "x.com"]):
        return "social_platform", "social_signal"

    if flags["job_hits"] >= 1 or flags["bad_path_jobs"]:
        return "job_board", "job_signal"

    if flags["shop_hits"] >= 2 or flags["bad_path_shop"]:
        return "ecommerce", "shop_signal"

    if flags["directory_hits"] >= 2 or flags["bad_path_directory"]:
        return "directory", "directory_signal"

    if flags["article_hits"] >= 2 or flags["bad_path_article"] or flags["media_hits"] >= 1:
        return "media", "media_signal"

    if flags["company_page_markers"] or count_hits(low, COMPANY_POSITIVE_PATTERNS) >= 2:
        return "company_b2b", "company_markers"

    return "unknown", "unclear"


def page_type_score(flags: dict, entity_type: str) -> tuple[int, str]:
    score = 0
    reasons = []

    if flags["soft_negative_title_hits"]:
        score -= flags["soft_negative_title_hits"] * 4
        reasons.append(f"soft_title={flags['soft_negative_title_hits']}")

    if flags["directory_hits"]:
        score -= flags["directory_hits"] * 10
        reasons.append(f"directory_like={flags['directory_hits']}")

    if flags["article_hits"]:
        score -= flags["article_hits"] * 7
        reasons.append(f"article_like={flags['article_hits']}")

    if flags["job_hits"]:
        score -= flags["job_hits"] * 12
        reasons.append(f"job_like={flags['job_hits']}")

    if flags["shop_hits"]:
        score -= flags["shop_hits"] * 9
        reasons.append(f"shop_like={flags['shop_hits']}")

    if flags["neg_page_hits"]:
        score -= flags["neg_page_hits"] * 4
        reasons.append(f"neg_page={flags['neg_page_hits']}")

    if flags["bad_path_article"]:
        score -= 14
        reasons.append("bad_path_article")

    if flags["bad_path_directory"]:
        score -= 14
        reasons.append("bad_path_directory")

    if flags["bad_path_category"]:
        score -= 8
        reasons.append("bad_path_category")

    if flags["bad_path_jobs"]:
        score -= 18
        reasons.append("bad_path_jobs")

    if flags["bad_path_shop"]:
        score -= 16
        reasons.append("bad_path_shop")

    if flags["company_page_markers"]:
        score += 8
        reasons.append("company_page_markers")

    if entity_type == "company_b2b":
        score += 8
        reasons.append("entity_company_b2b")
    elif entity_type == "unknown":
        score -= 2
        reasons.append("entity_unknown")

    return score, ",".join(reasons)


def relevance_score(full_text: str, cfg: dict) -> tuple[int, str]:
    combined = full_text.lower()
    score = 0
    reasons = []

    include_hits = sum(1 for k in (cfg.get("include_keywords", []) or []) if k.lower() in combined)
    exclude_hits = sum(1 for k in (cfg.get("exclude_keywords", []) or []) if k.lower() in combined)

    if include_hits:
        score += include_hits * 4
        reasons.append(f"include_hits={include_hits}")

    if exclude_hits:
        score -= exclude_hits * 4
        reasons.append(f"exclude_hits={exclude_hits}")

    return score, ",".join(reasons)


def buyer_role_score(full_text: str) -> tuple[int, str]:
    hits = count_hits(full_text, BUYER_ROLE_PATTERNS)
    if hits == 0:
        return -2, "buyer_role=0"
    if hits == 1:
        return 4, "buyer_role=1"
    if hits == 2:
        return 8, "buyer_role=2"
    return 11 + (hits - 3), f"buyer_role={hits}"


def company_credibility_score(company: str, dom: str, full_text: str, title: str) -> tuple[int, str]:
    score = 0
    reasons = []

    cscore = company_name_score(company, dom)
    score += cscore
    reasons.append(f"company_name={cscore}")

    low = full_text.lower()
    pos_hits = count_hits(full_text, COMPANY_POSITIVE_PATTERNS)
    if pos_hits:
        score += pos_hits * 2
        reasons.append(f"company_signals={pos_hits}")

    if has_legal_suffix(company):
        score += 5
        reasons.append("legal_suffix")

    if re.search(r"\bmanufacturer\b|\bsupplier\b|\bspecialty chemicals?\b|\bdistributor\b|\bfactory\b|\bplant\b", low):
        score += 4
        reasons.append("industrial_words")

    if domain_base_token(dom) and domain_base_token(dom) in re.sub(r"[^a-z0-9]", "", company.lower()):
        score += 5
        reasons.append("domain_matches_name")

    if looks_like_domain_string(company):
        score -= 8
        reasons.append("name_is_domain")

    if title and company and company.lower() in title.lower():
        score += 2
        reasons.append("name_in_title")

    return score, ",".join(reasons)


def contact_quality_score(email: str, linkedin: str, phone: str, dom: str, cfg: dict) -> tuple[int, str]:
    score = 0
    reasons = []

    if email:
        email_dom = email.lower().split("@")[-1]
        if email_dom == dom.lower():
            score += 10
            reasons.append("domain_email")
        elif email_dom in GENERIC_FREE_EMAIL_DOMAINS:
            if cfg.get("penalize_free_email_only", True):
                score -= 6
                reasons.append("free_email")
        else:
            score += 2
            reasons.append("other_email")

        if email.lower().startswith(CORPORATE_EMAIL_PREFIXES):
            score += 3
            reasons.append("corp_prefix")

    if linkedin:
        score += 2
        reasons.append("linkedin")

    if phone:
        score += 2
        reasons.append("phone")

    return score, ",".join(reasons)


def has_company_identity(company: str, dom: str, full_text: str, email: str, linkedin: str) -> bool:
    cname_score = company_name_score(company, dom)
    legal = has_legal_suffix(company)
    domain_match = domain_base_token(dom) and domain_base_token(dom) in re.sub(r"[^a-z0-9]", "", company.lower())
    company_signals = count_hits(full_text, COMPANY_POSITIVE_PATTERNS)
    strong_contact = bool(email or linkedin)

    if cname_score >= 8:
        return True
    if legal and company_signals >= 1:
        return True
    if domain_match and company_signals >= 1:
        return True
    if legal and strong_contact:
        return True
    if cname_score >= 4 and strong_contact and company_signals >= 1:
        return True
    return False


def manual_priority(score: int, email: str, linkedin: str, type_name: str) -> str:
    if score >= 28 and (email or linkedin) and type_name != "Needs review":
        return "A"
    if score >= 20:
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


def summarize_reasons(*reason_parts: str) -> str:
    parts = []
    for item in reason_parts:
        if not item:
            continue
        parts.extend([x for x in item.split(",") if x.strip()])
    return ",".join(parts)


def run(cfg: dict, provider: str, output_prefix: str):
    raw_csv = f"{output_prefix}_raw_kept.csv"
    clean_csv = f"{output_prefix}_clean.csv"
    jsonl_path = f"{output_prefix}.jsonl"
    raw_log_csv = f"{output_prefix}_raw_log.csv"

    ensure_csv(raw_csv)
    Path(jsonl_path).touch(exist_ok=True)

    sess = session()
    max_results = int(cfg.get("max_results", 15))
    sleep_min = float(cfg.get("sleep_min", 0.15))
    sleep_max = float(cfg.get("sleep_max", 0.35))
    region_name = cfg.get("region_name", "")

    seen_domains, seen_companies = bootstrap_seen_sets(cfg)

    print(f"[INFO] Provider: {provider}", flush=True)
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
                    "decision": "drop", "score": -100, "reason": "blocked_domain_or_subdomain", "source": source
                })
                continue

            html, status = fetch(sess, url, cfg)
            base_url = f"{parsed(url).scheme or 'https'}://{dom}"
            if not html and cfg.get("fallback_to_homepage_on_fetch_fail", True):
                html, status = fetch(sess, base_url, cfg)
            if not html:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": 0, "reason": f"fetch_failed_status={status}", "source": source
                })
                continue

            full_text_home = text_from_html(html, 14000)

            flags = classify_page_flags(title, snippet, full_text_home, url)

            if flags["hard_block_title"]:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -70, "reason": "hard_block_title", "source": source
                })
                continue

            entity_type, entity_reason = detect_entity_type(dom, title, snippet, full_text_home, flags)
            if entity_type != "company_b2b" and entity_type != "unknown":
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -60, "reason": f"entity_type:{entity_type}:{entity_reason}", "source": source
                })
                continue

            page_score, page_reason = page_type_score(flags, entity_type)

            if cfg.get("drop_directory_like_pages", True) and flags["directory_hits"] >= 2 and entity_type != "company_b2b":
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": page_score, "reason": page_reason, "source": source
                })
                continue

            if cfg.get("drop_article_like_pages", True) and flags["article_hits"] >= 2 and entity_type != "company_b2b":
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": page_score, "reason": page_reason, "source": source
                })
                continue

            if cfg.get("drop_job_like_pages", True) and flags["job_hits"] >= 1 and entity_type != "company_b2b":
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": page_score, "reason": page_reason, "source": source
                })
                continue

            if cfg.get("drop_shop_like_pages", True) and (flags["shop_hits"] >= 2 or is_shop_or_jobs_host(dom)) and entity_type != "company_b2b":
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": page_score, "reason": summarize_reasons(page_reason, "shop_or_bad_subdomain"), "source": source
                })
                continue

            best_contact_url = base_url
            best_contact_html = html
            best_contact_score = -999

            for candidate_url in collect_candidate_contact_urls(base_url, html, int(cfg.get("max_contact_pages", 4))):
                cdom = root_domain(candidate_url)
                if is_shop_or_jobs_host(cdom):
                    continue

                body, st = fetch(sess, candidate_url, cfg)
                if not body or st >= 400:
                    continue

                c_email, c_phone, c_linkedin = extract_contacts(body, dom, bool(cfg.get("prefer_domain_email", True)))
                cscore, _ = contact_quality_score(c_email, c_linkedin, c_phone, dom, cfg)
                if re.search(r"\bcontact\b|\babout\b|\bcompany\b|会社概要|联系我们|unternehmen|kontakt", body.lower()):
                    cscore += 5

                if cscore > best_contact_score:
                    best_contact_score = cscore
                    best_contact_url = candidate_url
                    best_contact_html = body

            contact_url = best_contact_url
            contact_html = best_contact_html

            company = extract_company_name(title, html, dom)
            if cfg.get("require_company_like_name", True) and bad_company_name(company):
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -40, "reason": f"bad_company_name:{company}", "source": source
                })
                continue

            company_key = normalize_company_key(company)
            if cfg.get("skip_seen_company_names", False) and company_key and company_key in seen_companies:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": -998, "reason": "already_seen_company", "source": source
                })
                continue

            full_text = f"{full_text_home} {text_from_html(contact_html, 7000)}"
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
                    "decision": "drop", "score": -12, "reason": f"country_mismatch:{country}", "source": source
                })
                continue

            rel_score, rel_reason = relevance_score(full_text, cfg)
            role_score, role_reason = buyer_role_score(full_text)
            comp_score, comp_reason = company_credibility_score(company, dom, full_text, title)
            con_score, con_reason = contact_quality_score(email, linkedin, phone, dom, cfg)

            typed_bonus = 6 if type_name != "Needs review" else 0
            typed_reason = "typed" if type_name != "Needs review" else "needs_review"

            score = page_score + rel_score + role_score + comp_score + con_score + typed_bonus
            reason = summarize_reasons(
                f"entity_type:{entity_type}",
                page_reason,
                rel_reason,
                role_reason,
                comp_reason,
                con_reason,
                typed_reason
            )

            if cfg.get("strict_company_mode", True):
                company_signals = count_hits(full_text, COMPANY_POSITIVE_PATTERNS)
                if company_signals < 1 and not email and not linkedin:
                    append_raw_log(raw_log_csv, {
                        "query": query, "title": title, "url": url, "domain": dom,
                        "decision": "drop", "score": score,
                        "reason": summarize_reasons(reason, "strict_no_company_signal"),
                        "source": source
                    })
                    continue

            if cfg.get("require_relevance_signal", True):
                if rel_score < 0 and type_name == "Needs review" and not email and not linkedin:
                    append_raw_log(raw_log_csv, {
                        "query": query, "title": title, "url": url, "domain": dom,
                        "decision": "drop", "score": score,
                        "reason": summarize_reasons(reason, "weak_relevance"),
                        "source": source
                    })
                    continue

            if cfg.get("require_buyer_role_signal", True) and role_score < 0 and type_name == "Needs review" and not email and not linkedin:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": score,
                    "reason": summarize_reasons(reason, "no_buyer_role_signal"),
                    "source": source
                })
                continue

            if cfg.get("require_company_identity", True):
                if not has_company_identity(company, dom, full_text, email, linkedin):
                    append_raw_log(raw_log_csv, {
                        "query": query, "title": title, "url": url, "domain": dom,
                        "decision": "drop", "score": score,
                        "reason": summarize_reasons(reason, "weak_company_identity"),
                        "source": source
                    })
                    continue

            if cfg.get("drop_if_no_email_and_no_linkedin", False) and not email and not linkedin:
                append_raw_log(raw_log_csv, {
                    "query": query, "title": title, "url": url, "domain": dom,
                    "decision": "drop", "score": score,
                    "reason": summarize_reasons(reason, "no_email_no_linkedin"),
                    "source": source
                })
                continue

            if score < int(cfg.get("min_score_keep", 18)):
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
    p = argparse.ArgumentParser(
        description="Lead research v11: entity-type + buyer-role filtering for cleaner B2B lead discovery"
    )
    p.add_argument("--config", required=True)
    p.add_argument("--provider", choices=["ddgs", "serper"], default="ddgs")
    p.add_argument("--output-prefix", required=True)
    p.add_argument("--fresh-run", action="store_true", help="ignore seen domains/companies and do not poison current run with old state")
    p.add_argument("--loose", action="store_true", help="relax strict filters to recover more real company sites")
    args = p.parse_args()

    cfg = load_config(args.config)
    if args.fresh_run:
        cfg["skip_seen_domains"] = False
        cfg["skip_seen_company_names"] = False
    if args.loose:
        cfg["strict_company_mode"] = False
        cfg["require_buyer_role_signal"] = False
        cfg["min_score_keep"] = min(int(cfg.get("min_score_keep", 10)), 10)
    run(cfg, args.provider, args.output_prefix)


if __name__ == "__main__":
    main()
