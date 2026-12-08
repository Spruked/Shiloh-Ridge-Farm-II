import { useEffect } from "react";
import { useLocation } from "react-router-dom";

const ORIGIN = "https://shilohridgekatahdins.com";
const DEFAULT_SEO = {
  title: "Missouri Katahdin Sheep Breeders | Shiloh Ridge Farm",
  description: "Shiloh Ridge Farm in Maitland, Missouri, established in 2010. Explore Katahdin hair sheep, breeding stock, livestock availability and farm information.",
};
const PAGE_SEO = {
  "/": DEFAULT_SEO,
  "/livestock": { title: "Katahdin Sheep for Sale in Missouri | Shiloh Ridge Farm", description: "Browse current livestock listings in Maitland, Missouri, including Katahdin sheep and breeding stock. Contact Shiloh Ridge Farm about individual availability." },
  "/products": { title: "Farm Products in Northwest Missouri | Shiloh Ridge Farm", description: "Explore farm products and ordering options from Shiloh Ridge Farm in Maitland, Missouri. Check current availability and contact the farm." },
  "/katahdin": { title: "Katahdin Hair Sheep Breed Guide | Shiloh Ridge Farm", description: "Learn about Katahdin hair sheep, natural shedding, parasite resistance, maternal traits, KHSI registration and genetic improvement." },
  "/about": { title: "Our Story Since 2010 | Shiloh Ridge Farm, Missouri", description: "Meet Dominic Sonny Hanway and discover the history of Shiloh Ridge Farm, its Katahdin flock and Great Pyrenees guardians in Maitland, Missouri." },
  "/certificates": { title: "Livestock Lineage Certificates | Shiloh Ridge Farm", description: "Farm-issued Katahdin sheep lineage certificates in Maitland, Missouri. Supplement breed registration with documented pedigree and certificate verification." },
  "/contact": { title: "Contact Shiloh Ridge Farm | Maitland, Missouri", description: "Contact Shiloh Ridge Farm about Katahdin sheep, livestock availability, farm products and pickup arrangements in Northwest Missouri." },
  "/blog": { title: "Katahdin Sheep & Farm Notes | Shiloh Ridge Farm", description: "Explore practical farm notes about Katahdin sheep, breeding, livestock care, pasture management and seasonal farm work." },
  "/auctions": { title: "Livestock Auctions & Availability | Shiloh Ridge Farm", description: "Explore livestock auction information and direct-sale opportunities at Shiloh Ridge Farm in Northwest Missouri." },
  "/privacy": { title: "Privacy Policy | Shiloh Ridge Farm", description: "Read how Shiloh Ridge Farm handles information submitted through its website." },
  "/terms": { title: "Website & Sale Terms | Shiloh Ridge Farm", description: "Review website terms and conditions for livestock inquiries, orders and farm transactions." },
};
function setMeta(attribute, key, value) {
  let element = document.head.querySelector(`meta[${attribute}="${key}"]`);
  if (!element) {
    element = document.createElement("meta");
    element.setAttribute(attribute, key);
    document.head.appendChild(element);
  }
  element.setAttribute("content", value);
}
export default function SeoManager() {
  const { pathname } = useLocation();
  useEffect(() => {
    const path = pathname === "/" ? "/" : pathname.replace(/\/$/, "");
    const detail = /^\/livestock\/[^/]+$/.test(path);
    const known = Object.prototype.hasOwnProperty.call(PAGE_SEO, path) || detail;
    const seo = PAGE_SEO[path] || (detail ? { title: "Livestock Record | Shiloh Ridge Farm", description: "Review individual livestock information and contact Shiloh Ridge Farm about availability." } : { title: "Shiloh Ridge Farm", description: "Shiloh Ridge Farm in Maitland, Missouri." });
    const canonical = ORIGIN + path;
    document.title = seo.title;
    setMeta("name", "description", seo.description);
    setMeta("name", "robots", known ? "index, follow, max-image-preview:large" : "noindex, nofollow");
    setMeta("property", "og:type", "website");
    setMeta("property", "og:site_name", "Shiloh Ridge Farm");
    setMeta("property", "og:title", seo.title);
    setMeta("property", "og:description", seo.description);
    setMeta("property", "og:url", canonical);
    setMeta("property", "og:image", ORIGIN + "/Sheep+Grazing+Sunset.webp");
    setMeta("name", "twitter:card", "summary_large_image");
    setMeta("name", "twitter:title", seo.title);
    setMeta("name", "twitter:description", seo.description);
    setMeta("name", "twitter:image", ORIGIN + "/Sheep+Grazing+Sunset.webp");
    let link = document.head.querySelector('link[rel="canonical"]');
    if (!link) {
      link = document.createElement("link");
      link.rel = "canonical";
      document.head.appendChild(link);
    }
    if (known) link.href = canonical;
    else link.remove();
  }, [pathname]);
  return null;
}
