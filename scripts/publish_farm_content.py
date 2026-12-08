#!/usr/bin/env python3
"""Preview or publish reviewed content through existing authenticated About/Blog APIs.
Default: read-only preview. Explicit --apply required. Run locally; no credentials in Git.
Existing blog posts are preserved, stable IDs prevent duplicate additions.
"""
import argparse
import datetime
import getpass
import json
import urllib.request
import urllib.parse

CONTENT = json.loads("{\"about\":{\"title\":\"Our Farm. Our Story. Our Commitment.\",\"content\":\"Shiloh Ridge Farm is an independently operated livestock farm in Maitland, Missouri. Our work centers on responsible animal husbandry, practical breeding decisions and honest relationships with buyers. Katahdin hair sheep are an important part of our operation, alongside our experience raising hogs and other livestock.\\n\\nWe emphasize pasture-based feeding, supplementing with grain when appropriate, and providing medical treatment when animals need it. Our Great Pyrenees guardian dog Shep and his offspring have helped protect our livestock. We believe accurate animal records, documented parentage and straightforward communication matter long after a sale.\\n\\nIntegrity is the Backbone, Honesty the Muscle.\",\"mission\":\"To raise quality livestock through responsible animal husbandry, conduct business with honesty and integrity, and provide customers with accurate information and dependable personal service.\",\"history\":\"Established in 2010 by Dominic “Sonny” Hanway on approximately ten acres in Maitland, Missouri, Shiloh Ridge Farm grew through hands-on experience. At different points in its history, the hog operation reached approximately 160 animals and the sheep operation approximately 50 head. These are historical figures, not current inventory.\\n\\nOur introduction to Katahdins was unexpected: Dominic thought he was buying goats and discovered he had purchased Katahdin lambs. That experience helped shape the direction of the farm.\\n\\nHistorical breed association records document Dominic and Thea Hanway of Shiloh Ridge Farm in the Fall 2016 Katahdin Hairald new-member listing. The October 2023 KHSI directory lists the farm with the flock prefix DEH and a sheep-for-sale designation. These records document historical participation, not current membership or individual animal registration.\\n\\nHistorical references:\\nhttps://katahdins.org/wp/wp-content/uploads/2022/10/Katahdin_Hairald_2016_Fall.pdf\\nhttps://katahdins.org/wp/wp-content/uploads/2023/10/20231023-KHSI-Member-Directory.pdf\"},\"posts\":[{\"id\":\"srf-education-katahdin-small-farms\",\"title\":\"Why Katahdin Sheep Are a Practical Choice for Small Farms\",\"tags\":[\"Katahdin sheep\",\"Missouri sheep farming\",\"pasture management\"],\"content\":\"Choosing a sheep breed begins with understanding your land, available labor and production goals. Katahdins are American-developed hair sheep selected for meat production and practical flock management.\\n\\n## Naturally shedding coats\\nKatahdins generally shed their coats without routine shearing. For a producer focused on meat and breeding stock rather than wool, that can reduce recurring labor. Individual coat shedding varies, so inspect animals rather than assuming every sheep has the same coat characteristics.\\n\\n## Pasture and nutrition\\nA forage-based system requires adequate water, fencing, shelter and seasonal feed planning. Pasture quality changes throughout the year. Supplement feed when forage does not meet nutritional needs, and adjust stocking rates to available land.\\n\\n## Health and breeding\\nParasite resistance is a selection trait, not immunity. Monitor flock condition and work with a veterinarian on a suitable health program. When buying breeding animals, ask for available parentage, registration and performance records.\\n\\n## Getting started\\nBegin with a flock size you can manage and maintain records of births, tags, treatments, breeding and sales. Contact Shiloh Ridge Farm in Maitland, Missouri, to discuss current Katahdin availability and your flock objectives.\\n\\nFurther reading: Katahdin Hair Sheep International — https://katahdins.org/\",\"author\":\"Shiloh Ridge Farm\",\"featured\":false},{\"id\":\"srf-education-choosing-breeding-ram\",\"title\":\"Choosing a Breeding Ram: An Investment in Your Flock's Future\",\"tags\":[\"Katahdin rams\",\"breeding stock\",\"sheep bloodlines\"],\"content\":\"A ram may influence several generations of a flock. Selecting him deserves careful consideration, whether you are starting with a few ewes or expanding an established breeding program.\\n\\n## Establish breeding goals\\nDecide which traits matter to your operation: growth, maternal performance, structural soundness, parasite resistance or genetic diversity. No single trait tells the whole story.\\n\\n## Review pedigree and records\\nAsk for the animal's permanent identification, sire, dam, registration status and available performance information. Compare parentage with your existing flock to avoid unwanted close breeding. Registration documents pedigree; it does not guarantee fertility or health.\\n\\n## Evaluate the animal\\nObserve mobility, physical condition and overall structure. A veterinary breeding soundness examination may be appropriate before breeding. Ask about previous breeding history where documented.\\n\\n## Keep his history together\\nA productive ram may be sold repeatedly during his life. Retain his identification, original pedigree, transfer paperwork and documented breeding information so future owners can make informed decisions.\\n\\nContact Shiloh Ridge Farm to discuss available breeding animals and the documentation associated with each individual listing.\\n\\nFurther reading: National Sheep Improvement Program — https://nsip.org/\",\"author\":\"Shiloh Ridge Farm\",\"featured\":false},{\"id\":\"srf-education-livestock-records\",\"title\":\"Why Livestock Records Matter Long After the Sale\",\"tags\":[\"sheep registration\",\"lineage records\",\"ownership history\"],\"content\":\"An animal's value is connected not only to its physical condition but also to what is known about its history. Birth, parentage, treatments and ownership records help producers make better decisions.\\n\\n## Permanent identification\\nUse a consistent animal identifier to connect records throughout the animal's lifetime. Farm tags, official identification and breed registration numbers serve different purposes.\\n\\n## Preserve parentage\\nRecord documented sire and dam information. If a parent is unknown, say so rather than guessing. Accurate incomplete records are preferable to invented pedigrees.\\n\\n## Document care and sales\\nMaintain treatment dates, weights and observations, along with sale dates and transfer documents. A farm record does not replace veterinary certification or official movement paperwork.\\n\\n## Registration and ownership\\nOfficial Katahdin registration and transfers are governed by KHSI. Farm-issued lineage records can supplement those documents but do not replace them. Retain original paperwork when ownership changes.\\n\\nShiloh Ridge Farm is developing improved lifetime livestock documentation to help preserve animal histories across multiple owners. Ask the farm about the current availability of these services.\\n\\nFurther reading: KHSI registration — https://katahdins.org/register-sheep/\",\"author\":\"Shiloh Ridge Farm\",\"featured\":false},{\"id\":\"srf-education-katahdin-history\",\"title\":\"The American History of Katahdin Sheep\",\"tags\":[\"Katahdin sheep history\",\"hair sheep\",\"breed education\"],\"content\":\"Katahdin sheep originated in Maine in the late 1950s through the breeding work of Michael Piel. His goal was a practical meat sheep with a shedding coat and useful production traits. Caribbean hair sheep and British breeds contributed to the developing flock.\\n\\n## A breed named for Maine\\nThe name Katahdin honors Mount Katahdin. Selective breeding over subsequent decades helped establish a recognizable American hair sheep breed. Katahdin Hair Sheep International was established in 1985 to support the breed's development and registration.\\n\\n## Why the breed appeals to producers\\nNaturally shedding coats can reduce shearing labor. Maternal ability, adaptability and parasite resistance are important breeding considerations, though performance differs among animals and management environments.\\n\\n## Our Missouri connection\\nShiloh Ridge Farm's historical association with KHSI is documented in its 2016 new-member publication and 2023 membership directory. We value accurate documentation and practical flock management.\\n\\nFurther reading: https://katahdins.org/about/about-history/\",\"author\":\"Shiloh Ridge Farm\",\"featured\":false},{\"id\":\"srf-education-direct-farm-lamb\",\"title\":\"Buying Lamb Directly From a Missouri Farm\",\"tags\":[\"farm-raised lamb\",\"live weight\",\"hanging weight\"],\"content\":\"Buying lamb directly from a farm begins with understanding availability, pricing and processing arrangements. Ask the producer which weight basis applies to the purchase.\\n\\n## Three different weights\\nLive weight is measured before processing. Hanging weight is the carcass weight after initial processing. Packaged weight is the finished meat prepared for storage. These quantities differ; bone content, trimming, carcass composition and cut selections affect the final yield.\\n\\n## Plan your purchase\\nConsider freezer space, household consumption and your preferred cuts. Chops, roasts, shanks and ground lamb may be available depending on the processor and your selections.\\n\\n## Confirm costs and fulfillment\\nAsk whether processing is included, how the final price is calculated and when pickup can be arranged. A pre-order is a request for fulfillment, not a guarantee of immediate availability.\\n\\nContact Shiloh Ridge Farm for current offerings and arrangements.\\n\\nFurther reading: University of Missouri Extension — https://extension.missouri.edu/publications/mx3001\",\"author\":\"Shiloh Ridge Farm\",\"featured\":false}]}")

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
    print(json.dumps({"api":base,"about_current":{k:about.get(k) for k in changes},"about_proposed":changes,"blog_existing_count":len(existing),"blog_additions":additions}, indent=2, ensure_ascii=False))
    if not args.apply:
        print("Preview only. No records changed.")
        return
    if input("Confirm content publication to " + base + " (type PUBLISH): ") != "PUBLISH":
        return
    token = getpass.getpass("Administrator bearer token: ")
    if not token or token == "demo-token-2025":
        raise ValueError("Real administrator token required")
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
