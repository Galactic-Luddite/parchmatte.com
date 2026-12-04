"""Validate public page indexing signals without network access."""
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import unittest
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
BASE = "https://parchmatte.com"
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
PAGES = {
    "/": "index.html",
    "/compare/": "compare/index.html",
    "/privacy/": "privacy/index.html",
    "/terms/": "terms/index.html",
    "/guides/paper-texture-on-mac/": "guides/paper-texture-on-mac/index.html",
}
MIN_LASTMOD = {
    "/": date(2026, 11, 14),
    "/compare/": date(2026, 11, 14),
    "/guides/paper-texture-on-mac/": date(2026, 11, 14),
}


class Page(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.canonicals = []
        self.og_urls = []
        self.directives = []
        self.links = []
        self.feed(source)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "link" and "canonical" in (a.get("rel") or "").lower().split():
            self.canonicals.append(a.get("href"))
        if tag == "meta":
            if a.get("property") == "og:url":
                self.og_urls.append(a.get("content"))
            if (a.get("name") or "").lower() in ("robots", "googlebot"):
                self.directives.extend((a.get("content") or "").lower().replace(",", " ").split())
        if tag == "a" and a.get("href"):
            self.links.append(a["href"])


class SEOTests(unittest.TestCase):
    def test_sitemap(self):
        urls = ET.parse(ROOT / "sitemap.xml").findall("s:url", NS)
        locations = [u.findtext("s:loc", namespaces=NS) for u in urls]
        self.assertCountEqual(locations, [BASE + p for p in PAGES])
        for entry, location in zip(urls, locations):
            with self.subTest(url=location):
                stamp = date.fromisoformat(entry.findtext("s:lastmod", namespaces=NS))
                self.assertLessEqual(stamp, date.today())
                path = urlsplit(location).path
                if path in MIN_LASTMOD:
                    self.assertGreaterEqual(stamp, MIN_LASTMOD[path])

    def test_canonical_and_indexability(self):
        robots = RobotFileParser()
        robots.parse((ROOT / "robots.txt").read_text().splitlines())
        self.assertIn(BASE + "/sitemap.xml", robots.site_maps() or [])
        self.assertEqual((ROOT / "CNAME").read_text().strip(), urlsplit(BASE).hostname)
        for path, filename in PAGES.items():
            with self.subTest(path=path):
                url = BASE + path
                page = Page((ROOT / filename).read_text())
                self.assertEqual(page.canonicals, [url])
                self.assertEqual(page.og_urls, [url])
                self.assertFalse({"noindex", "none"} & set(page.directives))
                self.assertTrue(robots.can_fetch("Googlebot", url))
                for href in page.links:
                    target = urlsplit(urljoin(url, href))
                    if target.hostname not in (urlsplit(BASE).hostname, "www.parchmatte.com"):
                        continue
                    p = target.path
                    if p.endswith("/index.html"):
                        self.fail(f"Noncanonical internal link: {href}")
                    if p + "/" in PAGES:
                        self.fail(f"Missing trailing slash: {href}")
                    if p in PAGES:
                        self.assertEqual(target.scheme, "https")
                        self.assertEqual(target.hostname, urlsplit(BASE).hostname)


if __name__ == "__main__":
    unittest.main()
