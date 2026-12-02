"""Core checks for UTM-tagged URLs. Standard library only."""
from __future__ import annotations

import difflib
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from urllib.parse import quote, unquote_plus

DEFAULT_REQUIRED = ("utm_source", "utm_medium", "utm_campaign")

KNOWN_UTM = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content", "utm_id",
    "utm_source_platform", "utm_creative_format", "utm_marketing_tactic",
}

# Click IDs that are added automatically by ad platforms and must not be hardcoded.
CLICK_IDS = {"gclid", "gbraid", "wbraid", "dclid", "fbclid", "msclkid", "ttclid", "li_fat_id", "twclid"}

# Mediums recognised by the GA4 default channel group (exact values).
GA4_MEDIUMS = {
    "cpc", "ppc", "cpm", "cpv", "cpa", "cpp", "retargeting", "paid", "email", "e-mail", "e_mail",
    "e mail", "organic", "social", "social-network", "social-media", "sm", "social network",
    "social media", "referral", "app", "link", "affiliate", "display", "banner", "expandable",
    "interstitial", "audio", "sms", "push", "mobile", "notification", "video", "(none)",
}
# GA4 also matches these patterns (paid traffic, push notifications).
_GA4_MEDIUM_RE = re.compile(r"^(.*cp.*|paid.*)$|push$|mobile|notification")

SOURCE_ALIASES = {
    "fb": "facebook", "meta": "facebook", "ig": "instagram", "insta": "instagram",
    "li": "linkedin", "lnkd": "linkedin", "tw": "twitter", "x": "twitter", "yt": "youtube",
    "goog": "google", "gads": "google", "googleads": "google", "adwords": "google",
    "tt": "tiktok", "bing": "microsoft", "msads": "microsoft",
}

_UNSAFE_CHARS = set(' <>"{}|\\^`')
_BAD_PERCENT = re.compile(r"%(?![0-9A-Fa-f]{2})")


@dataclass
class Issue:
    level: str  # "error" or "warning"
    code: str
    message: str


def medium_is_known(medium: str, extra: set[str] | frozenset = frozenset()) -> bool:
    m = medium.strip().lower()
    return m in GA4_MEDIUMS or m in extra or bool(_GA4_MEDIUM_RE.search(m))


def split_url(url: str) -> tuple[str, str, str, bool]:
    """Return (base, query, fragment, fragment_before_query)."""
    hash_pos, q_pos = url.find("#"), url.find("?")
    if hash_pos != -1 and q_pos > hash_pos:
        # e.g. https://site.com/page#section?utm_source=x -- the query ends up in the fragment
        return url[:hash_pos], url[q_pos + 1:], url[hash_pos + 1:q_pos], True
    frag = ""
    if hash_pos != -1:
        url, frag = url[:hash_pos], url[hash_pos + 1:]
    base, _, query = url.partition("?")
    return base, query, frag, False


def parse_query(query: str) -> list[tuple[str, str, str]]:
    """Return (decoded_key, decoded_value, raw_segment) for every non-empty segment."""
    out = []
    for seg in query.split("&"):
        if not seg:
            continue
        k, _, v = seg.partition("=")
        out.append((unquote_plus(k), unquote_plus(v), seg))
    return out


def check_url(url: str, require=DEFAULT_REQUIRED, extra_mediums=frozenset()) -> list[Issue]:
    issues: list[Issue] = []
    err = lambda code, msg: issues.append(Issue("error", code, msg))  # noqa: E731
    warn = lambda code, msg: issues.append(Issue("warning", code, msg))  # noqa: E731

    if not re.match(r"^https?://", url, re.I):
        warn("no-scheme", "URL does not start with http:// or https://")
    bad = sorted(c for c in set(url) & _UNSAFE_CHARS if c != " ")
    if " " in url:
        err("space", "URL contains unencoded spaces")
    if bad:
        err("unencoded", "URL contains unencoded characters: " + " ".join(bad))
    if _BAD_PERCENT.search(url):
        err("bad-percent", "'%' not followed by two hex digits (broken encoding)")

    base, query, _frag, frag_first = split_url(url)
    if frag_first:
        err("fragment-before-query", "'#' appears before '?': everything after '#' is never sent "
            "to the server, so analytics will not see the UTM parameters")

    params = parse_query(query)
    counts = Counter(k.lower() for k, _, _ in params)
    for key, n in counts.items():
        if n > 1:
            err("duplicate", f"parameter '{key}' appears {n} times")

    values: dict[str, str] = {}
    for key, val, _ in params:
        lk = key.lower()
        values.setdefault(lk, val)
        if lk in CLICK_IDS:
            err("click-id", f"'{key}' is hardcoded; click IDs are added automatically per click "
                "and a fixed one corrupts attribution")
        if not lk.startswith("utm_"):
            continue
        if key != lk:
            err("key-case", f"parameter name '{key}' should be lowercase '{lk}'")
        if lk not in KNOWN_UTM:
            guess = difflib.get_close_matches(lk, sorted(KNOWN_UTM), n=1, cutoff=0.75)
            hint = f" (did you mean '{guess[0]}'?)" if guess else ""
            err("unknown-utm", f"unknown UTM parameter '{key}'{hint}")
        if val != val.strip():
            warn("whitespace", f"{lk} value has leading/trailing whitespace: {val!r}")
        if val != val.lower():
            warn("uppercase", f"{lk}={val!r} contains uppercase letters (GA4 is case-sensitive)")

    for req in require:
        if not values.get(req, "").strip():
            err("missing", f"required parameter '{req}' is missing or empty")

    medium = values.get("utm_medium", "").strip()
    if medium and not medium_is_known(medium, extra_mediums):
        warn("medium", f"utm_medium={medium!r} does not match a GA4 default channel group "
             "(traffic will land in 'Unassigned')")
    return issues


def _quote_segment(seg: str) -> str:
    return quote(seg, safe="=&%+/:,;@!$'()*~-._?")


def _typo_fix(key: str, present: set[str]) -> str:
    if key.startswith("utm_") and key not in KNOWN_UTM:
        guess = difflib.get_close_matches(key, sorted(KNOWN_UTM), n=1, cutoff=0.75)
        if guess and guess[0] not in present:
            return guess[0]
    return key


def fix_url(url: str) -> str:
    """Return a cleaned URL: lowercased/trimmed UTM values, lowercase UTM keys, obvious key typos
    corrected, query moved before the fragment, duplicates and hardcoded click IDs removed,
    unsafe characters encoded."""
    base, query, frag, _ = split_url(url.strip())
    params = parse_query(query)
    present = {k.strip().lower() for k, _, _ in params}
    seen: set[str] = set()
    parts = []
    for key, val, seg in params:
        lk = _typo_fix(key.strip().lower(), present)
        if lk in CLICK_IDS or lk in seen:
            continue
        seen.add(lk)
        if lk.startswith("utm_"):
            clean = " ".join(val.split()).lower()
            parts.append(f"{lk}={quote(clean, safe='-._~()')}")
        else:
            parts.append(_quote_segment(seg))
    out = _quote_segment(base.strip())
    if parts:
        out += "?" + "&".join(parts)
    if frag:
        out += "#" + quote(frag, safe="=&%+/:,;@!$'()*~-._?")
    return out


def _norm(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def consistency_report(urls: list[str], keys=("utm_source", "utm_medium", "utm_campaign")) -> dict:
    """Find values of the same parameter written differently across URLs.

    Returns {param: [{"canonical": str, "variants": {raw_value: count}}]}.
    """
    report: dict[str, list[dict]] = {}
    for key in keys:
        groups: dict[str, Counter] = defaultdict(Counter)
        for url in urls:
            _, query, _, _ = split_url(url.strip())
            for k, v, _ in parse_query(query):
                if k.lower() == key and v.strip():
                    n = _norm(v)
                    if key == "utm_source":
                        n = SOURCE_ALIASES.get(n, n)
                    groups[n][v] += 1
        found = [{"canonical": c, "variants": dict(vs)} for c, vs in sorted(groups.items()) if len(vs) > 1]
        if found:
            report[key] = found
    return report


def audit(urls: list[tuple[int, str]], require=DEFAULT_REQUIRED, extra_mediums=frozenset()) -> dict:
    """Audit (line_number, url) pairs. Returns a JSON-serialisable result dict."""
    results = []
    for line, url in urls:
        issues = check_url(url, require, extra_mediums)
        results.append({"line": line, "url": url, "issues": [asdict(i) for i in issues]})
    errors = sum(1 for r in results for i in r["issues"] if i["level"] == "error")
    warnings = sum(1 for r in results for i in r["issues"] if i["level"] == "warning")
    return {
        "summary": {
            "urls": len(results),
            "clean": sum(1 for r in results if not r["issues"]),
            "errors": errors,
            "warnings": warnings,
        },
        "results": results,
        "consistency": consistency_report([u for _, u in urls]),
    }
