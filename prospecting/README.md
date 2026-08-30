# Accounting-firm prospect screener

Finds US accounting/CPA/bookkeeping firms that are **well-established but have
no website or a badly outdated one** — i.e. firms worth pitching a website
build to.

Pipeline: pull Google Maps rows (Outscraper) → grade each firm's website →
keep established firms with a bad or missing site → score and rank.

## Install

```bash
pip install -r prospecting/requirements.txt
```

## Run

```bash
export OUTSCRAPER_API_KEY=...

python screen_firms.py all --target-rows 4500 --max-spend 50
```

Or step by step, which is what we recommend — the pull costs money and the
screen takes a while, so you want them separable:

```bash
python screen_firms.py pull   --target-rows 4500   # -> raw_firms.jsonl  ($)
python screen_firms.py screen --in raw_firms.jsonl # -> graded_firms.jsonl
python screen_firms.py report                      # -> scored_firms.csv + summary.txt
python screen_firms.py verify --top 20             # spot-check worksheet
```

## Cost

Outscraper Google Maps is **$3 per 1,000 rows**, first 500 free.

| Rows pulled | Cost |
|---|---|
| 3,000 | $7.50 |
| 4,500 | $12.00 |
| 6,000 | $16.50 |

`pull` refuses to start if the projected spend exceeds `--max-spend` (default
$50), re-checks the running total between queries, and prints the estimate for
confirmation before spending anything. Every batch is appended to
`raw_firms.jsonl` the moment it lands, so a crash or a cap trip never loses
rows you already paid for — re-running `pull` skips `place_id`s already on
disk.

**Email enrichment is deliberately not enabled.** Outscraper sources emails by
scraping the firm's own website, so it returns nothing for exactly the segment
we care most about (grade `NONE` — no website at all). Google Maps' own email
field is sparse. We take the email when it comes free with the listing and
leave the paid enrichment off; phone is the reliable channel here.

## Geography

150 mid-size cities and suburbs across OH, TX, FL, PA, MI, GA, NC, TN, MO, IN
(~15 per state), in `cities.py`. Top-10 metro downtowns (Dallas, Houston,
Atlanta, Philadelphia, Miami, …) are never queried *and* are filtered out of
results, since Google returns nearby downtown firms for suburb queries.

The query plan is built **city-major**, so truncating it to hit a row target
still leaves a geographically balanced pull rather than four queries deep in
one city.

## Grading

No website listed → **`NONE`** (the best prospects).

Otherwise the site is fetched (HTTPS attempted first, browser User-Agent,
10s timeout, 4 concurrent, small politeness delay) and flagged:

| Flag | Meaning | Strength |
|---|---|---|
| `no_ssl` | http:// only, no working HTTPS | strong |
| `not_mobile` | no `<meta name="viewport">` | strong |
| `stale_copyright_YYYY` | latest copyright year ≤ 2023 | strong |
| `builder_*` | Wix / GoDaddy / Weebly / Squarespace fingerprint | strong |
| `unreachable:*`, `http_error_*` | dead or erroring | strong (immediate `DYING`) |
| `no_booking` | no scheduling/booking capability | **weak** |

**2+ flags including at least one strong flag → `DYING`.** Otherwise `OK`,
and `OK` is discarded.

The weak/strong split is a deliberate change from a plain "2+ flags" rule.
Most healthy small CPA firms legitimately have no online booking, so counting
`no_booking` as a full flag would push perfectly good sites into `DYING` and
dirty the list. It can contribute to a `DYING` call but never cause one alone.

Copyright ranges (`© 2015-2026`) resolve to the **latest** year, so a site with
an old founding date isn't wrongly called stale.

## Quality filter and score

Keep only `rating >= 4.3` **and** `reviews >= 15` — established firms with a
real client book.

```
score = min(reviews, 100) x (rating / 5) x grade_weight
grade_weight: NONE = 1.0, DYING = 0.8
```

The filter runs *before* grading, so we never spend time fetching sites for
firms that could never qualify.

## Output

`scored_firms.csv`, sorted by score descending:

`score, name, city, state, phone, email, rating, reviews, website, grade, problems`

`summary.txt` carries counts by state and by grade. If fewer than `--goal`
(300) firms qualify, `report` says so and suggests how to widen the pull.

## Verification

`verify --top 20` prints a worksheet for manual spot-checking. **Do this before
handing the list to staff** — open each site, confirm the grade is fair, and
delete false positives from the CSV.

## Tests

```bash
python -m pytest prospecting/tests/ -q
```

27 tests, no network required — the grading logic in `grade_html()` is pure and
takes an already-fetched response, so it's fully testable offline.
