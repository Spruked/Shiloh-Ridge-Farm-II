# Farm content publication

`scripts/content/farm_content.json` is the reviewed source for the About page update and five educational articles. The publisher preserves existing posts, uses stable article IDs, and previews changes by default.

Preview against the local development API:

```sh
python3 scripts/publish_farm_content.py --api http://127.0.0.1:12000/api
```

Apply only to the local API after reviewing the preview. Supply a short-lived administrator bearer token through `FARM_ADMIN_TOKEN`; do not put credentials in the content file or source control:

```sh
FARM_ADMIN_TOKEN="$ADMIN_TOKEN" python3 scripts/publish_farm_content.py \
  --api http://127.0.0.1:12000/api --apply
```

The publisher refuses non-local API hosts and re-reads About and Blog before writing to detect intervening edits. It adds posts by stable ID and title, preserves existing posts, and reads both resources back after publication.

The Katahdin history article references [Katahdin Hair Sheep International's breed history](https://katahdins.org/about/about-history/). The direct-farm buying article references [University of Missouri Extension's guide](https://extension.missouri.edu/publications/mx3001).
