"""Build static product pages from approved entries in a separate directory."""
import json
import re
import shutil
import sys
from html import escape
from pathlib import Path
from urllib.parse import quote, urlsplit

HOST = "https://www.altit.dev"
LABELS = {"waitlist": "Join the waitlist", "beta": "Try the beta", "live": "Open product"}
STYLE = """
*{box-sizing:border-box}html{color-scheme:dark;--bg:#111;--fg:#f5f5f5;--line:#383838;--muted:#b3b3b3}
html[data-theme=light]{color-scheme:light;--bg:#f5f5f5;--fg:#111;--line:#ccc;--muted:#555}
html[data-theme=extreme]{--bg:black;--line:#333}
body{margin:auto;width:min(1120px,90%);font:100%/1.55 "IBM Plex Sans",Arial,sans-serif;background:var(--bg);color:var(--fg);overflow-wrap:anywhere}
nav,footer,.actions{display:flex;gap:20px;align-items:center;flex-wrap:wrap}
nav,footer{justify-content:space-between;padding:22px 0;border-bottom:1px solid var(--line)}
footer{border-top:1px solid var(--line);border-bottom:0}
a{color:inherit;text-underline-offset:.28em}a:focus-visible{outline:2px solid;outline-offset:5px}
.brand{font-size:22px;font-weight:600;letter-spacing:.19em;text-decoration:none}
main{padding:clamp(48px,9vw,116px) 0;display:grid;align-items:center;grid-template-columns:repeat(2,minmax(0,1fr));gap:7%}
h1{font-size:clamp(2.75rem,6vw,5.5rem);letter-spacing:-.055em;line-height:1.02;margin:20px 0}
p{font-size:1.2rem;color:var(--muted);max-width:42ch;margin:0 0 32px}
small,footer{font:500 12px/1.6 "IBM Plex Mono",monospace;letter-spacing:.04em;color:var(--muted)}
.primary{background:var(--fg);color:var(--bg);padding:14px 22px;text-decoration:none;font-weight:600}
img{display:block;width:100%;border:1px solid var(--line)}
@media(max-width:760px){main{grid-template-columns:minmax(0,1fr);gap:42px}p{font-size:1.07rem}}
"""

def build(site, registry, out):
    items = json.loads(registry.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise ValueError("Expected a product list")
    if (site/"products").exists() or 'class="services-coming-soon"' not in (site/"index.html").read_text(encoding="utf8"):
        raise ValueError("Use a clean site template without previously generated listings")
    out.mkdir(exist_ok=False)
    for name in ("CNAME","robots.txt","icon.svg","preview.png","index.html","sitemap.xml"):
        shutil.copyfile(site/name, out/name)
    cards, urls = [], []
    for entry in items:
        if entry.get("approved") is not True:
            continue
        slug = entry["slug"]
        if not re.fullmatch("[a-z0-9]+(-[a-z0-9]+)*",slug):
            raise ValueError("Invalid slug")
        status = entry["availability"]
        label = LABELS[status]
        action = urlsplit(entry["action"])
        email = entry["support"]
        if action.scheme != "https" or not action.hostname or action.username or any(c.isspace() for c in entry["action"]):
            raise ValueError("Expected an HTTPS product URL")
        if not re.fullmatch(r"[A-Za-z0-9._+-]+@[A-Za-z0-9.-]+[.][A-Za-z]{2,}",email):
            raise ValueError("Invalid support address")
        fields = ["name","audience","benefit","action","alt"]
        if not all(isinstance(entry[k],str) and entry[k].strip() for k in fields):
            raise ValueError("Incomplete entry")
        name,audience,benefit,link,alt = (escape(entry[k]) for k in fields)
        route = f"/products/{slug}/"
        target = out/"products"/slug
        target.mkdir(parents=True)
        for key in ["screenshot","social"]:
            asset=(registry.parent/entry[key]).resolve()
            if not asset.is_relative_to(registry.parent.resolve()) or asset.suffix.lower()!=".png":
                raise ValueError("Expected a local PNG")
            if not asset.read_bytes().startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("Invalid PNG")
            shutil.copyfile(asset,target/(key+".png"))
        help_link = "mailto:"+email+"?subject="+quote(entry["name"]+" support",safe="")
        page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} | Altit</title><meta name="description" content="{benefit}">
<link rel="icon" href="/icon.svg"><link rel="canonical" href="{HOST}{route}">
<meta property="og:type" content="website"><meta property="og:title" content="{name} | Altit">
<meta property="og:url" content="{HOST}{route}"><meta property="og:description" content="{benefit}">
<meta property="og:image" content="{HOST}{route}social.png"><meta name="twitter:card" content="summary_large_image">
<style>{STYLE}</style><script>try{{document.documentElement.dataset.theme=JSON.parse(localStorage.getItem('altit-theme'))||'dark'}}catch{{}}</script></head>
<body><nav><a class="brand" href="/">ALTIT</a><a href="/#products">All products</a></nav>
<main><div><small>{status.upper()} / {audience}</small><h1>{name}</h1><p>{benefit}</p>
<div class="actions"><a class="primary" href="{link}">{label} ↗</a><a href="{help_link}">Get support</a></div></div>
<img src="screenshot.png" alt="{alt}"></main><footer>ALTIT<a href="/#privacy">Privacy</a></footer></body></html>"""
        (target/"index.html").write_text(page,encoding="utf-8")
        cards.append(f'<article class="services-coming-soon"><div class="services-coming-top mono">{status.upper()} / {audience}</div><div class="services-coming-main"><div class="services-coming-copy"><h3><a href="{route}">{name} ↗</a></h3><p>{benefit}</p></div></div></article>')
        urls.append(f"<url><loc>{HOST}{route}</loc></url>")
    if not cards:
        return
    home=(out/"index.html").read_text(encoding="utf-8")
    start=home.index('<p class="section-intro">',home.index('id="products"'))
    end=home.index('<form id="waitlist"',start)
    home=home[:start]+'<p class="section-intro">Explore our tools and get product support.</p></div></div>'+''.join(cards)+home[end:]
    home=home.replace('Get an email when our first tool launches','Get an email when we launch new tools')
    (out/"index.html").write_text(home,encoding="utf-8")
    xml=(out/"sitemap.xml").read_text(encoding="utf-8")
    (out/"sitemap.xml").write_text(xml.replace("</urlset>","".join(urls)+"</urlset>"),encoding="utf-8")

if __name__=="__main__":
    build(*(Path(arg).resolve() for arg in sys.argv[1:]))
