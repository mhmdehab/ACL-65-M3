"""Export a uniform A4 report with an integrated architecture figure."""
import argparse
import base64
import hashlib
import html
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / ".cache/report-pdf-tools"))

import pymupdf as fitz
from markdown_it import MarkdownIt
from playwright.sync_api import sync_playwright


CSS = """
@page { size: A4 portrait; margin: 16mm 15mm 19mm; }
* { box-sizing: border-box; }
html { color: #202733; background: white; }
body { margin: 0; font: 10.4pt/1.46 'Segoe UI', Arial, sans-serif; }
.chapter { break-before: page; }
.chapter:first-child { break-before: auto; }
.architecture-page h1 { font-size: 20pt; margin-bottom: 12pt; }
.architecture-page h2 { margin-bottom: 8pt; }
.architecture-figure { height: 230mm; width: 100%; }
h1 { font-size: 25pt; line-height: 1.13; letter-spacing: -.5pt;
     margin: 0 0 16pt; color: #15283e; font-weight: 700; }
h2 { font-size: 17pt; line-height: 1.2; color: #153b5a;
     margin: 0 0 12pt; padding-bottom: 7pt; border-bottom: 1.5pt solid #3976a4; }
h3 { font-size: 12pt; line-height: 1.25; margin: 17pt 0 7pt; color: #234866; }
h4 { font-size: 11pt; margin: 0 0 9pt; color: #234866; }
h1,h2,h3,h4 { break-after: avoid; }
p { margin: 0 0 9pt; orphans: 3; widows: 3; }
ul,ol { padding-left: 18pt; margin: 4pt 0 11pt; }
li { margin: 3pt 0; }
strong { font-weight: 650; }
code { font: .91em/1.35 Consolas, 'Courier New', monospace;
       overflow-wrap: anywhere; word-break: normal; }
p code,li code { color: #224363; background: #f0f3f6; padding: 0 2pt; }
pre { white-space: pre-wrap; padding: 10pt; background: #f2f5f8; }
blockquote { border-left: 2pt solid #86a2b8; margin: 8pt 0 12pt;
             padding: 5pt 12pt; color: #34475a; background: #f4f7fa; }
blockquote p:last-child { margin-bottom: 0; }
table { width: 100%; border-collapse: collapse; table-layout: fixed;
        font-size: 8.5pt; line-height: 1.35; margin: 10pt 0 15pt; }
thead { display: table-header-group; }
thead th { background: #e9f0f6; color: #183851; font-weight: 650; }
th,td { padding: 6pt 6pt; border: .45pt solid #c6d1db; vertical-align: top;
        overflow-wrap: anywhere; word-break: normal; }
tr { break-inside: avoid; }
tbody tr:nth-child(even) { background: #f8fafc; }
.overview table:first-of-type th:nth-child(1) { width: 14%; }
.overview table:first-of-type th:nth-child(2) { width: 16%; }
.overview table:first-of-type th:nth-child(3) { width: 17%; }
.overview table:first-of-type th:nth-child(4) { width: 23%; }
.overview table:first-of-type th:nth-child(5) { width: 30%; }
.overview table:nth-of-type(2) th:first-child { width: 22%; }
img { max-width: 100%; height: auto; display: block; margin: 10pt auto; }
p:has(> img) { break-inside: avoid; }
.intent img { width: 100%; max-height: 167mm; object-fit: contain; }
.rating-group { break-before: page; }
.ratings { font-size: 9pt; margin-top: 0; }
.ratings th,.ratings td { padding: 5pt 6pt; }
.ratings td:not(:first-child) { text-align: center; font-variant-numeric: tabular-nums; }
.ratings .group-label th { text-align: left; background: #dbe7f1; font-size: 9pt; }
"""


def report_html(markdown_path):
    source = markdown_path.read_text(encoding="utf-8")
    parser = MarkdownIt("commonmark", {"html": True}).enable("table").enable("strikethrough")
    tokens = parser.parse(source)
    prelude, chapters, current = [], [], None
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.tag == "h2":
            current = {"title": tokens[index + 1].content, "tokens": []}
            chapters.append(current)
        (current["tokens"] if current is not None else prelude).append(token)
    wide = {"Question types and examples": "overview", "Intent comparison": "intent", "LLM comparison": "llm"}
    parts = []
    for index, chapter in enumerate(chapters):
        kind = wide.get(chapter["title"])
        classes = "chapter" + (" " + kind if kind else "")
        content = parser.renderer.render(chapter["tokens"], parser.options, {})
        parts.append(f'<section class="{classes}">{content}</section>')
    title = parser.renderer.render(prelude, parser.options, {})
    architecture_page = ('<section class="chapter architecture-page">' + title +
                         '<h2>System architecture</h2><div class="architecture-figure"></div></section>')
    body = architecture_page + "\n" + "\n".join(parts)

    def image_data(match):
        relative = html.unescape(match[1])
        image_path = (markdown_path.parent / relative).resolve()
        if not image_path.is_relative_to(markdown_path.parent.resolve()) or not image_path.is_file():
            raise ValueError(f"Invalid report image: {relative}")
        media = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
        return 'src="data:' + media + ';base64,' + base64.b64encode(image_path.read_bytes()).decode() + '"'

    body, images = re.subn(r'src="([^"]+)"', image_data, body)
    if images != len(re.findall(r"!\[", source)):
        raise ValueError("Not every Markdown image was embedded")

    def ratings(match):
        title, table = match.groups()
        table = table.replace("<thead>", '<thead><tr class="group-label"><th colspan="5">' + title + "</th></tr>", 1)
        columns = '<colgroup><col style="width:68%">' + '<col style="width:8%">' * 4 + '</colgroup>'
        return '<div class="rating-group"><h4>' + title + '</h4><table class="ratings">' + columns + table + '</table></div>'

    body, groups = re.subn(r"<h4>(.*?)</h4>\s*<table>(.*?)</table>", ratings, body, flags=re.S)
    if groups != 6:
        raise ValueError(f"Expected all six qualitative rater tables, found {groups}")
    return '<!doctype html><html><head><meta charset="utf-8"><title>Formula 1 Graph-RAG Assistant Report</title><style>' + CSS + '</style></head><body>' + body + '</body></html>', [c["title"] for c in chapters]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--architecture", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=ROOT / "report/report.pdf")
    args = parser.parse_args()
    markdown_path = ROOT / "report/report.md"
    original_hash = hashlib.sha256(args.architecture.read_bytes()).hexdigest()
    markdown_hash = hashlib.sha256(markdown_path.read_bytes()).hexdigest()
    cache = ROOT / ".cache/report-pdf"
    cache.mkdir(exist_ok=True)
    document_html, headings = report_html(markdown_path)
    html_path = cache / "report.html"
    html_path.write_text(document_html, encoding="utf-8")
    browser_path = next((p for p in [
        Path("C:/Program Files/Google/Chrome/Application/chrome.exe"),
        Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
    ] if p.is_file()), None)
    if browser_path is None:
        raise RuntimeError("No supported local browser found")
    body_pdf = cache / "report-body.pdf"
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=str(browser_path), headless=True)
        page = browser.new_page()
        page.goto(html_path.as_uri(), wait_until="load")
        page.evaluate("document.fonts.ready")
        page.wait_for_function("Array.from(document.images).every(image => image.complete && image.naturalWidth > 0)")
        overflowing = page.evaluate("Array.from(document.querySelectorAll('td,th')).filter(el => el.scrollWidth > el.clientWidth + 2).map(el => el.innerText.slice(0,120))")
        if overflowing:
            raise ValueError(f"Table text overflows its cells: {overflowing[:5]}")
        page.pdf(path=str(body_pdf), print_background=True, prefer_css_page_size=True,
                 display_header_footer=False)
        browser.close()

    architecture = fitz.open(args.architecture)
    if len(architecture) != 1:
        raise ValueError("Expected a single architecture page")
    first = architecture[0]
    title = "Huksha · System Architecture"
    blocks = [b for b in first.get_text("blocks") if b[4].strip()]
    title_blocks = [b for b in blocks if title in b[4] or "F1 question answering and podium prediction." in b[4]]
    if len(title_blocks) != 2 or max(b[3] for b in title_blocks) >= 50:
        raise ValueError("Architecture header differs from the inspected source")
    color = tuple(v / 255 for v in first.get_pixmap().pixel(2, 2)[:3])
    first.add_redact_annot(fitz.Rect(0, 0, first.rect.width, 49), fill=color)
    first.apply_redactions(images=0, graphics=0, text=0)
    cleaned = first.get_text()
    if title in cleaned or "F1 question answering and podium prediction." in cleaned:
        raise ValueError("Requested header text survived redaction")
    for block in blocks:
        if block[1] >= 50:
            normalized = lambda value: " ".join(value.split())
            if normalized(block[4]) not in normalized(cleaned):
                raise ValueError(f"Architecture body text was lost: {block[4]}")
    architecture.save(cache / "architecture-clean.pdf", garbage=4, deflate=True)
    first.get_pixmap(matrix=fitz.Matrix(1.35, 1.35)).save(cache / "architecture-clean.png")

    result = fitz.open()
    body = fitz.open(body_pdf)
    result.insert_pdf(body)
    architecture_heading = result[0].search_for("System architecture")
    if len(architecture_heading) != 1:
        raise ValueError("Expected an architecture heading on the first report page")
    millimetre = 72 / 25.4
    figure_box = fitz.Rect(15 * millimetre, architecture_heading[0].y1 + 12,
                           result[0].rect.width - 15 * millimetre,
                           result[0].rect.height - 19 * millimetre)
    result[0].show_pdf_page(figure_box, architecture, 0,
                            clip=fitz.Rect(0, 50, first.rect.width, 814),
                            keep_proportion=True)
    total = len(result)
    for index, page in enumerate(result):
        footer = f"{index + 1} / {total}"
        right = page.rect.width - 32
        width = fitz.get_text_length(footer, fontname="helv", fontsize=8)
        page.insert_text((right - width, page.rect.height - 16), footer,
                         fontname="helv", fontsize=8, color=(.38, .43, .49))
    outline = [[1, "System architecture", 1]]
    for heading in headings:
        for index in range(1, len(result)):
            found = False
            for block in result[index].get_text("dict")["blocks"]:
                if "lines" not in block:
                    continue
                spans = [s for line in block["lines"] for s in line["spans"]]
                value = " ".join(s["text"] for s in spans)
                if " ".join(value.split()) == heading and max(s["size"] for s in spans) >= 14:
                    outline.append([1, heading, index + 1])
                    found = True
                    break
            if found:
                break
    if len(outline) != len(headings) + 1:
        raise ValueError("A report chapter is missing from the PDF")
    result.set_toc(outline)
    result.set_metadata({"title": "Formula 1 Graph-RAG Assistant Report", "subject": "Milestone 3 report", "creator": "Report PDF export"})
    args.output.parent.mkdir(exist_ok=True)
    result.save(args.output, garbage=4, deflate=True)
    with fitz.open(args.output) as final:
        for index in [0, 1, 2, 3, min(8, len(final) - 1), len(final) - 1]:
            final[index].get_pixmap(matrix=fitz.Matrix(1.25, 1.25)).save(cache / f"preview-{index + 1:02}.png")
        summary = dict(output=str(args.output), pages=len(final), chapters=outline,
                       page_sizes=[list(page.rect)[2:] for page in final],
                       architecture_header_removed=True, architecture_embedded_under_heading=True,
                       uniform_a4_portrait=len({(round(p.rect.width, 2), round(p.rect.height, 2)) for p in final}) == 1,
                       embedded_images=len(re.findall(r"!\[", markdown_path.read_text(encoding="utf-8"))))
        if not summary["uniform_a4_portrait"] or final[0].rect.width >= final[0].rect.height:
            raise ValueError("The PDF must use one A4 portrait page size throughout")
    if hashlib.sha256(args.architecture.read_bytes()).hexdigest() != original_hash:
        raise ValueError("The original architecture file was modified")
    if hashlib.sha256(markdown_path.read_bytes()).hexdigest() != markdown_hash:
        raise ValueError("The report Markdown was modified")
    (cache / "export-verification.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
