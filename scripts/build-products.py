"""Build the GitHub Pages site and product pages from the category cards."""

from copy import deepcopy
import json
from pathlib import Path
import re
import shutil
from urllib.parse import quote

from lxml import etree, html


ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "_site"
TEMPLATE = ROOT / "vorur/storm-tropical-surge-kiwi/index.html"
CATEGORIES = {
    "keilukulur.html": ("Keilukúlur", "Kúlur"),
    "keiluskór.html": ("Keiluskór", "Skór"),
    "keilutoskur.html": ("Keilutöskur", "Töskur"),
    "fylgihlutir.html": ("Fylgihlutir", "Fylgihlutir"),
}
PUBLIC_EXTENSIONS = {
    ".html", ".css", ".js", ".png", ".jpg", ".jpeg", ".webp", ".avif",
    ".svg", ".gif", ".ico", ".woff", ".woff2", ".txt", ".xml", ".pdf",
}
LINK_MAP_MARKER = "// PRODUCT_PAGE_MAP"


def with_class(parent, class_name, tag="*"):
    return parent.xpath(
        f".//{tag}[contains(concat(' ', normalize-space(@class), ' '), $token)]",
        token=f" {class_name} ",
    )


def text(element):
    return " ".join(element.text_content().split())


def read_html(path):
    return html.fromstring(path.read_text(encoding="utf-8"))


def render_page(template, card, source, category, label, image_id, slug, origin, weights):
    page = deepcopy(template)
    page.find("body").set("data-product-page", "")
    card = deepcopy(card)
    card.set("class", f"{card.get('class')} product-page-card")

    info, = with_class(card, "product-info")
    title, = info.xpath(".//h3")
    brands = with_class(info, "product-brand")
    name = text(title)
    brand = text(brands[0]) if brands else ""
    display_name = " ".join(part for part in (brand, name) if part)

    for class_name in ("stock", "product-button", "product-link"):
        for element in with_class(card, class_name):
            element.drop_tree()

    meta = html.Element("div", {"class": "product-meta"})
    etree.SubElement(meta, "span").text = label
    info.insert(0, meta)

    prices = with_class(info, "price")
    if not prices:
        prices = [etree.SubElement(info, "p", {"class": "price"})]
        prices[0].text = "Hafðu samband um verð."

    if source == "keilukulur.html":
        if name in weights:
            details = with_class(info, "product-details")
            if details:
                details = details[0]
            else:
                details = html.Element("div", {"class": "product-details"})
                prices[0].addprevious(details)
            if not re.search(r"\blbs?\b", text(details)):
                etree.SubElement(details, "span").text = f"Þyngdir: {weights[name]} lbs"
        etree.SubElement(info, "p").text = "Borun er innifalin í verðinu."

    descriptions = with_class(info, "product-description")
    description = text(descriptions[0]) if descriptions else display_name
    share_title = f"{display_name} | Keilusjoppan"
    url = f"{origin}/vorur/{slug}/"
    page.find("head/title").text = share_title
    for property_name, value in {
        "og:title": share_title,
        "og:description": description,
        "og:image": f"{origin}/{quote(image_id)}",
        "og:url": url,
    }.items():
        page.xpath(".//meta[@property=$name]", name=property_name)[0].set("content", value)
    etree.SubElement(page.find("head"), "link", rel="canonical", href=url)

    main, = page.xpath(".//main")
    back_link = main.find("a")
    back_link.set("href", source)
    back_link.text = f"← {category}"
    main.find("h1").text = display_name
    old_card = with_class(main, "product-card", "article")[0]
    old_card.getparent().replace(old_card, card)
    return html.tostring(page, encoding="unicode", doctype="<!doctype html>")


def build():
    domain = (ROOT / "CNAME").read_text(encoding="utf-8").strip()
    origin = f"https://{domain}"
    template = read_html(TEMPLATE)

    if OUTPUT.exists():
        shutil.rmtree(OUTPUT)
    OUTPUT.mkdir()
    for source in ROOT.iterdir():
        if source.is_file() and (
            source.suffix.lower() in PUBLIC_EXTENSIONS or source.name in {"CNAME", ".nojekyll"}
        ):
            shutil.copy2(source, OUTPUT / source.name)
    shutil.copytree(ROOT / "vorur", OUTPUT / "vorur")

    pages = {}
    used_slugs = set()
    for filename, (category, label) in CATEGORIES.items():
        source = ROOT / filename
        cards = with_class(read_html(source), "product-card", "article")
        if not cards:
            raise ValueError(f"No product cards in {filename}")

        # The current ball page adds these weights with its own inline script.
        weights = {}
        if label == "Kúlur":
            ball_source = source.read_text(encoding="utf-8")
            weight_table = re.search(r"const weightsByBall\s*=\s*\{([^}]*)\}", ball_source)
            if weight_table:
                weights = dict(re.findall(r"'([^']+)'\s*:\s*'([^']+)'", weight_table[1]))

        for card in cards:
            image_container, = with_class(card, "product-image")
            image, = image_container.xpath(".//img")
            image_id = image.get("src")
            if not image_id or Path(image_id).name != image_id or not (ROOT / image_id).is_file():
                raise ValueError(f"Missing or unsupported product image in {filename}: {image_id}")
            if image_id in pages:
                continue

            slug = re.sub(r"[^a-z0-9]+", "-", Path(image_id).stem.lower()).strip("-")
            if not slug or slug in used_slugs:
                raise ValueError(f"Duplicate or empty product URL for {image_id}")
            used_slugs.add(slug)
            pages[image_id] = f"vorur/{slug}/"

            target = OUTPUT / pages[image_id] / "index.html"
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(
                render_page(template, card, filename, category, label, image_id, slug, origin, weights),
                encoding="utf-8",
            )

    inquiry = OUTPUT / "fyrirspurn.js"
    script = inquiry.read_text(encoding="utf-8")
    if script.count(LINK_MAP_MARKER) != 1:
        raise ValueError("Missing product page map marker in fyrirspurn.js")
    marker_line = re.compile(r"const\s+productPages\s*=\s*\{[^}]*\}\s*;\s*" + re.escape(LINK_MAP_MARKER))
    script, replacements = marker_line.subn(
        lambda _: f"const productPages = {json.dumps(pages, ensure_ascii=False)};",
        script,
    )
    if replacements != 1:
        raise ValueError("Could not replace the product page map")
    inquiry.write_text(script, encoding="utf-8")
    print(f"Built {len(pages)} product pages in {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    build()

