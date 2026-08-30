#!/usr/bin/env python3
"""Accounting-firm prospect screener.

Pipeline: pull Google Maps rows (Outscraper) -> grade each firm's website ->
keep established firms with a bad or missing site -> score and rank.

  ./screen_firms.py pull   --api-key KEY --target-rows 4500
  ./screen_firms.py screen --in raw_firms.jsonl
  ./screen_firms.py report --in graded_firms.jsonl
  ./screen_firms.py all    --api-key KEY
  ./screen_firms.py verify --top 20        # spot-check sheet for the top N

The pull step costs money. It refuses to start if the projected spend exceeds
--max-spend, and every batch is checkpointed to JSONL as it arrives.
"""

import argparse
import asyncio
import json
import os
import sys

from prospecting import cities, outscraper_client, scoring, website_grader

RAW_PATH = "raw_firms.jsonl"
GRADED_PATH = "graded_firms.jsonl"
CSV_PATH = "scored_firms.csv"
SUMMARY_PATH = "summary.txt"


def _write_jsonl(rows, path):
    with open(path, "w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")
    return path


def _read_jsonl(path):
    return outscraper_client.load_checkpoint_rows(path)


def cmd_pull(args):
    api_key = args.api_key or os.environ.get("OUTSCRAPER_API_KEY")
    if not api_key:
        sys.exit("No API key. Pass --api-key or set OUTSCRAPER_API_KEY.")

    plan = cities.build_query_plan(states=args.states)
    per_query = args.per_query_limit
    # Trim the plan to what the row target actually needs (city-major order
    # means a trimmed plan stays geographically balanced).
    needed = max(1, -(-args.target_rows // per_query))
    plan = plan[:min(len(plan), needed)]

    projected = outscraper_client.estimate_cost(len(plan) * per_query)
    print("Plan: %d queries x %d rows = up to %d rows, ~$%.2f (cap $%.2f)"
          % (len(plan), per_query, len(plan) * per_query, projected,
             args.max_spend))
    if projected > args.max_spend:
        sys.exit("Refusing to start: projected spend exceeds the cap.")
    if not args.yes:
        if input("Proceed? [y/N] ").strip().lower() != "y":
            sys.exit("Aborted.")

    client = outscraper_client.OutscraperClient(
        api_key, max_spend=args.max_spend, checkpoint=args.out)

    def progress(i, total, unique, spent):
        print("  [%d/%d] unique=%d spend=~$%.2f" % (i, total, unique, spent))

    client.pull(plan, per_query_limit=per_query,
                target_rows=args.target_rows, progress=progress)
    rows = _read_jsonl(args.out)
    rows = [r for r in rows if not cities.is_excluded_city(r.get("city"))]
    _write_jsonl(rows, args.out)
    print("\nPulled %d unique firms -> %s (actual spend ~$%.2f)"
          % (len(rows), args.out, client.spent))


def cmd_screen(args):
    rows = _read_jsonl(args.infile)
    if not rows:
        sys.exit("No rows in %s -- run `pull` first." % args.infile)

    # Grading is the slow part, so drop rows that can never qualify first.
    before = len(rows)
    rows = [r for r in rows if scoring.passes_quality(r)]
    print("Quality filter (rating>=%.1f, reviews>=%d): %d -> %d rows"
          % (scoring.MIN_RATING, scoring.MIN_REVIEWS, before, len(rows)))

    def progress(done, total):
        print("  graded %d/%d" % (done, total))

    asyncio.run(website_grader.grade_many(
        rows, concurrency=args.concurrency, timeout=args.timeout,
        progress=progress))
    _write_jsonl(rows, args.out)
    print("Graded %d firms -> %s" % (len(rows), args.out))


def cmd_report(args):
    rows = _read_jsonl(args.infile)
    qualified = scoring.qualify(rows)
    scoring.write_csv(qualified, args.csv)
    summary = scoring.summarize(qualified)
    with open(args.summary, "w", encoding="utf-8") as fh:
        fh.write(summary + "\n")
    print(summary)
    print("\nWrote %d rows -> %s" % (len(qualified), args.csv))
    if len(qualified) < args.goal:
        print("\n!! Only %d qualified, goal is %d. Widen the pull: more cities "
              "per state, a higher --per-query-limit, or more states."
              % (len(qualified), args.goal))


def cmd_verify(args):
    """Emit a spot-check worksheet for the top N so grades get eyeballed."""
    import csv as _csv
    with open(args.csv, encoding="utf-8") as fh:
        rows = list(_csv.DictReader(fh))[:args.top]
    print("Spot-check the top %d. Confirm each grade, then delete false "
          "positives from %s.\n" % (len(rows), args.csv))
    for i, row in enumerate(rows, 1):
        print("%2d. %s (%s, %s)" % (i, row["name"], row["city"], row["state"]))
        print("    score=%s rating=%s reviews=%s grade=%s"
              % (row["score"], row["rating"], row["reviews"], row["grade"]))
        print("    site: %s" % (row["website"] or "-- none listed --"))
        print("    flags: %s" % (row["problems"] or "-"))
        print("    verdict: [ ] fair   [ ] false positive -> remove\n")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    pull = sub.add_parser("pull", help="pull raw rows from Outscraper")
    pull.add_argument("--api-key")
    pull.add_argument("--out", default=RAW_PATH)
    pull.add_argument("--target-rows", type=int, default=4500)
    pull.add_argument("--per-query-limit", type=int, default=10)
    pull.add_argument("--max-spend", type=float, default=50.0)
    pull.add_argument("--states", nargs="*", default=None)
    pull.add_argument("--yes", action="store_true", help="skip confirmation")
    pull.set_defaults(func=cmd_pull)

    screen = sub.add_parser("screen", help="grade websites")
    screen.add_argument("--in", dest="infile", default=RAW_PATH)
    screen.add_argument("--out", default=GRADED_PATH)
    screen.add_argument("--concurrency", type=int, default=4)
    screen.add_argument("--timeout", type=float, default=10.0)
    screen.set_defaults(func=cmd_screen)

    report = sub.add_parser("report", help="score, rank and write CSV")
    report.add_argument("--in", dest="infile", default=GRADED_PATH)
    report.add_argument("--csv", default=CSV_PATH)
    report.add_argument("--summary", default=SUMMARY_PATH)
    report.add_argument("--goal", type=int, default=300)
    report.set_defaults(func=cmd_report)

    verify = sub.add_parser("verify", help="spot-check worksheet for top N")
    verify.add_argument("--csv", default=CSV_PATH)
    verify.add_argument("--top", type=int, default=20)
    verify.set_defaults(func=cmd_verify)

    allc = sub.add_parser("all", help="pull + screen + report")
    allc.add_argument("--api-key")
    allc.add_argument("--target-rows", type=int, default=4500)
    allc.add_argument("--per-query-limit", type=int, default=10)
    allc.add_argument("--max-spend", type=float, default=50.0)
    allc.add_argument("--states", nargs="*", default=None)
    allc.add_argument("--concurrency", type=int, default=4)
    allc.add_argument("--timeout", type=float, default=10.0)
    allc.add_argument("--goal", type=int, default=300)
    allc.add_argument("--yes", action="store_true")
    allc.set_defaults(func=cmd_all)

    args = p.parse_args(argv)
    return args.func(args)


def cmd_all(args):
    args.out = RAW_PATH
    cmd_pull(args)
    args.infile, args.out = RAW_PATH, GRADED_PATH
    cmd_screen(args)
    args.infile, args.csv, args.summary = GRADED_PATH, CSV_PATH, SUMMARY_PATH
    cmd_report(args)


if __name__ == "__main__":
    main()
