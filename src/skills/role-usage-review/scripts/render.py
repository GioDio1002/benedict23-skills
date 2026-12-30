#!/usr/bin/env python3
"""Turn an HTML body into an A4 PDF and page images. Uses weasyprint and pdftoppm; without weasyprint it writes a printable HTML page."""
from role_audit import audit
import logging, time, uuid
import argparse, html, os, shutil, subprocess, tempfile

CSS = '''@page{size:A4;margin:16mm;@bottom-left{content:"TITLE";font:8pt Helvetica Neue,Arial;color:#777}@bottom-right{content:counter(page) " / " counter(pages);font:8pt Helvetica Neue,Arial;color:#777}}
body{font:10pt/1.5 "Helvetica Neue",Arial,sans-serif;color:#191919;margin:0}h1{font-size:24pt;line-height:1.15;margin:0 0 3mm}h2{font-size:15pt;margin:7mm 0 2.5mm}h3{font-size:11pt;margin:5mm 0 1.5mm}h2,h3{break-after:avoid}p{margin:0 0 2.6mm}ul,ol{margin:0 0 3mm;padding-left:5mm}li{margin-bottom:1.1mm}
.lead{font-size:11.5pt}.big{font-size:34pt;font-weight:700;line-height:1}.note{color:#666;font-size:8.6pt}.pb{break-before:page;margin-top:0}.stats{display:flex;gap:4mm;margin:5mm 0}.stats div{flex:1;border-top:2px solid #191919;padding-top:2mm;font-size:8.8pt;color:#555}.stats b{display:block;font-size:17pt;color:#191919}
table{border-collapse:collapse;width:100%;margin:2mm 0 4mm;font-size:9.2pt;line-height:1.4}th{text-align:left;border-bottom:1.3px solid #191919;padding:1.4mm 2.5mm 1.4mm 0}td{border-bottom:.6px solid #dcdfe3;padding:1.4mm 2.5mm 1.4mm 0;vertical-align:top}tr{break-inside:avoid}td.n,th.n{text-align:right;white-space:nowrap}table.dense{font-size:7.7pt;line-height:1.2}table.dense td{padding:.5mm 3mm .5mm 0}
.trk{width:42mm;background:#eceff2;height:3mm;line-height:0}.bar{display:inline-block;height:3mm;background:#2a78d6;border-radius:0 1mm 1mm 0}pre{background:#f4f5f7;padding:3mm;font:8.4pt/1.5 Menlo,monospace;white-space:pre-wrap;break-inside:avoid}code{font:8.7pt Menlo,monospace}a{color:#1c5cab;text-decoration:none}'''

import re
from xml.etree import ElementTree as ET


def safe_body(body):
    if len(body) > 2000000 or '<!' in body or '<?' in body:
        raise ValueError("Unsupported report markup")
    root = ET.fromstring('<div>' + body.replace('<br>', '<br/>') + '</div>')
    tags = set('div h1 h2 h3 h4 p b strong em i span small ul ol li pre code table thead tbody tr td th br hr svg polygon rect circle line text'.split())
    attrs = set('class colspan rowspan aria-label role x y x1 y1 x2 y2 cx cy r rx width height viewBox points stroke stroke-width stroke-dasharray fill fill-opacity font-size font-weight font-family text-anchor'.split())
    for node in root.iter():
        node.tag = node.tag.removeprefix('{http://www.w3.org/2000/svg}')
        if node.tag not in tags:
            raise ValueError("Unsupported report element")
        for key, value in node.attrib.items():
            if key == 'style' and value in ('break-inside:avoid', 'width:150mm;margin:0 auto', 'width:165mm;margin:0 auto'):
                continue
            if key not in attrs or (key in ('stroke', 'fill') and not re.fullmatch(r'#[a-fA-F0-9]{3,8}|[a-zA-Z]+', value)):
                raise ValueError("Unsupported report attribute")
    return ET.tostring(root, encoding="unicode", method="html")


if __name__ == '__main__':
    os.umask(0o077)
    logging.basicConfig(format='%(message)s', level=logging.INFO)
    started, trace, status = time.monotonic(), uuid.uuid4().hex, 500
    try:
        a = argparse.ArgumentParser(description=__doc__)
        a.add_argument('body'); a.add_argument('pdf'); a.add_argument('--title', required=True)
        o = a.parse_args()
        if os.path.exists(o.pdf):
            raise SystemExit(f'{o.pdf} exists; choose another name')
        with open(o.body, encoding="utf-8") as source:
            body = safe_body(source.read(2000001))
        title = re.sub(r"[^\w .,()-]", " ", o.title)
        css = CSS.replace("TITLE", title)
        page = f'<html><head><meta charset="utf-8"><title>{html.escape(title)}</title><style>{css}</style></head><body>{body}</body></html>'
        pdf = os.path.abspath(o.pdf)
        os.makedirs(os.path.dirname(pdf), exist_ok=True)
        if not shutil.which("weasyprint"):
            out = os.path.splitext(pdf)[0] + ".html"
            with open(out, "x", encoding="utf-8") as dest:
                dest.write(page)
            print(out)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                target = os.path.join(tmp, "report.pdf")
                subprocess.run(["weasyprint", "-", target], input=page.encode(), check=True, timeout=90)
                with open(target, "rb") as source, open(pdf, "xb") as dest:
                    shutil.copyfileobj(source, dest)
            print(pdf)
            if shutil.which("pdftoppm"):
                previews = tempfile.mkdtemp(prefix="preview-", dir=os.path.dirname(pdf))
                subprocess.run(["pdftoppm", "-r", "75", "-png", pdf, os.path.join(previews, "p")], check=True, timeout=90)
                print(previews)
        status = 200
    except SystemExit as exc:
        status = 400 if exc.code else 200
        raise
    finally:
        audit(__file__, status, started, trace)
