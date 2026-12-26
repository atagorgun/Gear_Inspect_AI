"""Turns docs/kilavuz/KULLANIM_KILAVUZU.md into the PDF next to it.

Documentation tool only; the program and its tests do not need it. It needs the "markdown" package and
Chromium with Playwright for Node on the writer's computer:

    python tools/build_guide.py
"""

from __future__ import annotations

import json
import re
import subprocess
import tempfile
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "kilavuz" / "KULLANIM_KILAVUZU.md"
PDF = GUIDE.with_name("GearInspect_Kullanim_Kilavuzu.pdf")
LOGO = ROOT / "src" / "gearinspect" / "ui" / "brand_assets" / "baykar_logo.svg"
CSS = """
@page { size: A4; margin: 18mm 17mm 18mm 17mm }
body { font: 10.5pt/1.5 "Liberation Sans", Arial, sans-serif; color: #1c2733 }
.cover { height: 245mm; display: flex; flex-direction: column; justify-content: center; page-break-after: always }
.cover img { width: 62mm; background: #0b1f3a; padding: 7mm 9mm; border-radius: 2mm; margin-bottom: 14mm }
.cover h1 { font-size: 30pt; line-height: 1.15; margin: 0 0 4mm; color: #0b1f3a; border: 0 }
.cover p { font-size: 12pt; color: #55636f; margin: 0 }
h2 { font-size: 16pt; color: #0b1f3a; border-bottom: .6mm solid #c8102e; padding-bottom: 1.5mm; margin: 9mm 0 4mm;
     break-after: avoid }
h2.new { page-break-before: always; margin-top: 0 }
h3 { font-size: 12.5pt; color: #0b1f3a; margin: 6mm 0 2mm; break-after: avoid }
p, li { orphans: 3; widows: 3 }
li { margin: 1mm 0 }
figure { margin: 4mm 0; break-inside: avoid; text-align: center }
figure img[src$='duzeltme.png'] { max-height: 55mm !important }
figure img { max-width: 100%; max-height: 105mm; border: .2mm solid #c9d2db }
figcaption { font-size: 9pt; color: #55636f; margin-top: 1.5mm }
table { border-collapse: collapse; width: 100%; margin: 3mm 0; font-size: 9.5pt }
tr, table { break-inside: avoid }
th { background: #0b1f3a; color: #fff; text-align: left }
th, td { padding: 1.6mm 2.4mm; border: .2mm solid #c9d2db; vertical-align: top }
blockquote { margin: 4mm 0; padding: 2mm 4mm; background: #fff6e5; border-left: 1mm solid #d08a1d; break-inside: avoid }
blockquote p { margin: 0 }
code { font: 9pt "DejaVu Sans Mono", Consolas, monospace; background: #eef2f6; padding: 0 1mm; overflow-wrap: anywhere }
pre { background: #eef2f6; padding: 3mm; break-inside: avoid } pre code { padding: 0 }
a { color: #1257b8; text-decoration: none }
"""


def html() -> str:
    text = GUIDE.read_text(encoding="utf-8")
    title, rest = text.split("\n", 1)
    version, rest = rest.strip().split("\n", 1)
    body = markdown.markdown(rest, extensions=["tables", "fenced_code", "sane_lists"])
    body = re.sub(r'<p><img alt="([^"]*)" src="([^"]*)" /></p>',
                  lambda m: f'<figure><img src="{(GUIDE.parent / m[2]).as_uri()}"><figcaption>{m[1]}</figcaption></figure>',
                  body)
    number = iter(range(1, 100))
    contents, chapters = body.split("</ol>", 1)
    contents = re.sub(r"<li>(.*?)</li>", lambda m: f'<li><a href="#b{next(number)}">{m[1]}</a></li>', contents)
    chapters = re.sub(r"<h2>(\d+)\.", lambda m: f'<h2 id="b{m[1]}"{" class=new" if m[1] == "1" else ""}>{m[1]}.', chapters)
    return (f'<!doctype html><html lang="tr"><meta charset="utf-8"><title>{title[2:]}</title><style>{CSS}</style>'
            f'<div class="cover"><div><img src="{LOGO.as_uri()}"></div><h1>{title[2:]}</h1><p>{version}</p></div>'
            f"{contents}</ol>{chapters}</html>")


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "guide.html"
        page.write_text(html(), encoding="utf-8")
        footer = ('<div style="font:7pt sans-serif;color:#55636f;width:100%;text-align:center">'
                  '<span class="pageNumber"></span> / <span class="totalPages"></span></div>')
        script = f"""const {{chromium}}=require('playwright');(async()=>{{const b=await chromium.launch();
const p=await b.newPage();await p.goto({json.dumps(page.as_uri())});await p.pdf({{path:{json.dumps(str(PDF))},
format:'A4',printBackground:true,preferCSSPageSize:true,displayHeaderFooter:true,headerTemplate:'<i></i>',
footerTemplate:{json.dumps(footer)},outline:true,tagged:true}});await b.close()}})()"""
        subprocess.run(["node", "-e", script], check=True)
    print(PDF, PDF.stat().st_size)


if __name__ == "__main__":
    main()
