"""Grading logic tests -- all offline, no network."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))

from prospecting.website_grader import (  # noqa: E402
    GRADE_DYING, GRADE_NONE, GRADE_OK, grade_html, grade_missing_website,
)

MODERN = """<!doctype html><html><head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Smith &amp; Co CPA</title></head><body>
<a href="https://calendly.com/smithcpa">Book an appointment</a>
<footer>&copy; 2026 Smith &amp; Co CPA</footer></body></html>"""


def test_no_website_is_none():
    grade, flags = grade_missing_website()
    assert grade == GRADE_NONE
    assert flags == ["no_website"]


def test_modern_site_is_ok():
    grade, flags = grade_html("https://x.com", 200, {}, MODERN,
                              final_url="https://x.com", https_ok=True)
    assert grade == GRADE_OK, flags


def test_no_booking_alone_never_condemns():
    """A healthy site without online booking must stay OK."""
    html = MODERN.replace(
        '<a href="https://calendly.com/smithcpa">Book an appointment</a>', "")
    grade, flags = grade_html("https://x.com", 200, {}, html,
                              final_url="https://x.com", https_ok=True)
    assert flags == ["no_booking"]
    assert grade == GRADE_OK


def test_http_only_and_not_mobile_is_dying():
    html = "<html><head><title>Old CPA</title></head><body>Call us</body></html>"
    grade, flags = grade_html("http://old.com", 200, {}, html,
                              final_url="http://old.com", https_ok=False)
    assert grade == GRADE_DYING
    assert "no_ssl" in flags and "not_mobile" in flags


def test_stale_copyright_flagged_with_year():
    html = MODERN.replace("&copy; 2026", "&copy; 2019")
    grade, flags = grade_html("https://x.com", 200, {}, html,
                              final_url="https://x.com", https_ok=True)
    assert "stale_copyright_2019" in flags
    assert grade == GRADE_OK  # single strong flag only -> not yet DYING


def test_copyright_range_uses_latest_year():
    html = MODERN.replace("&copy; 2026", "&copy; 2015-2026")
    _, flags = grade_html("https://x.com", 200, {}, html,
                          final_url="https://x.com", https_ok=True)
    assert not any(f.startswith("stale_copyright") for f in flags)


def test_builder_signatures_detected():
    cases = {
        "wix": '<script src="https://static.wixstatic.com/a.js"></script>',
        "godaddy": '<img src="https://img1.wsimg.com/logo.png">',
        "weebly": '<script src="https://www.weebly.com/x.js"></script>',
        "squarespace": '<link href="https://static1.squarespace.com/a.css">',
    }
    for builder, snippet in cases.items():
        html = MODERN.replace("</body>", snippet + "</body>")
        _, flags = grade_html("https://x.com", 200, {}, html,
                              final_url="https://x.com", https_ok=True)
        assert "builder_%s" % builder in flags, (builder, flags)


def test_builder_plus_stale_is_dying():
    html = MODERN.replace("&copy; 2026", "&copy; 2018").replace(
        "</body>", '<script src="https://static.wixstatic.com/a.js"></script></body>')
    grade, flags = grade_html("https://x.com", 200, {}, html,
                              final_url="https://x.com", https_ok=True)
    assert grade == GRADE_DYING, flags


def test_unreachable_is_dying():
    grade, flags = grade_html("https://dead.com", None, {}, "",
                              error="ConnectTimeout")
    assert grade == GRADE_DYING
    assert flags == ["unreachable:ConnectTimeout"]


def test_http_error_is_dying():
    grade, flags = grade_html("https://x.com", 503, {}, "")
    assert grade == GRADE_DYING
    assert flags == ["http_error_503"]


def test_wix_header_signature():
    _, flags = grade_html("https://x.com", 200, {"X-Wix-Request-Id": "abc"},
                          MODERN, final_url="https://x.com", https_ok=True)
    assert "builder_wix" in flags
