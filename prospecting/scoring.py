"""Quality filter, scoring and CSV/summary output."""

import csv
from collections import Counter

MIN_RATING = 4.3
MIN_REVIEWS = 15
REVIEW_CAP = 100

GRADE_WEIGHTS = {"NONE": 1.0, "DYING": 0.8}  # OK is discarded entirely

CSV_COLUMNS = ["score", "name", "city", "state", "phone", "email",
               "rating", "reviews", "website", "grade", "problems"]


def passes_quality(row, min_rating=MIN_RATING, min_reviews=MIN_REVIEWS):
    """Established firm with a real client book?"""
    try:
        rating = float(row.get("rating") or 0)
        reviews = int(float(row.get("reviews") or 0))
    except (TypeError, ValueError):
        return False
    return rating >= min_rating and reviews >= min_reviews


def score_row(row):
    rating = float(row.get("rating") or 0)
    reviews = int(float(row.get("reviews") or 0))
    weight = GRADE_WEIGHTS.get(row.get("grade"), 0.0)
    return round(min(reviews, REVIEW_CAP) * (rating / 5.0) * weight, 2)


def qualify(rows, min_rating=MIN_RATING, min_reviews=MIN_REVIEWS):
    """Filter to scoreable prospects and sort by score descending."""
    out = []
    for row in rows:
        if row.get("grade") not in GRADE_WEIGHTS:
            continue
        if not passes_quality(row, min_rating, min_reviews):
            continue
        row = dict(row)
        row["score"] = score_row(row)
        out.append(row)
    out.sort(key=lambda r: r["score"], reverse=True)
    return out


def write_csv(rows, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_COLUMNS,
                                extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({c: row.get(c, "") for c in CSV_COLUMNS})
    return path


def summarize(rows):
    """Counts by state and by grade, plus the headline total."""
    by_state = Counter(r.get("state") or "?" for r in rows)
    by_grade = Counter(r.get("grade") or "?" for r in rows)
    lines = ["Qualified firms: %d" % len(rows), "", "By grade:"]
    for grade, count in by_grade.most_common():
        lines.append("  %-6s %4d" % (grade, count))
    lines.append("")
    lines.append("By state:")
    for state, count in sorted(by_state.items(), key=lambda kv: -kv[1]):
        lines.append("  %-4s %4d" % (state, count))
    return "\n".join(lines)
