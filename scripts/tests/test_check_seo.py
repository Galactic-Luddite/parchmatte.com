"""Break a small copy of a site one way at a time and expect the matching rule."""
from datetime import date
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import check_seo  # noqa: E402

BASE = "https://parchmatte.com"
APP = {
    "@context": "https://schema.org", "@type": "SoftwareApplication", "name": "Parchmatte",
    "image": BASE + "/icon.png", "applicationCategory": "UtilitiesApplication",
    "offers": [{"@type": "Offer", "price": "2.99", "priceCurrency": "USD"}],
}


def page(path, title, body="", head=""):
    return f"""<!doctype html><html lang="en"><head><title>{title}</title>
<meta name="description" content="About {title}">
<link rel="canonical" href="{BASE}{path}">
<meta property="og:url" content="{BASE}{path}">
<meta property="og:image" content="{BASE}/icon.png">
{head}</head><body><h1>{title}</h1>{body}</body></html>"""


def sitemap(*entries):
    rows = "".join(f"<url><loc>{BASE}{path}</loc><lastmod>{stamp}</lastmod></url>" for path, stamp in entries)
    return f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{rows}</urlset>'


class SEORuleTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "icon.png").write_bytes(b"png")
        self.write("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {BASE}/sitemap.xml\n")
        self.write("sitemap.xml", sitemap(("/", "2026-01-02"), ("/guide/", "2026-01-02")))
        self.home()
        self.guide()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def home(self, schema=APP, body="", head=""):
        data = schema if isinstance(schema, str) else json.dumps(schema)
        self.write("index.html", page("/", "Paper texture", '<p>US $2.99.</p><a href="/guide/">One window</a>' + body,
                                      f'<script type="application/ld+json">{data}</script>' + head))

    def guide(self, body="", head="", title="Paper one window", swap=None):
        text = page("/guide/", title, body, head)
        self.write("guide/index.html", text.replace(*swap) if swap else text)

    def rules(self):
        return {(f.level, f.rule) for f in check_seo.check_site(self.root, date(2026, 6, 1))}

    def assertOnly(self, *expected):
        self.assertEqual(self.rules(), set(expected))

    def test_public_site_has_no_failures(self):
        self.assertEqual([f for f in check_seo.check_site() if f.level == "FAIL"], [])

    def test_small_site_is_clean(self):
        self.assertOnly()

    def test_titles_and_descriptions(self):
        description = '<meta name="description" content="About Paper one window">'
        for swap, rule in ((("<title>Paper one window</title>", ""), "S1"),
                           (("<title>Paper one window</title>", "<title> </title>"), "S1"),
                           (("<title>Paper one window</title>", "<title>Home</title>"), "S1"),
                           (("<title>Paper one window</title>", "<title>Paper texture</title>"), "S1"),
                           ((description, ""), "S2"), ((description, description * 2), "S2"),
                           (("About Paper one window", "About Paper texture"), "S2")):
            with self.subTest(swap=swap):
                self.guide(swap=swap)
                self.assertOnly(("FAIL", rule))

    def test_svg_title_is_not_a_page_title(self):
        self.guide("<svg><title>Icon</title></svg>")
        self.assertOnly()

    def test_canonical(self):
        link = f'<link rel="canonical" href="{BASE}/guide/">'
        for swap in ((link, ""), (link, link * 2), (link, link.replace(BASE, "")), (link, link.replace("https", "http")),
                     (f'og:url" content="{BASE}/guide/', f'og:url" content="{BASE}/')):
            with self.subTest(swap=swap):
                self.guide(swap=swap)
                self.assertOnly(("FAIL", "S3"))
        self.guide(link, swap=(link, "", 1))
        self.assertOnly(("FAIL", "S3"))

    def test_sitemap(self):
        for entries in ((("/", "2026-01-02"),),
                        (("/", "2026-01-02"), ("/guide/", "2026-01-02"), ("/gone/", "2026-01-02")),
                        (("/", "2026-01-02"), ("/", "2026-01-02"), ("/guide/", "2026-01-02")),
                        (("/", "2026-01-02"), ("/guide/", "2026-06-02")),
                        (("/", "2026-01-02"), ("/guide/", "last week"))):
            with self.subTest(entries=entries):
                self.write("sitemap.xml", sitemap(*entries))
                self.assertOnly(("FAIL", "S4"))

    def test_noindex_page_leaves_the_sitemap(self):
        self.guide(head='<meta name="robots" content="noindex, follow">')
        self.assertOnly(("FAIL", "S4"))
        self.write("sitemap.xml", sitemap(("/", "2026-01-02")))
        self.assertOnly()

    def test_new_page_is_found_without_a_list(self):
        self.write("new/index.html", page("/new/", "New thing"))
        self.assertOnly(("FAIL", "S4"))

    def test_robots(self):
        self.write("robots.txt", f"User-agent: *\nDisallow: /guide/\nSitemap: {BASE}/sitemap.xml\n")
        self.assertOnly(("FAIL", "S5"))
        self.write("robots.txt", "User-agent: *\nAllow: /\n")
        self.assertOnly(("FAIL", "S5"))

    def test_images_and_links(self):
        for body, expected in (('<img src="/icon.png">', ("FAIL", "S6")), ('<img alt="Paper">', ("FAIL", "S6")),
                               ('<img src="/icon.png" alt="">', None),
                               ('<a href="/"><img src="/icon.png" alt=""></a>', ("FAIL", "S7")),
                               ('<a href="/"><img src="/icon.png" alt="Parchmatte home"></a>', None),
                               ('<a href="/" aria-label="Parchmatte home"></a>', None),
                               ('<a href="/index.html">Paper texture</a>', ("FAIL", "S7")),
                               ('<a href="/guide">Paper one window</a>', ("FAIL", "S7")),
                               ('<a href="http://www.parchmatte.com/">Paper texture</a>', ("FAIL", "S7")),
                               ('<a href="/#light">Page Light</a><a href="mailto:a@example.com">Email</a>', None),
                               ('<a href="/">Learn more</a>', ("WARN", "S12"))):
            with self.subTest(body=body):
                self.guide(body)
                self.assertOnly(*[expected] if expected else [])

    def test_structured_data(self):
        def app(**changes):
            return {k: v for k, v in {**APP, **changes}.items() if v is not None}
        offer = APP["offers"][0]
        for schema, rule in (("{not json", "S8"), (app(name=None), "S8"), (app(offers=None), "S8"),
                             (app(offers=[{**offer, "price": "cheap"}]), "S8"),
                             (app(applicationCategory="PaperApplication"), "S8"),
                             (app(applicationCategory=["UtilitiesApplication", "PaperApplication"]), "S8"),
                             (app(offers=[{**offer, "price": "4.99"}]), "S9"),
                             (app(aggregateRating={"ratingValue": "4.8", "ratingCount": 12}), "S9"),
                             (app(image="/icon.png"), "S10"), (app(screenshot=BASE + "/gone.png"), "S10")):
            with self.subTest(schema=schema):
                self.home(schema)
                self.assertOnly(("FAIL", rule))
        self.home(app(offers=[{**offer, "priceCurrency": ""}]))
        self.assertOnly(("WARN", "S8"))
        self.home(app(applicationCategory=["UtilitiesApplication"]))
        self.assertOnly()
        self.home(app(aggregateRating={"ratingValue": "4.8", "ratingCount": 12}), "<p>Rated 4.8 of 5.</p>")
        self.assertOnly()

    def test_share_images_headings_and_health_claims(self):
        self.guide(swap=(BASE + "/icon.png", BASE + "/gone.png"))
        self.assertOnly(("FAIL", "S10"))
        self.guide("<h1>Another</h1>")
        self.assertOnly(("WARN", "S11"))
        for body in ("<p>Reduces eye strain.</p>", '<img src="/icon.png" alt="Less blue light">'):
            self.guide(body)
            self.assertOnly(("FAIL", "S13"))

    def test_lastmod_older_than_the_last_commit(self):
        def git(*args):
            subprocess.run(["git", "-C", str(self.root), "-c", "user.name=t", "-c", "user.email=t@example.com",
                            "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)
        git("init", "-q")
        git("add", "-A")
        git("commit", "-q", "-m", "x")
        self.assertOnly(("WARN", "S14"))

    def test_rules_page_lists_exactly_the_rules_in_the_code(self):
        code = set(re.findall(r'"(S\d+)"', (ROOT / "scripts/check_seo.py").read_text(encoding="utf-8")))
        rules = (ROOT / "docs/seo-rules.md").read_text(encoding="utf-8")
        self.assertEqual(code, set(re.findall(r"^\| (S\d+) \|", rules, re.M)))


if __name__ == "__main__":
    unittest.main()
