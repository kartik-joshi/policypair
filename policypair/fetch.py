"""Re-download the corpus listed in data/sources.json (EN + FR pages).

    python -m policypair.fetch            # skip files that already exist
    python -m policypair.fetch --force

Pages are public Government of Canada content, reproduced here for
non-commercial use under the Canada.ca terms (see NOTICE.md). Requests are sequential and spaced out to be polite
(tbs-sct.canada.ca rate-limits bursts).
"""
from __future__ import annotations

import argparse
import re
import time
import urllib.request

from .config import RAW_DIR
from .ingest import load_sources

UA = "Mozilla/5.0 (compatible; PolicyPair corpus builder; research use)"


def fetch(force: bool = False, delay: float = 3.0) -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    for d in load_sources()["documents"]:
        for lang in ("en", "fr"):
            out = RAW_DIR / d["file"][lang]
            if out.exists() and out.stat().st_size > 10_000 and not force:
                print(f"skip  {out.name}")
                continue
            req = urllib.request.Request(d["url"][lang], headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:   # follows redirects
                html = r.read().decode("utf-8")
            if "<title>Request Rejected" in html:
                raise RuntimeError(f"rate-limited on {d['url'][lang]}; retry later")
            # Analytics and site scripts are not policy text; do not keep or republish them.
            html = re.sub(r"<script\b.*?</script\s*>", "", html, flags=re.S | re.I)
            out.write_text(html, encoding="utf-8")
            print(f"saved {out.name} ({len(html):,} chars)")
            time.sleep(delay)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    fetch(ap.parse_args().force)
