#!/usr/bin/env python3
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import re
import sys
import time
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Iterable
from urllib.parse import urlparse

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
LINKEDIN_COMPANY_RE = re.compile(r"https?://(?:[a-z]{2,3}\.)?linkedin\.com/company/[^\s\"'?#]+", re.I)
WEBSITE_IN_TEXT_RE = re.compile(
    r"https?://(?:www\.)?(?!linkedin\.com)([a-z0-9\-]+(?:\.[a-z0-9\-]+)+)(?:/[^\s]*)?",
    re.I,
)

BLOCKED_WEBSITE_DOMAINS = {
    "linkedin.com", "facebook.com", "instagram.com", "x.com", "twitter.com",
    "youtube.com", "tiktok.com", "pinterest.com", "wikipedia.org", "amazon.com",
    "amazon.de", "ebay.com", "alibaba.com", "made-in-china.com", "europages.com",
    "kompass.com", "thomasnet.com", "yellowpages.com", "zoominfo.com", "dnb.com",
    "crunchbase.com", "globalsources.com", "bizvibe.com", "wlw.de", "wlw.com",
}

CONTACT_PATHS = [
    "/contact", "/contact-us", "/about", "/about-us", "/company", "/kontakt",
    "/unternehmen", "/contatti", "/chi-siamo", "/nous-contacter", "/empresa",
    "/contacto", "/profile", "/who-we-are",
]

COMPANY_WORDS = [
    "manufacturer", "supplier", "distributor", "ingredients", "raw materials",
    "specialty chemicals", "chemical distribution", "personal care", "cosmetic ingredients",
    "leather chemicals", "shoe care", "leather care", "oem", "private label", "oleochemical",
]

LEGAL_SUFFIXES = (
    "gmbh", "ag", "kg", "gbr", "ug", "bv", "nv", "llc", "inc", "corp",
    "corporation", "limited", "ltd", "plc", "sa", "sas", "sarl", "spa",
    "srl", "sro", "oy", "ab", "aps", "group", "holding", "holdings"
)

DEFAULT_CONFIG = {
    "queries": [],
    "max_results": 50,
    "sleep_min": 0.25,
    "sleep_max": 0.80,
    "ddgs_backend": "auto",
    "ddgs_region": "wt-wt",
    "fetch_timeout_connect": 5,
    "fetch_timeout_read": 8,
    "max_contact_pages": 4,
    "prefer_domain_email": True,
    "region_name": "",
    "country_hint": "",
    "language_hint": "",
    "blocked_domains": [],
    "min_score_keep": 8,
    "append_to_master": False,
    "master_csv": "master_companies.csv",
    "master_jsonl": "master_companies.jsonl",
    "skip_seen_linkedin": True,
    "seen_linkedin_file": "seen_linkedin_companies.txt",
    "skip_seen_domains": True,
    "seen_domains_file": "seen_domains.txt",
    "enrich_websites": True,
    "search_company_website": True,
    "search_contact_email": True,
}


@dataclass
class LinkedInLeadRow:
    company: str
    linkedin_url: str
    linkedin_slug: str
    website: str
    contact_url: str
    email: str
    phone: str
    country: str
    city_or_region: str
    employees_hint: str
    industry_hint: str
    score: int
    query: str
    source: str
    reason: str
    manual_priority: str


# ---------------------- small utils ----------------------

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
    parts = [p for p in dom.split(".") if p]
    if len(parts) >= 2:
        return parts[-2]
    return dom


def ensure_http(url: str) -> str:
    if not url:
        return ""
    if url.startswith("http://") or url.startswith("https://"):
        return url
    return "https://" + url.lstrip("/")


def normalize_company_name(name: str) -> str:
    name = normalize_text(name)
    name = re.sub(r"\s*[|\-–—]\s*(linkedin|linkedin.*|.*employees.*|.*followers.*)$", "", name, flags=re.I).strip()
    name = re.sub(r"\b(linkedin|official site|official website|home|homepage)\b", "", name, flags=re.I).strip()
    name = re.sub(r"\s+", " ", name).strip(" ,.-")
    return name


def company_name_looks_ok(name: str) -> bool:
    low = normalize_company_name(name).lower()
    if not low or len(low) < 2:
        return False
    if low in {"linkedin", "home", "homepage", "company", "contact", "products"}:
        return False
    if re.search(r"\b(top \d+|list of|directory|market report|jobs|career|blog|news)\b", low):
        return False
    return True


def slug_from_linkedin_url(url: str) -> str:
    m = re.search(r"linkedin\.com/company/([^/?#]+)", url, re.I)
    return m.group(1).strip().lower() if m else ""


def infer_company_from_linkedin_result(title: str, snippet: str, url: str) -> str:
    title = normalize_company_name(title)
    if company_name_looks_ok(title):
        return title

    slug = slug_from_linkedin_url(url)
    if slug:
        return " ".join(part.capitalize() for part in re.split(r"[-_]+", slug) if part)

    first = normalize_text(snippet).split("·")[0].split("-")[0].strip()
    if company_name_looks_ok(first):
        return first
    return ""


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


def load_config(path: str) -> dict:
    if yaml is None:
        raise RuntimeError("Install pyyaml first: pip install pyyaml")
    cfg = dict(DEFAULT_CONFIG)
    user_cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    cfg.update(user_cfg)
    return cfg


def ensure_csv(path: str, header: list[str]):
    p = Path(path)
    if not p.exists():
        with p.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(header)


def append_csv(path: str, header: list[str], row: list[str | int]):
    ensure_csv(path, header)
    with open(path, "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow(row)


def append_jsonl(path: str, payload: dict):
    Path(path).touch(exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(payload, ensure_ascii=False) + "\n")


def load_seen_values(path: str) -> set[str]:
    p = Path(path)
    if not p.exists():
        return set()
    return {line.strip().lower() for line in p.read_text(encoding="utf-8").splitlines() if line.strip()}


def append_seen_value(path: str, value: str):
    value = (value or "").strip().lower()
    if not value:
        return
    with open(path, "a", encoding="utf-8") as f:
        f.write(value + "\n")


def session() -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "User-Agent": USER_AGENT,
        "Accept-Language": "en-US,en;q=0.9",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    })
    return s


# ---------------------- search ----------------------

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
        timeout=(5, 20),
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
    if provider == "ddgs":
        return search_ddgs(query, max_results, cfg.get("ddgs_backend", "auto"), cfg.get("ddgs_region", "wt-wt"))
    if provider == "serper":
        return search_serper(query, max_results)
    raise RuntimeError(f"Unknown provider: {provider}")


def linkedin_queries_from_seed(seed: str, cfg: dict) -> list[str]:
    region = cfg.get("region_name", "").strip()
    country_hint = cfg.get("country_hint", "").strip()
    suffix = " ".join(x for x in [region, country_hint] if x).strip()
    q1 = f'site:linkedin.com/company "{seed}"'
    q2 = f'site:linkedin.com/company "{seed}" {suffix}'.strip()
    return [q1, q2] if suffix else [q1]


# ---------------------- enrichment ----------------------

def fetch(sess: requests.Session, url: str, cfg: dict) -> tuple[str, int]:
    tries = [url]
    if url.startswith("https://"):
        tries.append("http://" + url[len("https://"):])
    for try_url in tries:
        try:
            r = sess.get(
                try_url,
                timeout=(cfg.get("fetch_timeout_connect", 5), cfg.get("fetch_timeout_read", 8)),
                allow_redirects=True,
            )
            if r.status_code >= 400:
                continue
            ctype = r.headers.get("Content-Type", "").lower()
            if "html" not in ctype:
                continue
            return r.text, r.status_code
        except Exception:
            continue
    return "", 0


def text_from_html(html: str, max_len: int = 16000) -> str:
    return re.sub(r"\s+", " ", BeautifulSoup(html, "html.parser").get_text(" ", strip=True))[:max_len]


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


def choose_best_email(emails: list[str], dom: str, prefer_domain_email: bool) -> str:
    if not emails:
        return ""

    def rank(email: str):
        email_l = email.lower()
        email_dom = email_l.split("@")[-1] if "@" in email_l else ""
        same_dom = int(email_dom == dom.lower())
        generic_prefix = int(email_l.startswith(("sales@", "info@", "contact@", "office@", "export@", "business@")))
        return (-same_dom, -generic_prefix, len(email_l))

    return sorted(emails, key=rank)[0] if prefer_domain_email else emails[0]


def extract_contacts(html: str, dom: str, prefer_domain_email: bool) -> tuple[str, str]:
    emails = unique_clean(EMAIL_RE.findall(html) + extract_mailto_emails(html))
    phones = unique_clean(PHONE_RE.findall(html))
    return choose_best_email(emails, dom, prefer_domain_email), (phones[0] if phones else "")


def collect_candidate_contact_urls(base_url: str, html: str, limit: int) -> list[str]:
    urls, seen = [], set()
    soup = BeautifulSoup(html, "html.parser")
    for a in soup.find_all("a", href=True):
        href = (a.get("href") or "").strip()
        text = a.get_text(" ", strip=True).lower()
        href_l = href.lower()
        if any(x.strip("/") in href_l for x in CONTACT_PATHS) or any(x.strip("/") in text for x in CONTACT_PATHS):
            full = requests.compat.urljoin(base_url, href)
            if full not in seen:
                seen.add(full)
                urls.append(full)
    for path in CONTACT_PATHS:
        full = requests.compat.urljoin(base_url, path)
        if full not in seen:
            seen.add(full)
            urls.append(full)
    return urls[:limit]


def detect_website_from_text(snippet: str, title: str) -> str:
    text = f"{title} {snippet}"
    matches = WEBSITE_IN_TEXT_RE.findall(text)
    for m in matches:
        dom = m.lower().replace("www.", "")
        if any(dom == bad or dom.endswith("." + bad) for bad in BLOCKED_WEBSITE_DOMAINS):
            continue
        return ensure_http(dom)
    return ""


def search_company_website(sess: requests.Session, company: str, provider: str, cfg: dict) -> str:
    search_qs = [
        f'"{company}" official website',
        f'"{company}" contact',
        f'"{company}" company',
    ]
    for q in search_qs:
        try:
            results = search_results(provider, cfg, q, 8)
        except Exception:
            return ""
        for r in results:
            url = r.get("url", "")
            dom = root_domain(url)
            if not dom:
                continue
            if "linkedin.com" in dom:
                continue
            if any(dom == bad or dom.endswith("." + bad) for bad in BLOCKED_WEBSITE_DOMAINS | set(cfg.get("blocked_domains", []) or [])):
                continue
            title = (r.get("title") or "").lower()
            snippet = (r.get("snippet") or "").lower()
            text = f"{title} {snippet}"
            comp_low = company.lower()
            if comp_low.split()[0] in text or comp_low in text:
                return ensure_http(dom)
    return ""


def industry_type_from_text(text: str) -> str:
    low = text.lower()
    rules = [
        ("Leather chemical supplier", ["leather chemicals", "tannery chemicals", "fatliquor", "leather finishing"]),
        ("Shoe/leather care manufacturer", ["shoe care", "shoe polish", "leather conditioner", "mink oil", "dubbin", "leather care"]),
        ("Cosmetic ingredient supplier", ["cosmetic ingredients", "personal care ingredients", "cosmetic raw materials", "emollients"]),
        ("Oleochemical manufacturer", ["oleochemical", "fatty acid", "glycerin", "glycerine", "specialty lipids", "industrial oils"]),
        ("Chemical distributor", ["chemical distributor", "chemical distribution", "specialty chemicals", "raw materials distributor"]),
        ("OEM / private label", ["private label", "white label", "oem", "contract manufacturer"]),
    ]
    best, best_score = "Needs review", 0
    for label, keywords in rules:
        score = sum(1 for kw in keywords if kw in low)
        if score > best_score:
            best, best_score = label, score
    return best


def score_company(company: str, title: str, snippet: str, website: str, email: str, industry: str) -> tuple[int, str]:
    score = 0
    reasons = []
    text = f"{title} {snippet}".lower()

    if company_name_looks_ok(company):
        score += 6
        reasons.append("company_ok")
    if any(sfx in company.lower() for sfx in LEGAL_SUFFIXES):
        score += 3
        reasons.append("legal_suffix")
    role_hits = sum(1 for w in COMPANY_WORDS if w in text)
    if role_hits:
        score += min(8, role_hits * 2)
        reasons.append(f"role_hits={role_hits}")
    if website:
        score += 7
        reasons.append("website")
    if email:
        score += 8
        reasons.append("email")
    if industry != "Needs review":
        score += 5
        reasons.append("industry_typed")
    if re.search(r"\b(employees|followers|staffing|headquarters|industry)\b", text):
        score += 2
        reasons.append("linkedin_company_metadata")
    return score, ",".join(reasons)


def manual_priority(score: int, email: str, website: str, industry: str) -> str:
    if score >= 20 and (email or website) and industry != "Needs review":
        return "A"
    if score >= 12:
        return "B"
    return "C"


def infer_country_and_location(text: str, cfg: dict) -> tuple[str, str]:
    low = text.lower()
    country = cfg.get("country_hint", "") or cfg.get("region_name", "")
    location = ""

    patterns = [
        ("germany", "Germany"), ("deutschland", "Germany"), ("italy", "Italy"),
        ("poland", "Poland"), ("france", "France"), ("netherlands", "Netherlands"),
        ("belgium", "Belgium"), ("spain", "Spain"), ("usa", "USA"),
        ("united states", "USA"), ("japan", "Japan"), ("china", "China"),
    ]
    for needle, normalized in patterns:
        if needle in low:
            country = normalized
            break

    m = re.search(r"\b(?:headquarters|based in|located in|location)[:\s]+([A-Z][A-Za-zÀ-ÿ\- ]{2,40})", text)
    if m:
        location = normalize_text(m.group(1))

    return country, location


def extract_employees_hint(snippet: str) -> str:
    m = re.search(r"\b(\d+[\d,\.]*\s*(?:-\s*\d+[\d,\.]*)?\s*employees?)\b", snippet, re.I)
    return normalize_text(m.group(1)) if m else ""


def website_header() -> list[str]:
    return [
        "company", "linkedin_url", "linkedin_slug", "website", "contact_url", "email", "phone",
        "country", "city_or_region", "employees_hint", "industry_hint", "score", "query",
        "source", "reason", "manual_priority"
    ]


def raw_log_header() -> list[str]:
    return ["query", "title", "url", "decision", "score", "reason", "source"]


# ---------------------- main run ----------------------

def run(cfg: dict, provider: str, output_prefix: str, fresh_run: bool = False):
    sess = session()
    max_results = int(cfg.get("max_results", 50))
    sleep_min = float(cfg.get("sleep_min", 0.25))
    sleep_max = float(cfg.get("sleep_max", 0.80))

    raw_csv = f"{output_prefix}_raw_kept.csv"
    clean_csv = f"{output_prefix}_clean.csv"
    raw_log_csv = f"{output_prefix}_raw_log.csv"
    jsonl_path = f"{output_prefix}.jsonl"

    ensure_csv(raw_csv, website_header())
    ensure_csv(raw_log_csv, raw_log_header())
    Path(jsonl_path).touch(exist_ok=True)

    seen_linkedin = set() if fresh_run else load_seen_values(cfg.get("seen_linkedin_file", "seen_linkedin_companies.txt"))
    seen_domains = set() if fresh_run else load_seen_values(cfg.get("seen_domains_file", "seen_domains.txt"))

    kept_rows: list[LinkedInLeadRow] = []

    seed_queries = cfg.get("queries", []) or []
    expanded_queries: list[str] = []
    for seed in seed_queries:
        expanded_queries.extend(linkedin_queries_from_seed(seed, cfg))

    print(f"[INFO] Provider: {provider}", flush=True)
    print(f"[INFO] Seed queries: {len(seed_queries)}", flush=True)
    print(f"[INFO] Expanded LinkedIn queries: {len(expanded_queries)}", flush=True)

    for query in expanded_queries:
        print(f"[INFO] Query: {query}", flush=True)
        try:
            results = search_results(provider, cfg, query, max_results)
        except Exception as exc:
            print(f"[WARN] Search failed: {exc}", flush=True)
            continue

        for idx, result in enumerate(results, start=1):
            title = result.get("title", "")
            url = result.get("url", "")
            snippet = result.get("snippet", "")
            source = result.get("source", provider)

            append_csv(raw_log_csv, raw_log_header(), [query, title, url, "seen", 0, "processing", source])

            linkedin_urls = LINKEDIN_COMPANY_RE.findall(url) or LINKEDIN_COMPANY_RE.findall(f"{title} {snippet} {url}")
            linkedin_url = linkedin_urls[0] if linkedin_urls else ""
            if not linkedin_url:
                append_csv(raw_log_csv, raw_log_header(), [query, title, url, "drop", -20, "not_linkedin_company_url", source])
                continue

            linkedin_url = linkedin_url.split("?", 1)[0].rstrip("/")
            linkedin_slug = slug_from_linkedin_url(linkedin_url)
            if not linkedin_slug:
                append_csv(raw_log_csv, raw_log_header(), [query, title, url, "drop", -20, "bad_linkedin_slug", source])
                continue
            if cfg.get("skip_seen_linkedin", True) and linkedin_slug in seen_linkedin:
                append_csv(raw_log_csv, raw_log_header(), [query, title, url, "drop", -50, "already_seen_linkedin", source])
                continue

            company = infer_company_from_linkedin_result(title, snippet, linkedin_url)
            if not company_name_looks_ok(company):
                append_csv(raw_log_csv, raw_log_header(), [query, title, url, "drop", -30, f"bad_company_name:{company}", source])
                continue

            website = detect_website_from_text(snippet, title)
            email = ""
            phone = ""
            contact_url = ""

            if not website and cfg.get("search_company_website", True):
                website = search_company_website(sess, company, provider, cfg)

            industry_hint = industry_type_from_text(f"{title} {snippet}")
            country, city_or_region = infer_country_and_location(f"{title} {snippet}", cfg)
            employees_hint = extract_employees_hint(snippet)

            if website and cfg.get("enrich_websites", True):
                dom = root_domain(website)
                if dom and not (cfg.get("skip_seen_domains", True) and dom in seen_domains):
                    html, _ = fetch(sess, website, cfg)
                    if html:
                        email, phone = extract_contacts(html, dom, bool(cfg.get("prefer_domain_email", True)))
                        best_contact_html = html
                        best_contact_url = website
                        best_score = 1 if email or phone else 0
                        for candidate_url in collect_candidate_contact_urls(website, html, int(cfg.get("max_contact_pages", 4))):
                            body, _ = fetch(sess, candidate_url, cfg)
                            if not body:
                                continue
                            c_email, c_phone = extract_contacts(body, dom, bool(cfg.get("prefer_domain_email", True)))
                            local_score = (2 if c_email else 0) + (1 if c_phone else 0)
                            if local_score > best_score:
                                best_score = local_score
                                best_contact_html = body
                                best_contact_url = candidate_url
                                email, phone = c_email, c_phone
                        contact_url = best_contact_url
                        # refine industry from site text if homepage gave something better
                        full_text = text_from_html(best_contact_html, 12000)
                        refined = industry_type_from_text(full_text)
                        if refined != "Needs review":
                            industry_hint = refined
                        if not country:
                            country, city_or_region = infer_country_and_location(full_text, cfg)

            score, reason = score_company(company, title, snippet, website, email, industry_hint)
            if score < int(cfg.get("min_score_keep", 8)):
                append_csv(raw_log_csv, raw_log_header(), [query, title, linkedin_url, "drop", score, reason, source])
                continue

            row = LinkedInLeadRow(
                company=company,
                linkedin_url=linkedin_url,
                linkedin_slug=linkedin_slug,
                website=website,
                contact_url=contact_url,
                email=email,
                phone=phone,
                country=country,
                city_or_region=city_or_region,
                employees_hint=employees_hint,
                industry_hint=industry_hint,
                score=score,
                query=query,
                source=source,
                reason=reason,
                manual_priority=manual_priority(score, email, website, industry_hint),
            )

            kept_rows.append(row)
            append_csv(raw_csv, website_header(), [
                row.company, row.linkedin_url, row.linkedin_slug, row.website, row.contact_url, row.email, row.phone,
                row.country, row.city_or_region, row.employees_hint, row.industry_hint, row.score, row.query,
                row.source, row.reason, row.manual_priority
            ])
            append_jsonl(jsonl_path, asdict(row))
            append_csv(raw_log_csv, raw_log_header(), [query, title, linkedin_url, "keep", score, reason, source])

            seen_linkedin.add(linkedin_slug)
            append_seen_value(cfg.get("seen_linkedin_file", "seen_linkedin_companies.txt"), linkedin_slug)
            dom = root_domain(website)
            if dom:
                seen_domains.add(dom)
                append_seen_value(cfg.get("seen_domains_file", "seen_domains.txt"), dom)

            print(f"[KEEP] {row.company} | {row.industry_hint} | {row.website or '-'} | {row.email or '-'}", flush=True)
            time.sleep(random.uniform(sleep_min, sleep_max))

    # dedupe
    best_by_key: dict[str, LinkedInLeadRow] = {}
    for row in kept_rows:
        key = row.linkedin_slug or row.company.lower()
        prev = best_by_key.get(key)
        if prev is None or row.score > prev.score or (row.email and not prev.email):
            best_by_key[key] = row

    final_rows = sorted(
        best_by_key.values(),
        key=lambda r: ({"A": 0, "B": 1, "C": 2}.get(r.manual_priority, 2), -r.score, r.company.lower())
    )

    with open(clean_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(website_header())
        for r in final_rows:
            w.writerow([
                r.company, r.linkedin_url, r.linkedin_slug, r.website, r.contact_url, r.email, r.phone,
                r.country, r.city_or_region, r.employees_hint, r.industry_hint, r.score, r.query,
                r.source, r.reason, r.manual_priority
            ])

    print(f"[DONE] RAW kept CSV: {raw_csv}", flush=True)
    print(f"[DONE] CLEAN CSV: {clean_csv}", flush=True)
    print(f"[DONE] JSONL: {jsonl_path}", flush=True)
    print(f"[DONE] RAW LOG: {raw_log_csv}", flush=True)
    print(f"[DONE] Final rows after dedupe: {len(final_rows)}", flush=True)


def main():
    p = argparse.ArgumentParser(description="v12 LinkedIn company discovery scraper for B2B lead generation")
    p.add_argument("--config", required=True)
    p.add_argument("--provider", choices=["ddgs", "serper"], default="ddgs")
    p.add_argument("--output-prefix", required=True)
    p.add_argument("--fresh-run", action="store_true")
    args = p.parse_args()

    cfg = load_config(args.config)
    run(cfg, args.provider, args.output_prefix, fresh_run=args.fresh_run)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[STOP] Interrupted by user", file=sys.stderr)
        raise SystemExit(130)
