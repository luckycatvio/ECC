"""Grade a firm's website as NONE / DYING / OK.

The network layer is deliberately thin. All judgement lives in `grade_html`,
which is pure -- it takes an already-fetched response and returns flags. That
keeps the interesting logic unit-testable without touching the internet.
"""

import asyncio
import re

BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

GRADE_NONE = "NONE"
GRADE_DYING = "DYING"
GRADE_OK = "OK"

# Copyright years at or below this count as stale.
STALE_COPYRIGHT_MAX_YEAR = 2023

# Site-builder fingerprints. Matched against response body + headers.
BUILDER_SIGNATURES = {
    "wix": ("wix.com", "wixstatic.com", "wixsite.com", "_wixcidx", "x-wix-"),
    "godaddy": ("godaddysites.com", "img1.wsimg.com", "godaddy website builder"),
    "weebly": ("weebly.com", "weeblysite.com", "editmysite.com"),
    "squarespace": ("squarespace.com", "static1.squarespace.com", "squarespace-cdn.com"),
}

BOOKING_SIGNALS = (
    "calendly", "acuityscheduling", "acuity scheduling", "setmore", "appointlet",
    "tidycal", "meetings.hubspot", "squareup.com/appointments", "book now",
    "book an appointment", "book appointment", "schedule a consultation",
    "schedule an appointment", "schedule now", "request an appointment",
    "make an appointment", "schedule a call",
)

# A "weak" flag is real but common among perfectly healthy small firms, so it
# can never on its own tip a site into DYING. Everything else is strong.
WEAK_FLAGS = {"no_booking"}

_COPYRIGHT_RE = re.compile(
    r"(?:©|&copy;|&#169;|copyright)\s*(?:\(c\)\s*)?"
    r"((?:19|20)\d{2})(?:\s*[-–—]\s*((?:19|20)\d{2}))?",
    re.IGNORECASE,
)
_VIEWPORT_RE = re.compile(
    r"<meta[^>]+name\s*=\s*['\"]?viewport['\"]?", re.IGNORECASE
)


def _copyright_years(html):
    years = []
    for match in _COPYRIGHT_RE.finditer(html):
        for group in match.groups():
            if group:
                years.append(int(group))
    return years


def grade_html(url, status, headers, html, error=None, final_url=None,
               https_ok=None):
    """Return (grade, flags) for one already-fetched site.

    `https_ok` is whether the host answered over TLS; None means untested.
    """
    flags = []

    if error is not None or status is None:
        return GRADE_DYING, ["unreachable:%s" % (error or "no_response")]
    if status >= 400:
        return GRADE_DYING, ["http_error_%d" % status]

    html_l = (html or "").lower()
    header_blob = " ".join(
        "%s:%s" % (k.lower(), v.lower()) for k, v in (headers or {}).items()
    )
    haystack = html_l + " " + header_blob

    effective = (final_url or url or "").lower()
    if https_ok is False or effective.startswith("http://"):
        flags.append("no_ssl")

    if not _VIEWPORT_RE.search(html or ""):
        flags.append("not_mobile")

    years = _copyright_years(html or "")
    if years and max(years) <= STALE_COPYRIGHT_MAX_YEAR:
        flags.append("stale_copyright_%d" % max(years))

    for builder, needles in BUILDER_SIGNATURES.items():
        if any(n in haystack for n in needles):
            flags.append("builder_%s" % builder)
            break

    if not any(sig in html_l for sig in BOOKING_SIGNALS):
        flags.append("no_booking")

    strong = [f for f in flags if f.split(":")[0] not in WEAK_FLAGS]
    if len(flags) >= 2 and strong:
        return GRADE_DYING, flags
    return GRADE_OK, flags


def grade_missing_website():
    return GRADE_NONE, ["no_website"]


async def _fetch_one(client, url, timeout):
    """Try HTTPS first so we can tell 'http-only' from 'https available'."""
    import httpx

    candidates = []
    if url.startswith("http://"):
        candidates.append(("https://" + url[len("http://"):], True))
        candidates.append((url, False))
    elif url.startswith("https://"):
        candidates.append((url, True))
    else:
        candidates.append(("https://" + url, True))
        candidates.append(("http://" + url, False))

    last_error = None
    for candidate, is_https in candidates:
        try:
            resp = await client.get(
                candidate,
                timeout=timeout,
                follow_redirects=True,
                headers={"User-Agent": BROWSER_UA},
            )
            return {
                "status": resp.status_code,
                "headers": dict(resp.headers),
                "html": resp.text[:400_000],
                "final_url": str(resp.url),
                "https_ok": is_https and str(resp.url).startswith("https://"),
                "error": None,
            }
        except Exception as exc:  # noqa: BLE001 - any failure means "can't reach"
            last_error = type(exc).__name__
    return {
        "status": None, "headers": {}, "html": "", "final_url": None,
        "https_ok": False, "error": last_error or "unknown",
    }


async def grade_many(rows, concurrency=4, timeout=10.0, progress=None):
    """Grade an iterable of rows in place. Each row needs a 'website' key."""
    import httpx

    sem = asyncio.Semaphore(concurrency)
    done = 0
    total = len(rows)

    limits = httpx.Limits(max_connections=concurrency,
                          max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(limits=limits, verify=False) as client:
        async def work(row):
            nonlocal done
            site = (row.get("website") or "").strip()
            if not site:
                row["grade"], flags = grade_missing_website()
            else:
                async with sem:
                    # Politeness delay so we never hammer one host.
                    await asyncio.sleep(0.15)
                    fetched = await _fetch_one(client, site, timeout)
                row["grade"], flags = grade_html(
                    site, fetched["status"], fetched["headers"], fetched["html"],
                    error=fetched["error"], final_url=fetched["final_url"],
                    https_ok=fetched["https_ok"],
                )
            row["problems"] = ";".join(flags)
            done += 1
            if progress and done % 25 == 0:
                progress(done, total)
            return row

        await asyncio.gather(*(work(r) for r in rows))
    return rows
