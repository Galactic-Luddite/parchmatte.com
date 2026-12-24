#!/usr/bin/env python3
"""Check every public page against docs/seo-rules.md. No network access.

    python3 scripts/check_seo.py

A FAIL has published Google guidance or a project rule behind it and exits 1.
A WARN is advice and never fails, unless --strict is given. Pages are discovered,
so a new page is checked without being added to a list. A pass does not mean Google
will index or rank a page.
"""
import argparse
from collections import namedtuple
from datetime import date, datetime
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASE = "https://parchmatte.com"
HOSTS = {"parchmatte.com", "www.parchmatte.com"}
NS = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
NOT_PAGES = {"scripts", "docs", "drafts", "node_modules"}
VERIFICATION = re.compile(r"google[0-9a-f]+\.html")
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}

Finding = namedtuple("Finding", "level rule page message")

VAGUE_LINKS = {"click here", "here", "read more", "more", "learn more", "link", "this page", "website", "article"}
VAGUE_TITLES = {"home", "untitled", "page", "index", "new page"}
HEALTH = re.compile(
    r"\beyes?[- ]?(?:strain|care|comfort|fatigue|health|protection|relief)\b|"
    r"\b(?:protects?|saves?|rests?|soothes?|relax(?:es)?) your eyes\b|"
    r"\b(?:easier|easy|gentler?|kinder|softer) on (?:the|your) eyes\b|"
    r"\bheadaches?\b|\bmigraines?\b|\bblue[- ]light\b|\binsomnia\b|\bcircadian\b|"
    r"\bmelatonin\b|\b(?:better sleep|sleep better)\b", re.I)
# https://developers.google.com/search/docs/appearance/structured-data/software-app
APP_CATEGORIES = {name + "Application" for name in (
    "Game", "SocialNetworking", "Travel", "Shopping", "Sports", "Lifestyle", "Business", "Design",
    "Developer", "Driver", "Educational", "Health", "Finance", "Security", "Browser", "Communication",
    "DesktopEnhancement", "Entertainment", "Multimedia", "Home", "Utilities", "Reference")}


class Page(HTMLParser):
    """Collect the parts of a page that search engines read."""

    def __init__(self, source):
        super().__init__()
        self.titles, self.h1s, self.links, self.images, self.schemas = [], [], [], [], []
        self.metas, self.canonicals, self.outside_head = [], [], []
        self.text = []
        self._head = False
        self._open = {}
        self._hidden = None
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        a = {name: value or "" for name, value in attrs}
        if tag == "head":
            self._head = True
        elif tag == "body":
            self._head = False
        elif tag == "title" and self._hidden is None and "svg" not in self._open:
            self._open["title"] = []
        elif tag in ("h1", "svg"):
            self._open[tag] = []
        elif tag == "a" and "href" in a:
            self._open["a"] = [a["href"], a.get("aria-label") or a.get("title") or "", []]
        elif tag == "img":
            self.images.append(({name for name, _ in attrs}, a))
            if "a" in self._open:
                self._open["a"][2].append(a.get("alt", ""))
        elif tag == "meta":
            self.metas.append(a)
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split():
            self.canonicals.append(a.get("href", ""))
            if not self._head:
                self.outside_head.append("canonical")
        elif tag in ("script", "style", "template"):
            self._hidden = [tag, a.get("type", ""), []]

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self._hidden and tag == self._hidden[0]:
            if self._hidden[1] == "application/ld+json":
                self.schemas.append("".join(self._hidden[2]))
            self._hidden = None
        elif tag == "head":
            self._head = False
        elif tag in self._open:
            value = self._open.pop(tag)
            if tag == "title":
                self.titles.append(squash("".join(value)))
            elif tag == "h1":
                self.h1s.append(squash("".join(value)))
            elif tag == "a":
                self.links.append((value[0], squash("".join(value[2])) or squash(value[1])))

    def handle_data(self, data):
        if self._hidden:
            self._hidden[2].append(data)
            return
        for tag in ("title", "h1"):
            if tag in self._open:
                self._open[tag].append(data)
        if "a" in self._open:
            self._open["a"][2].append(data)
        if not self._head:
            self.text.append(data)

    def meta(self, name):
        return [m.get("content", "").strip() for m in self.metas
                if name in (m.get("name", "").lower(), m.get("property", "").lower())]

    @property
    def visible(self):
        return squash(" ".join(self.text))

    @property
    def noindex(self):
        rules = " ".join(self.meta("robots") + self.meta("googlebot")).lower().replace(",", " ").split()
        return bool({"noindex", "none"} & set(rules))


def squash(text):
    return " ".join(text.split())


def discover(root):
    """Return {url path: file} for every public HTML page."""
    found = {}
    for path in sorted(root.rglob("*.html")):
        parts = path.relative_to(root).parts
        if any(p in NOT_PAGES or p.startswith(".") for p in parts[:-1]) or VERIFICATION.fullmatch(path.name):
            continue
        name = "/".join(parts)
        found["/" + (name[:-len("index.html")] if path.name == "index.html" else name)] = path
    return found


def local_file(root, url):
    """Return the file an own-domain or relative URL points at, or None for other sites."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in HOSTS:
        return None
    path = (root / unquote(parts.path).lstrip("/")).resolve()
    return path / "index.html" if path.is_dir() else path


def nodes(value):
    """Yield every object inside parsed JSON-LD."""
    if isinstance(value, dict):
        yield value
        for item in value.values():
            yield from nodes(item)
    elif isinstance(value, list):
        for item in value:
            yield from nodes(item)


def types(node):
    value = node.get("@type")
    return set(value) if isinstance(value, list) else {value}


def as_list(value):
    return value if isinstance(value, list) else [] if value is None else [value]


def check_schema(page, name, root):
    def fail(rule, message):
        return Finding("FAIL", rule, name, message)

    for source in page.schemas:
        try:
            data = json.loads(source)
        except ValueError as error:
            yield fail("S8", f"structured data is not valid JSON: {error}")
            continue
        for node in nodes(data):
            for key in ("image", "screenshot", "logo"):
                for value in as_list(node.get(key)):
                    if isinstance(value, str):
                        target = local_file(root, value)
                        if not urlsplit(value).scheme:
                            yield fail("S10", f"structured data {key} must be a full URL: {value}")
                        elif target and not target.is_file():
                            yield fail("S10", f"structured data {key} does not exist: {value}")
            for rating in ("aggregateRating", "review"):
                for value in as_list(node.get(rating)):
                    score = value.get("ratingValue") if isinstance(value, dict) else None
                    if score is None and isinstance(value, dict) and isinstance(value.get("reviewRating"), dict):
                        score = value["reviewRating"].get("ratingValue")
                    if score is None or not re.search(rf"(?<![\d.]){re.escape(str(score))}(?!\.?\d)", page.visible):
                        yield fail("S9", f"{rating} in structured data is not shown on the page")
            if "SoftwareApplication" not in types(node):
                continue
            offers = [o for o in as_list(node.get("offers")) if isinstance(o, dict)]
            if not node.get("name"):
                yield fail("S8", "SoftwareApplication has no name")
            if not offers:
                yield fail("S8", "SoftwareApplication has no offer")
            for offer in offers:
                price = str(offer.get("price", ""))
                try:
                    paid = float(price) > 0
                except ValueError:
                    yield fail("S8", f"offer price {price!r} is not a number")
                    continue
                if paid and not offer.get("priceCurrency"):
                    yield fail("S8", "offer has no priceCurrency")
                if paid and not re.search(rf"(?<![\d.]){re.escape(price)}(?!\.?\d)", page.visible):
                    yield fail("S9", f"price {price} in structured data is not shown on the page")
            category = node.get("applicationCategory")
            if category and category.rsplit("/", 1)[-1] not in APP_CATEGORIES:
                yield fail("S8", f"{category!r} is not an app category Google lists")


def check_page(page, path, url_paths, root):
    url, name = BASE + path, path

    def fail(rule, message):
        return Finding("FAIL", rule, name, message)

    if len(page.titles) != 1 or not page.titles[0]:
        yield fail("S1", f"needs exactly one title with text; found {len(page.titles)}")
    elif page.titles[0].casefold() in VAGUE_TITLES:
        yield fail("S1", f'title "{page.titles[0]}" is too vague')
    descriptions = page.meta("description")
    if len(descriptions) != 1 or not descriptions[0]:
        yield fail("S2", f"needs exactly one meta description with text; found {len(descriptions)}")
    if not page.noindex:
        if page.canonicals != [url]:
            yield fail("S3", f"needs one canonical link to {url}; found {page.canonicals}")
        if page.outside_head:
            yield fail("S3", "canonical link is outside <head>")
        if any(value != url for value in page.meta("og:url")):
            yield fail("S3", f"og:url differs from {url}")
    if len(page.h1s) != 1 or not page.h1s[0]:
        yield Finding("WARN", "S11", name, f"has {len(page.h1s)} main headings; one makes the title clear")
    for present, image in page.images:
        if "alt" not in present:
            yield fail("S6", f"image has no alt text: {image.get('src')}")
        if not image.get("src"):
            yield fail("S6", "image has no src, so Google can't find it")
    for key in ("og:image", "twitter:image"):
        for value in page.meta(key):
            target = local_file(root, value)
            if not urlsplit(value).scheme:
                yield fail("S10", f"{key} must be a full URL: {value}")
            elif target and not target.is_file():
                yield fail("S10", f"{key} does not exist: {value}")
    for href, text in page.links:
        target = urlsplit(urljoin(url, href))
        if target.scheme in ("http", "https") and not text:
            yield fail("S7", f"link has no text: {href}")
        elif text.casefold().strip(" .→›»") in VAGUE_LINKS:
            yield Finding("WARN", "S12", name, f'link text "{text}" says nothing about {href}')
        if target.scheme not in ("http", "https") or target.hostname not in HOSTS:
            continue
        wanted = target.path
        if wanted.endswith("/index.html"):
            wanted = wanted[:-len("index.html")]
        elif wanted + "/" in url_paths:
            wanted += "/"
        if wanted in url_paths and (target.scheme, target.hostname, target.path) != ("https", "parchmatte.com", wanted):
            yield fail("S7", f"link {href} should be {BASE + wanted}")
    copy = " ".join([page.visible, *page.titles, *descriptions, *page.meta("og:description"), *(i.get("alt", "") for _, i in page.images)])
    hit = HEALTH.search(copy)
    if hit:
        yield fail("S13", f'"{hit.group()}" is a health claim')
    yield from check_schema(page, name, root)


def last_commit(root, path):
    """Return the date a file last changed in git, or None when history can't say."""
    def git(*args):
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, check=True).stdout.strip()
    try:
        if git("rev-parse", "--is-shallow-repository") != "false":
            return None
        stamp = git("log", "-1", "--format=%cs", "--", str(path))
        return date.fromisoformat(stamp) if stamp else None
    except (OSError, ValueError, subprocess.CalledProcessError):
        return None


def check_sitemap(pages, files, root, today):
    def fail(message, rule="S4"):
        return Finding("FAIL", rule, "sitemap.xml", message)

    try:
        entries = ET.parse(root / "sitemap.xml").getroot().findall("s:url", NS)
    except (OSError, ET.ParseError) as error:
        yield fail(f"can't be read: {error}")
        return
    listed = [(e.findtext("s:loc", "", NS).strip(), e.findtext("s:lastmod", "", NS).strip()) for e in entries]
    locations = [loc for loc, _ in listed]
    wanted = {BASE + path for path, page in pages.items() if not page.noindex}
    for loc in sorted({loc for loc in locations if locations.count(loc) > 1}):
        yield fail(f"lists {loc} twice")
    for loc in sorted(set(locations) - wanted):
        yield fail(f"lists {loc}, which is not an indexable page at that address")
    for loc in sorted(wanted - set(locations)):
        yield fail(f"is missing {loc}; add it, or mark the page noindex")
    for loc, stamp in listed:
        if not stamp:
            continue
        try:
            changed = datetime.fromisoformat(stamp.replace("Z", "+00:00")).date()
        except ValueError:
            yield fail(f"lastmod {stamp!r} for {loc} is not a date")
            continue
        if changed > today:
            yield fail(f"lastmod {stamp} for {loc} is in the future")
        path = files.get(urlsplit(loc).path)
        committed = last_commit(root, path) if path else None
        if committed and committed > changed:
            yield Finding("WARN", "S14", "sitemap.xml",
                          f"{loc} changed on {committed} but lastmod says {changed}; update it if the change was significant")


def check_robots(pages, root):
    try:
        lines = (root / "robots.txt").read_text(encoding="utf-8").splitlines()
    except OSError as error:
        yield Finding("FAIL", "S5", "robots.txt", f"can't be read: {error}")
        return
    robots = RobotFileParser()
    robots.parse(lines)
    if BASE + "/sitemap.xml" not in (robots.site_maps() or []):
        yield Finding("FAIL", "S5", "robots.txt", "does not name the sitemap")
    for path in pages:
        if not robots.can_fetch("Googlebot", BASE + path):
            yield Finding("FAIL", "S5", "robots.txt", f"blocks Google from {path}")


def check_unique(pages):
    for rule, what, read in (("S1", "title", lambda p: p.titles), ("S2", "meta description", lambda p: p.meta("description"))):
        seen = {}
        for path, page in pages.items():
            for value in read(page)[:1]:
                if value and value.casefold() in seen:
                    yield Finding("FAIL", rule, path, f"has the same {what} as {seen[value.casefold()]}")
                seen.setdefault(value.casefold(), path)


def check_site(root=ROOT, today=None):
    root = Path(root).resolve()
    files = discover(root)
    pages = {path: Page(file.read_text(encoding="utf-8")) for path, file in files.items()}
    if "/" not in pages:
        return [Finding("FAIL", "S4", "/", "home page not found")]
    found = [f for path, page in pages.items() for f in check_page(page, path, set(pages), root)]
    found += check_unique(pages)
    found += check_sitemap(pages, files, root, today or date.today())
    found += check_robots(pages, root)
    return found


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--site-root", type=Path, default=ROOT)
    parser.add_argument("--strict", action="store_true", help="treat warnings as failures")
    args = parser.parse_args(argv)
    found = check_site(args.site_root)
    for f in sorted(found, key=lambda f: f.level):
        print(f"{f.level} {f.rule} {f.page}: {f.message}")
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::{'error' if f.level == 'FAIL' else 'warning'} title=SEO {f.rule}::{f.page}: {f.message}")
    fails = sum(f.level == "FAIL" for f in found)
    warns = len(found) - fails
    print(f"{len(discover(args.site_root.resolve()))} pages: {fails} failed, {warns} warnings. Rules and sources: docs/seo-rules.md")
    return 1 if fails or (args.strict and warns) else 0


if __name__ == "__main__":
    sys.exit(main())
