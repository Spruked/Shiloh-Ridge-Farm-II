#!/usr/bin/env python3
"""Preview or publish reviewed content through existing authenticated About/Blog APIs.
Default: read-only preview. Explicit --apply required. Run locally; no credentials in Git.
Existing blog posts are preserved, stable IDs prevent duplicate additions.
"""
import argparse
import datetime
import json
from pathlib import Path
import os
import urllib.request
import urllib.parse

CONTENT = json.loads((Path(__file__).parent / "content" / "farm_content.json").read_text(encoding="utf-8"))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--api", required=True, help="Local API base including /api")
    p.add_argument("--apply", action="store_true")
    args = p.parse_args()
    base = args.api.rstrip("/")
    u = urllib.parse.urlparse(base)
    if u.scheme not in ("http", "https") or u.hostname not in ("localhost", "127.0.0.1", "::1") or u.path != "/api" or u.username or u.password or u.query or u.fragment:
        p.error("Use an explicit local API base, e.g. http://localhost:12001/api")
    token = None
    def call(path, data=None):
        headers = {"Accept": "application/json"}
        if data is not None:
            headers.update({"Content-Type": "application/json", "Authorization": "Bearer " + token})
        req = urllib.request.Request(base + path, data=None if data is None else json.dumps(data).encode(), headers=headers, method="GET" if data is None else "PUT")
        with urllib.request.urlopen(req, timeout=20) as response:
            return json.load(response)
    about = call("/about")
    blog = call("/blog")
    existing = blog.get("posts")
    if not isinstance(existing, list) or not all(isinstance(x, dict) for x in existing):
        raise ValueError("Unexpected existing blog format; no writes performed")
    ids = {x.get("id") for x in existing}
    titles = {str(x.get("title", "")).strip().casefold() for x in existing}
    date = datetime.date.today().isoformat()
    additions = [dict(x, published_date=date) for x in CONTENT["posts"] if x["id"] not in ids and x["title"].casefold() not in titles]
    changes = {k:v for k,v in CONTENT["about"].items() if about.get(k) != v}
    print(json.dumps({"api":base,"about_fields_to_update":sorted(changes),"blog_existing_count":len(existing),"blog_additions":[{"id":x["id"],"title":x["title"],"published_date":x["published_date"]} for x in additions]}, indent=2, ensure_ascii=False))
    if not args.apply:
        print("Preview only. No records changed.")
        return
    token = os.environ.get("FARM_ADMIN_TOKEN", "").strip()
    if not args.apply or not token:
        raise ValueError("--apply and FARM_ADMIN_TOKEN are required to publish")
    # Abort if any record changed since preview; API does not offer atomic compare-and-swap.
    if call("/about") != about or call("/blog") != blog:
        raise RuntimeError("Content changed since preview; rerun")
    if changes:
        call("/about", changes)
        if any(call("/about").get(k) != v for k,v in changes.items()):
            raise RuntimeError("About verification failed; inspect before continuing")
        print("About content saved and read back.")
    if additions:
        call("/blog", {"posts": existing + additions})
        saved = call("/blog").get("posts", [])
        if not all(x in saved for x in existing + additions):
            raise RuntimeError("Blog verification failed; inspect saved content")
        print("Blog additions saved and read back.")
    print("Content publication complete. Review public pages before deployment.")

if __name__ == "__main__":
    main()
