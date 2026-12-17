"""Live check of the Monid client against the real API. Uses free-tier quota.

Usage (from backend/):
    .venv\\Scripts\\python scripts\\smoke_monid.py search "Heads of growth at fintech startups in NYC"
    .venv\\Scripts\\python scripts\\smoke_monid.py linkedin --title "Head of Growth" --location "New York"
    .venv\\Scripts\\python scripts\\smoke_monid.py email https://www.linkedin.com/in/someone

Add --raw to print the raw provider output (useful to confirm response shapes).
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings  # noqa: E402
from app.services.monid_client import MonidClient, MonidError  # noqa: E402


async def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("search"); s.add_argument("description"); s.add_argument("--limit", type=int, default=3)
    li = sub.add_parser("linkedin")
    for f in ("title", "company", "location", "keywords"):
        li.add_argument(f"--{f}")
    li.add_argument("--limit", type=int, default=3)
    e = sub.add_parser("email"); e.add_argument("linkedin_url")
    ap.add_argument("--raw", action="store_true")
    a = ap.parse_args()

    st = get_settings()
    try:
        async with MonidClient(st.monid_api_key, st.monid_base_url) as c:
            if a.cmd == "search":
                res = await c.search_people_by_description(a.description, a.limit)
            elif a.cmd == "linkedin":
                res = await c.search_linkedin(title=a.title, company=a.company, location=a.location,
                                              keywords=a.keywords, limit=a.limit)
            else:
                res = await c.find_work_email(linkedin_url=a.linkedin_url)
    except MonidError as err:
        print(f"{type(err).__name__}: {err} (http={err.http_status}, run={err.run_id})")
        return 1

    items = res if isinstance(res, list) else [res]
    if not items or items == [None]:
        print("No results.")
        return 0
    for it in items:
        row = {k: v for k, v in vars(it).items() if k != "raw"}
        print(json.dumps(row, ensure_ascii=False))
        if a.raw:
            print("  raw:", json.dumps(it.raw, ensure_ascii=False)[:2000])
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
