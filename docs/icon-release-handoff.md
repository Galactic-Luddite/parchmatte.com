# Parchmatte 1.3.2 icon

The homepage uses A3 Teal from the compiled macOS app, build 34. The
[icon receipt](site-icons.json) records the approved document fingerprint,
export sizes and SHA-256 hashes before and after PNG metadata removal.

The homepage header displays the 96-pixel export at 44 CSS pixels on
desktop and 32 on narrow screens. The 1024-pixel image remains available
for structured data and touch icons. The browser icon URLs are unchanged.
The social preview uses the same teal icon. The [screenshots](homepage-media.md)
retain their original capture builds.

To reproduce the assets, run the app's `scripts/render_bundle_icon.py`
with `--isolate-cache` and each size in the receipt. Run this site's
`scripts/strip_png_metadata.py` on each export. Verify with
`python3 -m unittest discover -s scripts/tests` and
`python3 scripts/verify_site.py`.
