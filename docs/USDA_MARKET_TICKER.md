# USDA AMS market ticker

The ticker displays published USDA livestock transactions in dollars per hundredweight (`cwt`). It is a report-driven benchmark, not a streaming quote.

| Ticker | USDA Market News report | Report schedule |
| --- | --- | --- |
| Sheep/lamb | Producers Livestock Sheep and Goat Auction, San Angelo, TX (AMS_2014); hair-breed slaughter lambs, Choice/Prime 1-3, live weight | Tuesday weekly |
| Hogs | Daily Direct Prior Day Hog Report (AMS_3458); negotiated purchases on live basis, 240-320 lb | Business days |
| Cattle | 5 Area Daily Weighted Average Direct Slaughter Cattle - Negotiated (AMS_2466); live-basis total, with the latest valid live class retained if the report has no live total | Business days |

The backend checks the USDA report APIs every 15 minutes. It stores the last valid published observation in the ignored local vault at `vault_system/site_data/market_data_cache.json`, so report closures, weekends, holidays, temporary outages, and process restarts do not erase it. Stale status follows each report's schedule and Central Time publication window. Report date, source, and price basis remain visible. Only source-reported changes are displayed; unavailable change data is omitted.

The backend uses USDA MARS v1.2 when `MARS_API_KEY` is configured in the private root `.env` and passed into the backend service on its next authorized container recreation. Without a MARS key, it uses USDA's public Data Mart feed for the two direct LMR reports and the official AMS sheep auction PDF. The PDF is the same AMS_2014 market report, not an alternate price source. No futures, carcass cutout, calculated live conversion, or invented price is used.

Useful source links: [USDA AMS sheep auction reports](https://www.ams.usda.gov/market-news/sheep-auction-reports), [USDA AMS swine direct reports](https://www.ams.usda.gov/market-news/swine-direct-reports), and [USDA AMS national direct slaughter cattle reports](https://www.ams.usda.gov/market-news/national-direct-slaughter-cattle-reports).
