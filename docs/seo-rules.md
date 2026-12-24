# Search rules for the website

`scripts/check_seo.py` checks every public page, and CI runs it on each pull request:

```sh
python3 scripts/check_seo.py
```

It finds pages by itself, so a new page is covered without being added to a list. **FAIL** has published Google guidance or a project rule behind it and blocks the build. **WARN** is advice. Most fails are things Google recommends and we choose to require. They are not conditions for being indexed, and a pass does not mean a page will rank.

Sources were read on December 24, 2026. Every new rule needs one here.

## Fails

| Rule | What it checks | Source |
|---|---|---|
| S1 | One title per page, with text, not vague and not repeated on another page | Google recommends it in [title links][title]; blocking on it is our own rule |
| S2 | One meta description per page, not repeated on another page | Google recommends it in [snippets][snippet]; blocking on it is our own rule |
| S3 | One canonical link in the head, the page's own full https address, matching `og:url` | Google recommends it in [canonical URLs][canonical] but doesn't require it; blocking on it and matching `og:url` are our own rules |
| S4 | The sitemap lists every indexable page once and nothing else, with real dates that aren't in the future | [Sitemaps][sitemap]; listing every page is our own rule |
| S5 | `robots.txt` names the sitemap and lets Google reach every page | One of the ways [Google][sitemap] accepts a sitemap; requiring both is our own rule |
| S6 | Every image has a source and an `alt` attribute. Empty `alt` is allowed for decoration | Google recommends it in [images][images]; blocking on it is our own rule |
| S7 | Links have text and use the canonical address of our own pages | [Links][links], [canonical URLs][canonical] |
| S8 | Structured data is valid, and the app has a name, a numeric price and a category Google lists. A paid app with no currency is only a warning | [Software app][app] |
| S9 | A price or rating in structured data is also shown on the page. This stops invented ratings | [Structured data policies][policies] |
| S10 | Share images and structured data images are full addresses, and our own exist | [Structured data policies][policies] for structured data; share images are our own rule |
| S13 | No health claims, such as eye strain or blue light | Our own rule, matching the App Store listing |

## Warnings

| Rule | What it checks | Why |
|---|---|---|
| S11 | More or less than one main heading | [Google][title] suggests making the main title clear. It doesn't require one `h1` |
| S12 | Link text such as "read more" or "click here" | [Links][links] calls these too generic |
| S14 | A page changed in git after its sitemap date | [Google][sitemap] wants the date of the last significant update. Small edits don't count, so this is your call |

## Left out on purpose

- **Title and description length.** Google says there is [no limit on titles][title] or [descriptions][snippet]; it shortens them to fit the screen.
- **Star ratings in Google.** The home page has no rating in its structured data, and [Google requires a rating or review][app] for that kind of result. Add one only when it is real and shown on the page.
- **Rankings and traffic.** The weekly report covers those.

[title]: https://developers.google.com/search/docs/appearance/title-link
[snippet]: https://developers.google.com/search/docs/appearance/snippet
[canonical]: https://developers.google.com/search/docs/crawling-indexing/consolidate-duplicate-urls
[sitemap]: https://developers.google.com/search/docs/crawling-indexing/sitemaps/build-sitemap
[images]: https://developers.google.com/search/docs/appearance/google-images
[links]: https://developers.google.com/search/docs/crawling-indexing/links-crawlable
[app]: https://developers.google.com/search/docs/appearance/structured-data/software-app
[policies]: https://developers.google.com/search/docs/appearance/structured-data/sd-policies
