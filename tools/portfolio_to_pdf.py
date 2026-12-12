#!/usr/bin/env python3
"""
Convert the portfolio website into a single PDF (for job applications that
ask for a portfolio file instead of a link).

It downloads the home page and every category page linked from the "Selected
Work" list, pulls out the bio, project cards (title, description, tags, images,
captions) and skills, and prints them as a clean multi-page PDF.

Setup (once):
    pip install requests beautifulsoup4 pillow playwright
    playwright install chromium

Usage:
    python tools/portfolio_to_pdf.py
    python tools/portfolio_to_pdf.py --url https://harrysone12345.github.io/Portfolio/ --out Harrison_Tracy_Portfolio.pdf
    python tools/portfolio_to_pdf.py --url http://localhost:8000/        # a local copy (python -m http.server)

It reads whatever is currently live, so edit the site, push, wait for GitHub
Pages to update, then rerun.
"""
import argparse
import html
import io
import sys
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from PIL import Image

DEFAULT_URL = "https://harrysone12345.github.io/Portfolio/"
PAGE_W_IN = 6.9          # usable image width per row, inches
MAX_PER_ROW = 3          # images per row
ROW_MAX_H = 2.0          # tallest a normal row may be, inches
TALL_MAX_H = 4.2         # tallest a row holding a portrait image may be

CSS = """
@page{size:Letter;margin:.45in .6in .55in}
*{box-sizing:border-box}
body{margin:0;font-family:Inter,'Helvetica Neue',Arial,sans-serif;color:#1B1E22;font-size:9pt;line-height:1.4}
a{color:#C8431A;text-decoration:none}
.cover{page-break-after:always}
.eyebrow,.num,.tag,.dl,.cap,.cfoot,.contact,.facts b,.skgrid b,.end{font-family:Menlo,Consolas,'DejaVu Sans Mono',monospace}
.eyebrow{font-weight:600;font-size:8pt;letter-spacing:.12em;text-transform:uppercase;color:#C8431A;margin-bottom:.2in}
.hero{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:1.5px solid #1B1E22;padding-bottom:.2in}
h1{font-size:54pt;line-height:.95;margin:0 0 .15in;font-weight:700;letter-spacing:-.02em}
.facts{font-size:8.5pt;color:#565B60}.facts div{margin:2pt 0}
.facts b{display:inline-block;width:.8in;font-weight:600;font-size:7pt;text-transform:uppercase;letter-spacing:.1em;color:#1B1E22}
.head{width:2.1in;height:2.1in;object-fit:cover;border:1px solid #A9AEA5}
.bio{margin-top:.25in}.bio p{margin:0 0 7pt;font-size:10pt;line-height:1.5}
.contact{margin-top:.1in;font-size:8.5pt}
h2.sel{font-size:13pt;margin:.3in 0 .1in;border-top:1px solid #C8CCC4;padding-top:.15in}
.toc div{padding:6pt 0;border-bottom:1px solid #C8CCC4;font-weight:600;font-size:10.5pt}
.toc b{color:#C8431A;font-size:8.5pt;margin-right:8pt}
.toc span{display:block;font-weight:400;color:#565B60;font-size:8.5pt;margin-left:22pt}
.cat h2{font-size:20pt;margin:.1in 0 4pt;border-bottom:1.5px solid #1B1E22;padding-bottom:6pt}
.intro{color:#565B60;margin:0 0 .15in;font-size:9.5pt}
.keep{break-inside:avoid;page-break-inside:avoid}
.card{break-inside:avoid;page-break-inside:avoid;border:1px solid #C8CCC4;padding:.12in .2in;margin-bottom:.12in}
.num{font-weight:600;font-size:7.5pt;letter-spacing:.1em;color:#C8431A;text-transform:uppercase}
.card h3{font-size:13pt;margin:3pt 0 6pt;line-height:1.2}
.desc{margin:0 0 5pt}.cite{font-size:8pt;color:#4A5568;margin:2pt 0 5pt}
.tag{display:inline-block;border:1px solid #A9AEA5;padding:1pt 5pt;margin:0 4pt 3pt 0;font-size:7pt;text-transform:uppercase;letter-spacing:.05em}
.tags{margin:5pt 0}.links{margin:2pt 0 5pt}
.dl{font-size:8pt;margin-right:12pt;border-bottom:1px solid #C8431A}
.gal{display:flex;gap:.08in;margin-top:7pt;align-items:center;justify-content:center}
.gal img{width:auto;object-fit:contain;border:1px solid #E7E8E1;flex:0 0 auto}
.cap{font-size:7pt;color:#565B60;text-transform:uppercase;margin:4pt 0 0}
.cfoot{display:flex;justify-content:space-between;margin-top:7pt;padding-top:4pt;border-top:1px solid #E7E8E1;font-size:7pt;text-transform:uppercase;color:#565B60}
.skills{break-inside:avoid}
.skills h2{font-size:14pt;margin:.15in 0 0;border-bottom:1.5px solid #1B1E22;padding-bottom:5pt}
.skgrid{display:grid;grid-template-columns:repeat(4,1fr);gap:.2in;margin-top:.15in;line-height:1.7}
.skgrid b{display:block;font-weight:600;font-size:7.5pt;color:#C8431A;text-transform:uppercase;margin-bottom:3pt}
.end{margin-top:.4in;font-size:8.5pt;color:#565B60}
"""

session = requests.Session()


def get(url):
    r = session.get(url, timeout=30)
    r.raise_for_status()
    return r


def soup_of(url):
    return BeautifulSoup(get(url).content.decode("utf-8", errors="replace"), "html.parser")


def inner(el):
    return "".join(str(c) for c in el.contents).strip()


def text(el):
    return el.get_text(" ", strip=True) if el else ""


def image_aspect(url, cache={}):
    if url not in cache:
        try:
            w, h = Image.open(io.BytesIO(get(url).content)).size
            cache[url] = w / h
        except Exception:
            cache[url] = 1.5
    return cache[url]


def gallery(urls):
    """Lay images out in rows of up to MAX_PER_ROW, sized to fit the page width."""
    items = [(u, image_aspect(u)) for u in urls]
    rows, cur = [], []
    for it in items:
        tall = it[1] < 0.8
        if tall:
            if cur:
                rows.append(cur)
                cur = []
            rows.append([it])
            continue
        cur.append(it)
        if len(cur) == MAX_PER_ROW:
            rows.append(cur)
            cur = []
    if cur:
        rows.append(cur)
    out = ""
    for row in rows:
        maxh = TALL_MAX_H if any(a < 0.8 for _, a in row) else ROW_MAX_H
        h = min(maxh, (PAGE_W_IN - 0.08 * (len(row) - 1)) / sum(a for _, a in row))
        out += '<div class="gal">' + "".join(
            f'<img src="{u}" style="height:{h:.2f}in">' for u, _ in row) + "</div>"
    return out


def card_html(c, base):
    num = text(c.select_one(".project-num"))
    title = text(c.select_one(".project-title"))
    descs = "".join(f'<p class="desc">{inner(p)}</p>' for p in c.select(".project-desc"))
    cite = c.select_one(".project-citation")
    cite = f'<p class="cite">{inner(cite)}</p>' if cite else ""
    tags = "".join(f'<span class="tag">{text(t)}</span>' for t in c.select(".tool-tag"))
    links = "".join(
        f'<a class="dl" href="{urljoin(base, a["href"])}">{html.escape(text(a).replace("↓", "").strip())} &rarr;</a>'
        for a in c.select("a.doc-link"))
    urls = [urljoin(base, i["src"]) for i in c.select("img") if i.get("src")]
    caps = [text(p) for p in c.select(".media-caption")]
    gal = gallery(urls) if urls else ""
    if gal and caps:
        gal += '<p class="cap">' + " &nbsp;|&nbsp; ".join(html.escape(x) for x in caps) + "</p>"
    tb = [text(s) for s in c.select(".title-block span")]
    foot = f'<div class="cfoot"><span>{tb[0]}</span><span>{tb[1] if len(tb) > 1 else ""}</span></div>' if tb else ""
    return (f'<article class="card"><div class="num">{num}</div><h3>{title}</h3>{descs}{cite}'
            f'<div class="tags">{tags}</div>{("<div class=links>" + links + "</div>") if links else ""}{gal}{foot}</article>')


def build_html(base):
    home = soup_of(base)
    name_parts = text(home.select_one("h1")).split()
    first = name_parts[0] if name_parts else ""
    last = " ".join(name_parts[1:])
    eyebrow = text(home.select_one(".hero-copy .mono-label"))
    bio = "".join(f"<p>{inner(p)}</p>" for p in home.select(".hero-sub"))
    portrait = home.select_one(".hero-portrait img")
    portrait_src = urljoin(base, portrait["src"]) if portrait else ""
    facts = ""
    for row in home.select(".spec-strip > span"):
        v = row.select_one("b")
        if v:
            label = row.get_text(" ", strip=True).replace(v.get_text(" ", strip=True), "").strip()
            facts += f"<div><b>{label}</b>{v.get_text(' ', strip=True)}</div>"
    email = home.select_one('a[href^="mailto:"]')
    email_html = f'<a href="{email["href"]}">{email["href"][7:]}</a> &nbsp;&bull;&nbsp; ' if email else ""

    toc, secs = "", ""
    for li in home.select("ol.toc li"):
        a = li.select_one("a")
        toc += (f'<div><b>{text(li.select_one(".toc-num"))}</b>{text(li.select_one(".toc-title"))}'
                f'<span>{text(li.select_one(".toc-desc"))}</span></div>')
        url = urljoin(base, a["href"])
        page = soup_of(url)
        cat_title = text(page.select_one("main h1, h1")) or text(li.select_one(".toc-title"))
        intro = ""
        p_intro = page.select_one(".page-intro")
        intro = inner(p_intro) if p_intro else ""
        cards = [card_html(c, url) for c in page.select("article.project-card")]
        if cards:
            secs += (f'<section class="cat"><div class="keep"><h2>{cat_title}</h2>'
                     f'<p class="intro">{intro}</p>{cards[0]}</div>{"".join(cards[1:])}</section>')

    skills = ""
    for cat in home.select(".skills-cat"):
        items = "<br>".join(text(s) for s in cat.select(".skill-chip"))
        skills += f"<div><b>{text(cat.select_one('h3'))}</b>{items}</div>"

    return f"""<!doctype html><html><head><meta charset="utf-8"><title>{first} {last} - Portfolio</title>
<style>{CSS}</style></head><body>
<section class="cover">
 <div class="eyebrow">{eyebrow}</div>
 <div class="hero"><div><h1>{first}<br>{last}</h1><div class="facts">{facts}</div></div>
 {f'<img class="head" src="{portrait_src}">' if portrait_src else ''}</div>
 <div class="bio">{bio}</div>
 <div class="contact">{email_html}<a href="{base}">{base}</a></div>
 <h2 class="sel">Selected Work</h2><div class="toc">{toc}</div>
</section>
{secs}
<section class="skills"><h2>Skills &amp; Tools</h2><div class="skgrid">{skills}</div>
<p class="end">{email_html}{base}</p></section>
</body></html>""", f"{first} {last}".strip()


def main():
    ap = argparse.ArgumentParser(description="Convert the portfolio website into a PDF.")
    ap.add_argument("--url", default=DEFAULT_URL, help="site root (default: %(default)s)")
    ap.add_argument("--out", default="Portfolio.pdf", help="output PDF path (default: %(default)s)")
    ap.add_argument("--keep-html", action="store_true", help="also save the intermediate HTML next to the PDF")
    args = ap.parse_args()
    base = args.url if args.url.endswith("/") else args.url + "/"

    try:
        doc, who = build_html(base)
    except requests.RequestException as e:
        sys.exit(f"Could not download the site ({e}). Check --url and your connection.")

    if args.keep_html:
        with open(args.out.rsplit(".", 1)[0] + ".html", "w", encoding="utf-8") as f:
            f.write(doc)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sys.exit("Playwright is missing. Run: pip install playwright && playwright install chromium")

    footer = ('<div style="width:100%;font-size:7px;font-family:monospace;color:#777;padding:0 .6in;'
              f'display:flex;justify-content:space-between"><span>{html.escape(who)} &mdash; Portfolio</span>'
              '<span><span class="pageNumber"></span> / <span class="totalPages"></span></span></div>')
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(doc, wait_until="networkidle")
        page.pdf(path=args.out, format="Letter", print_background=True, prefer_css_page_size=True,
                 display_header_footer=True, header_template="<span></span>", footer_template=footer)
        browser.close()
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
