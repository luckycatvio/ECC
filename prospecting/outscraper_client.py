"""Outscraper Google Maps client with a hard spend guard.

Two rules drive the design:
  1. Never start a pull that could cost more than the caller authorised.
  2. Never lose a row we already paid for -- every batch is appended to a
     JSONL checkpoint the moment it lands, so a crash resumes for free.
"""

import json
import os
import time

BASE_URL = "https://api.outscraper.cloud"
SEARCH_PATH = "/maps/search-v3"

# Outscraper Google Maps pricing (verify at outscraper.com/pricing before a run).
FREE_TIER_ROWS = 500
RATE_PER_1K = 3.00

# Fields we ask for; keeps the payload small and the cost predictable.
FIELDS = ("name,full_address,city,state,postal_code,phone,site,rating,"
          "reviews,place_id,email_1")


class SpendGuardError(RuntimeError):
    pass


def estimate_cost(rows, free_tier_remaining=FREE_TIER_ROWS,
                  rate_per_1k=RATE_PER_1K):
    """Dollar cost of pulling `rows` records."""
    billable = max(0, rows - max(0, free_tier_remaining))
    return round(billable / 1000.0 * rate_per_1k, 2)


def _normalize(raw, plan_row):
    """Outscraper row -> our flat schema."""
    site = (raw.get("site") or "").strip()
    return {
        "place_id": raw.get("place_id") or "",
        "name": (raw.get("name") or "").strip(),
        "city": (raw.get("city") or plan_row.get("city") or "").strip(),
        "state": (raw.get("state") or plan_row.get("state") or "").strip(),
        "address": (raw.get("full_address") or "").strip(),
        "phone": (raw.get("phone") or "").strip(),
        "email": (raw.get("email_1") or "").strip(),
        "rating": raw.get("rating") or "",
        "reviews": raw.get("reviews") or 0,
        "website": site,
        "query_term": plan_row.get("term", ""),
    }


class OutscraperClient:
    def __init__(self, api_key, max_spend=50.0, checkpoint=None,
                 free_tier_remaining=FREE_TIER_ROWS):
        if not api_key:
            raise ValueError("Outscraper API key is required")
        self.api_key = api_key
        self.max_spend = max_spend
        self.checkpoint = checkpoint
        self.free_tier_remaining = free_tier_remaining
        self.rows_pulled = 0

    @property
    def spent(self):
        return estimate_cost(self.rows_pulled, self.free_tier_remaining)

    def _headers(self):
        return {"X-API-KEY": self.api_key, "Accept": "application/json"}

    def _submit(self, client, query, limit):
        resp = client.get(
            BASE_URL + SEARCH_PATH,
            params={
                "query": query,
                "limit": limit,
                "language": "en",
                "region": "US",
                "dropDuplicates": "true",
                "async": "true",
                "fields": FIELDS,
            },
            headers=self._headers(),
            timeout=60.0,
        )
        resp.raise_for_status()
        return resp.json()

    def _poll(self, client, results_url, max_wait=900, interval=5):
        deadline = time.time() + max_wait
        while time.time() < deadline:
            resp = client.get(results_url, headers=self._headers(), timeout=60.0)
            if resp.status_code == 202:
                time.sleep(interval)
                continue
            resp.raise_for_status()
            payload = resp.json()
            status = (payload.get("status") or "").lower()
            if status in ("success", "finished"):
                return payload.get("data") or []
            if status in ("error", "failed"):
                raise RuntimeError("Outscraper job failed: %s" % payload)
            time.sleep(interval)
        raise TimeoutError("Outscraper job did not finish within %ss" % max_wait)

    def _append_checkpoint(self, rows):
        if not self.checkpoint or not rows:
            return
        with open(self.checkpoint, "a", encoding="utf-8") as fh:
            for row in rows:
                fh.write(json.dumps(row) + "\n")

    def pull(self, plan, per_query_limit=10, target_rows=None, progress=None):
        """Run the query plan, checkpointing as we go. Returns deduped rows."""
        import httpx

        planned = len(plan) * per_query_limit
        projected = estimate_cost(planned, self.free_tier_remaining)
        if projected > self.max_spend:
            raise SpendGuardError(
                "Planned pull of %d rows would cost ~$%.2f, over the $%.2f cap."
                % (planned, projected, self.max_spend)
            )

        seen = set(load_checkpoint_ids(self.checkpoint))
        collected = []
        with httpx.Client() as client:
            for idx, plan_row in enumerate(plan, 1):
                if target_rows and len(seen) >= target_rows:
                    break
                if self.spent >= self.max_spend:
                    raise SpendGuardError(
                        "Spend cap $%.2f reached after %d rows."
                        % (self.max_spend, self.rows_pulled)
                    )
                try:
                    submitted = self._submit(client, plan_row["query"],
                                             per_query_limit)
                    results_url = (submitted.get("results_location")
                                   or submitted.get("results_url"))
                    data = (self._poll(client, results_url) if results_url
                            else submitted.get("data") or [])
                except Exception as exc:  # noqa: BLE001
                    print("  ! %s -- %s" % (plan_row["query"], exc))
                    continue

                batch = []
                for group in data:
                    for raw in (group if isinstance(group, list) else [group]):
                        self.rows_pulled += 1
                        row = _normalize(raw, plan_row)
                        if not row["place_id"] or row["place_id"] in seen:
                            continue
                        seen.add(row["place_id"])
                        batch.append(row)
                self._append_checkpoint(batch)
                collected.extend(batch)
                if progress:
                    progress(idx, len(plan), len(seen), self.spent)
        return collected


def load_checkpoint_ids(path):
    if not path or not os.path.exists(path):
        return set()
    ids = set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                ids.add(json.loads(line).get("place_id"))
            except json.JSONDecodeError:
                continue
    return {i for i in ids if i}


def load_checkpoint_rows(path):
    if not path or not os.path.exists(path):
        return []
    rows, seen = [], set()
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            pid = row.get("place_id")
            if pid and pid not in seen:
                seen.add(pid)
                rows.append(row)
    return rows
