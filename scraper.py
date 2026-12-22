import json
import os
import tempfile
import atexit
import re
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

MAX_PATENTS = 10

# Tracking where we hide the temporary JSON data
stash_spots = []

def burn_the_stash():
    global stash_spots
    for spot in stash_spots:
        if spot and os.path.exists(spot):
            try:
                os.remove(spot)
            except OSError:
                pass
    if stash_spots:
        print("\n Stash cleared out safely.")
    stash_spots = []

atexit.register(burn_the_stash)

def snatch_text(page, selector: str) -> str | None:
    try:
        element = page.locator(selector)
        if element.count() > 0:
            return element.first.inner_text().strip()
    except Exception:
        pass
    return None

def snatch_meta(page, name: str, scheme: str = None) -> list[str]:
    try:
        selector = f'meta[name="{name}"][scheme="{scheme}"]' if scheme else f'meta[name="{name}"]'
        elements = page.locator(selector).all()
        return [el.get_attribute("content").strip() for el in elements if el.get_attribute("content")]
    except Exception:
        return []

def slice_up_desc(text: str) -> dict:
    sections = {
        "technical_field": "Not found.",
        "background": "Not found.",
        "claim_of_priority": "Not found.",
        "copyright_notice": "Not found."
    }

    if not text:
        return sections

    lines = text.splitlines()
    copyright_data = []
    has_copyright = False

    for idx, line in enumerate(lines):
        clean_line = line.strip()
        if not has_copyright and ("©" in clean_line or "copyright" in clean_line.lower()):
            has_copyright = True
            if len(clean_line) < 30 and any(h in clean_line.upper() for h in ["NOTICE", "COPYRIGHT"]):
                for next_line in lines[idx + 1 : idx + 8]:
                    nxt_clean = next_line.strip()
                    if not nxt_clean:
                        if copyright_data: break
                        continue
                    if nxt_clean.isupper() and len(nxt_clean) < 40: break
                    copyright_data.append(nxt_clean)
                break
            else:
                copyright_data.append(clean_line)
                for next_line in lines[idx + 1 : idx + 3]:
                    nxt_clean = next_line.strip()
                    if nxt_clean and not (nxt_clean.isupper() and len(nxt_clean) < 40):
                        copyright_data.append(nxt_clean)
                    else:
                        break
                break

    if copyright_data:
        sections["copyright_notice"] = " ".join(copyright_data)

    markers = {
        "tech_field": ["TECHNICAL FIELD", "FIELD OF THE INVENTION", "FIELD OF INVENTION"],
        "background": ["BACKGROUND", "BACKGROUND OF THE INVENTION", "BACKGROUND ART"],
        "priority": ["CLAIM OF PRIORITY", "CROSS-REFERENCE TO RELATED APPLICATIONS", "PRIORITY CLAIM"],
        "end_markers": ["DETAILED DESCRIPTION", "SUMMARY OF THE INVENTION", "SUMMARY", "BRIEF DESCRIPTION OF THE DRAWINGS"]
    }

    found_markers = []
    for key, phrases in markers.items():
        for phrase in phrases:
            pos = text.upper().find(phrase)
            if pos != -1:
                found_markers.append((pos, key, phrase))

    found_markers.sort(key=lambda x: x[0])

    return sections

def heist_patent(patent_id: str) -> dict:
    url = f"https://patents.google.com/patent/{patent_id}/en"

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(viewport={'width': 1920, 'height': 1080})
        page = context.new_page()

        print(f"\n Pulling up to: {url}")
        try:
            page.goto(url, wait_until="load", timeout=30000)
        except PlaywrightTimeout:
            print(" Page took too long to load, winging it with what we got...")

        loot = {"patent_id": patent_id}

        titles = snatch_meta(page, "DC.title")
        loot["title"] = titles[0] if titles else snatch_text(page, "h1#title")

        abstracts = snatch_meta(page, "DC.description")
        loot["abstract"] = abstracts[0] if abstracts else snatch_text(page, "section[itemprop='abstract']")

        loot["inventors"] = snatch_meta(page, "DC.contributor", "inventor")
        loot["assignee"]  = snatch_meta(page, "DC.contributor", "assignee")

        dates = snatch_meta(page, "DC.date", "dateSubmitted")
        loot["application_date"] = dates[0] if dates else snatch_text(page, "time[itemprop='filingDate']")
        loot["country"] = patent_id[:2].upper()

        # Force scroll to handle any lazy loading elements
        page.evaluate("window.scrollTo(0, document.body.scrollHeight / 2);")
        page.wait_for_timeout(500)
        page.evaluate("window.scrollTo(0, document.body.scrollHeight);")
        page.wait_for_timeout(500)

        raw_desc = snatch_text(page, "section[itemprop='description']") or snatch_text(page, "#description") or ""
        loot["description_subsections"] = slice_up_desc(raw_desc)

        claim_nodes = page.locator("[itemprop='claim'], .claim").all()
        structured_claims = []
        seen_claims = set()

        if claim_nodes:
            for node in claim_nodes:
                text = node.inner_text().strip()
                if text:
                    text = re.sub(r'\s+', ' ', text)
                    if text not in seen_claims:
                        seen_claims.add(text)
                        structured_claims.append(text)

        if not structured_claims:
            raw_claims = snatch_text(page, "section[itemprop='claims']") or snatch_text(page, "#claims") or ""
            for line in raw_claims.splitlines():
                clean_line = line.strip()
                if clean_line and clean_line not in seen_claims:
                    seen_claims.add(clean_line)
                    structured_claims.append(clean_line)

        loot["claims"] = structured_claims if structured_claims else ["Claims section missing or failed to load."]

        try:
            classifications = page.evaluate(r'''() => {
                const checkedItems = new Set();
                const container = document.querySelector('classification-viewer') || document.querySelector('#classifications') || document.querySelector('.classifications');
                if (!container) return [];
                const rows = container.querySelectorAll('li, tr, [itemprop="classification"], .classification-item, classification-item, .row');
                rows.forEach(row => {
                    let text = row.innerText ? row.innerText.replace(/\s+/g, ' ').trim() : "";
                    if (text && /[A-H]\d{2}[A-Z]/i.test(text) && text.length > 6) {
                        text = text.replace(/([A-H]\d{2}[A-Z]\d*)\s*\/\s*(\d+)/i, '$1/$2');
                        checkedItems.add(text);
                    }
                });
                const codes = container.querySelectorAll('[itemprop="code"], .code, .classification-code');
                codes.forEach(codeEl => {
                    let codeText = codeEl.innerText ? codeEl.innerText.replace(/\s+/g, '').trim() : "";
                    if (codeText && /[A-H]\d{2}[A-Z]/i.test(codeText)) {
                        let parent = codeEl.parentElement;
                        let descText = "";
                        while (parent && parent !== container && !descText) {
                            const descEl = parent.querySelector('[itemprop="description"], .description, .text');
                            if (descEl) descText = descEl.innerText ? descEl.innerText.replace(/\s+/g, ' ').trim() : "";
                            parent = parent.parentElement;
                        }
                        if (descText) {
                            checkedItems.add(`${codeText} ${descText}`);
                        } else {
                            const next = codeEl.nextElementSibling;
                            if (next) {
                                const nextTxt = next.innerText ? next.innerText.replace(/\s+/g, ' ').trim() : "";
                                if (nextTxt && nextTxt.length > 10 && !/[A-H]\d{2}[A-Z]/i.test(nextTxt))
                                    checkedItems.add(`${codeText} ${nextTxt}`);
                            }
                        }
                    }
                });
                const lines = container.innerText.split('\n');
                let activeCode = "";
                lines.forEach(line => {
                    const clean = line.replace(/\s+/g, ' ').trim();
                    if (!clean) return;
                    const match = clean.match(/^([A-H]\d{2}[A-Z]\d*\/?\d*)/i);
                    if (match) {
                        activeCode = match[1];
                        if (clean.length > activeCode.length + 3) checkedItems.add(clean);
                    } else if (activeCode && clean.length > 15 && !/[A-H]\d{2}[A-Z]/i.test(clean)) {
                        checkedItems.add(`${activeCode} ${clean}`);
                    }
                });
                const output = Array.from(checkedItems);
                return output.filter((item, idx) =>
                    !output.some((other, oIdx) => idx !== oIdx && other.includes(item) && other.length > item.length)
                );
            }''')
            loot["classifications"] = classifications if classifications else ["No classifications found"]
        except Exception:
            loot["classifications"] = []

        events = []
        try:
            elements = page.evaluate(r'''() => {
                const results = [];
                const appendText = (str) => {
                    if (!str) return;
                    const clean = str.replace(/\s+/g, ' ').trim();
                    if (clean && !results.includes(clean) && clean.length < 300) results.push(clean);
                };
                const tags = document.querySelectorAll('[itemprop="events"], [itemprop="legalEvent"], [itemprop="timeline"], .application-timeline, #timeline, #events');
                tags.forEach(el => {
                    const items = el.querySelectorAll('dd, tr, li, div');
                    if (items.length > 0) {
                        items.forEach(i => { if (/\b\d{4}\b/.test(i.innerText)) appendText(i.innerText); });
                    } else {
                        if (/\b\d{4}\b/.test(el.innerText)) appendText(el.innerText);
                    }
                });
                if (results.length === 0) {
                    document.querySelectorAll('dd, tr, li, .application-timeline-item, td').forEach(el => {
                        const val = el.innerText ? el.innerText.trim() : "";
                        if (/\b\d{4}\b/.test(val) && val.length < 200) appendText(val);
                    });
                }
                return results;
            }''')
            for ev in elements:
                cleaned = " ".join(ev.split())
                if cleaned and cleaned not in events:
                    events.append(cleaned)
        except Exception:
            pass
        loot["application_events"] = events if events else ["No events found"]

        image_urls = []
        try:
            for meta in page.locator("meta[itemprop='image']").all():
                src = meta.get_attribute("content")
                if src and src not in image_urls: image_urls.append(src)
            for element in page.locator("img, a").all():
                src = element.get_attribute("src") or element.get_attribute("data-src") or element.get_attribute("href")
                if src:
                    if src.startswith("//"): src = "https:" + src
                    if "patentimages.storage.googleapis.com" in src and src not in image_urls:
                        image_urls.append(src)
        except Exception:
            pass
        loot["images"] = image_urls

        browser.close()

    return loot

def drop_the_loot(loot_dict: dict) -> str:
    global stash_spots
    file = tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".json",
        prefix="patent_data_",
        delete=False,
        encoding="utf-8"
    )

    json.dump(loot_dict, file, indent=2, ensure_ascii=False)
    file.close()

    stash_spots.append(file.name)
    return file.name

def ask_how_many() -> int:
    while True:
        raw = input(f"How many patent IDs do you want to scrape? (1-{MAX_PATENTS}): ").strip()
        if not raw.isdigit():
            print(f" Put a number between 1 and {MAX_PATENTS}.")
            continue
        count = int(raw)
        if count < 1 or count > MAX_PATENTS:
            print(f" Pick a valid count from 1 to {MAX_PATENTS}.")
            continue
        return count

def get_targets(count: int) -> list[str]:
    patent_ids = []
    for i in range(1, count + 1):
        while True:
            pid = input(f"Enter Patent ID #{i}: ").strip()
            if pid:
                patent_ids.append(pid)
                break
            print(" ID can't be empty.")
    return patent_ids

if __name__ == "__main__":
    count = ask_how_many()
    patent_ids = get_targets(count)

    results = []
    for pid in patent_ids:
        loot = heist_patent(pid)
        path = drop_the_loot(loot)
        print(f"\n Got the goods for {pid}. Saved temporary copy to: {path}")
        results.append((pid, path))

    print(f"\n Finished scraping {len(results)} patent(s).")
    input("\nPress Enter to clear the workspace and get out.")