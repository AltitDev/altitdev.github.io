"""Altit static site checks. Run outside the site repository."""
import argparse, json, re, subprocess, sys
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote
from xml.etree import ElementTree as ET
from lxml import html

parser = argparse.ArgumentParser()
parser.add_argument("site", type=Path)
args=parser.parse_args()
root=args.site.resolve()
origin="https://www.altit.dev/"
def check(ok, why):
    if not ok:
        sys.exit("FAIL: "+why)

def asset(url):
    u=urlsplit(url)
    p=(root / unquote(u.path).lstrip("/")).resolve()
    check(p.is_relative_to(root), "path outside site")
    if p.is_dir():
        p=p/"index.html"
    check(p.is_file() and p.resolve().is_relative_to(root), "missing internal path "+u.path[:120])
    return p

def js(body, module=False):
    cmd=["node","--check"]
    if module:
        cmd.append("--input-type=module")
    check(subprocess.run(cmd,input=body,text=True,capture_output=True).returncode==0,"JavaScript syntax")

check((root/"CNAME").read_text().strip()=="www.altit.dev","CNAME")
check("Sitemap: "+origin+"sitemap.xml" in (root/"robots.txt").read_text(),"robots sitemap")
ET.parse(root/"icon.svg")
sitemap=ET.parse(root/"sitemap.xml")
locations=[l.text for l in sitemap.findall(".//{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]
check(origin in locations and len(locations)==len(set(locations)),"missing or duplicate sitemap entry")
for loc in locations:
    check(loc.startswith(origin),"wrong sitemap domain")
    asset(loc)
secret=re.compile(r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY|sb_secret_[\w-]{12,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[A-Z0-9]{16}|postgres(?:ql)?://[^/\s]+:[^/\s]+@")
pages={}
for p in root.rglob("*"):
    if ".git" in p.relative_to(root).parts:
        continue
    check(not p.is_symlink(),"symlink")
    if not p.is_file():
        continue
    check(not p.name.startswith(".env") and p.suffix.lower() not in {".pem",".p12",".key",".pgp",".dump",".asc"},"sensitive file")
    body=p.read_bytes().decode("utf-8","ignore")
    check(not secret.search(body),"possible credential in "+p.name)
    if p.suffix in {".js",".mjs"}:
        js(body,p.suffix==".mjs")
    if p.suffix!=".html":
        continue
    reader=html.HTMLParser(encoding="utf-8",collect_ids=False)
    doc=html.document_fromstring(p.read_bytes(),parser=reader)
    # Older libxml2 versions report valid HTML5 elements as unknown.
    problems=[e for e in reader.error_log if e.type_name not in {"HTML_UNKNOWN_TAG","DTD_ID_REDEFINED"}]
    if problems:
        sys.exit(f"FAIL: {p.name} line {problems[0].line} {problems[0].type_name}")
    check(doc.get("lang") and doc.xpath("//title/text()") and doc.xpath("//main//h1"),"HTML structure "+p.name)
    ids=doc.xpath("//*[@id]/@id")
    check(len(ids)==len(set(ids)),"duplicate ID in "+p.name)
    for s in doc.xpath("//script[not(@src)]"):
        kind=s.get("type","")
        if kind in {"application/json","application/ld+json"}:
            json.loads(s.text or "")
        elif kind in {"","text/javascript","module","application/javascript"}:
            js(s.text or "",kind=="module")
    pages[p]=doc
home=pages[root/"index.html"]
check(home.xpath('//link[@rel="canonical"]/@href')==[origin],"canonical homepage")
for path,doc in pages.items():
    current=urljoin(origin,path.relative_to(root).as_posix())
    for ref in doc.xpath('//@href | //@src | //@action | //meta[@property="og:image"]/@content'):
        u=urlsplit(urljoin(current,ref))
        check(u.scheme not in {"javascript","file"},"unsafe link scheme")
        if u.hostname not in {"www.altit.dev","altit.dev"}:
            continue
        target=asset(u.geturl())
        if u.fragment and target in pages:
            check(unquote(u.fragment) in pages[target].xpath("//*[@id]/@id"),"missing fragment #"+u.fragment[:80])
print("PASS: structure, JS, JSON, links, crawler files, domain and common credential patterns")
