#!/usr/bin/env python3
"""Check the gallery and its exports offline with the Python standard library."""
import argparse
import csv
import hashlib
import html
import json
import re
import sys
from datetime import date
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SLUG = "awesome-muse-video-2-demos"
MODEL_URL = "https://evolink.ai/muse-video-2"
MEDIA = "https://pub-62cf7640cd0f4066b60933bd2e9b85ef.r2.dev/model-repo-media/" + SLUG + "/v1/"
LABELS = {
    "en": ("Case", "by", "Type", "Date", "Prompt"),
    "es": ("Caso", "por", "Tipo", "Fecha", "Prompt"),
    "pt": ("Caso", "por", "Tipo", "Data", "Prompt"),
    "ja": ("ケース", "投稿者", "種類", "日付", "プロンプト"),
    "ko": ("사례", "작성자", "유형", "날짜", "프롬프트"),
    "de": ("Fall", "von", "Typ", "Datum", "Prompt"),
    "fr": ("Cas", "par", "Type", "Date", "Prompt"),
    "tr": ("Örnek", "paylaşan", "Tür", "Tarih", "İstem"),
    "zh-TW": ("案例", "發布者", "類型", "日期", "提示詞"),
    "zh-CN": ("案例", "发布者", "类型", "日期", "提示词"),
    "ru": ("Пример", "публикация", "Тип", "Дата", "Промпт"),
}
CSV_KEYS = (
    "public_number id category title author_handle source_url date type comparison takeaway "
    "body_notes content_file gallery_preview_url videos image_urls source_urls prompt_source prompt prompt_sha256 tags"
).split()
FENCE = chr(96) * 3
LINK = re.compile(r'\]\(([^\s)]+)\)|(?:href|src)="([^"]+)"')
ERRORS = []


def expect(ok, description):
    if not ok:
        ERRORS.append(description)


@lru_cache(maxsize=None)
def read(rel):
    path = ROOT / rel
    if path.is_symlink() or not path.resolve().is_relative_to(ROOT):
        raise ValueError(f"Invalid file path {rel}")
    return path.read_bytes().decode("utf-8")


def gallery(locale):
    return "README.md" if locale == "en" else f"README_{locale}.md"


def scene(category, locale):
    return f"docs/gallery-{category.removeprefix('category-')}-{locale}.md"


def detail(case, locale):
    subfolder = "" if locale == "en" else locale + "/"
    return "usecases/" + subfolder + Path(case["content_file"]).name


def check_data(data, layout, config):
    cases = data["items"]
    categories = config["namespace"]["category_anchors"]
    expect(data["model"] == "Muse Video 2" and data["schema_version"] == 2, "Wrong data edition")
    expect(layout["layout"] == "video-gallery" and layout["shape"] == "usecase", "Incorrect layout")
    expect(layout["categories"] == categories == list(dict.fromkeys(c["category"] for c in cases)),
           "Incorrect category order")
    expect(cases and len(layout["cases"]) == len(cases), "Missing or extra layout entries")
    expect(sorted(c["public_number"] for c in cases) == list(range(1, len(cases) + 1)), "Check case numbers")
    expect(cases == sorted(cases, key=lambda c: (categories.index(c["category"]), c["public_number"])), "Categories interleaved")
    for key in ("id", "title", "source_url", "content_file", "gallery_preview_url", "takeaway"):
        expect(len({c[key] for c in cases}) == len(cases), f"Duplicate {key}")
    with (ROOT / "data/use-cases.csv").open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        expect(reader.fieldnames == CSV_KEYS, "Incorrect CSV columns")
        rows = list(reader)
    expect(len(rows) == len(cases), "CSV row count differs")
    index_rows = [s for s in read("data/use-cases.md").splitlines() if re.match(r"^\| \d+ \|", s)]
    expect(len(index_rows) == len(cases), "Index row count differs")
    sources, media = set(), set()
    for i, c in enumerate(cases):
        number, account = c["public_number"], c["author_handle"]
        author, source, video = c["author_url"], c["source_url"], c["videos"]
        label = f"Case {number} "
        expect(all(isinstance(c[k], str) and c[k].strip() for k in ("title", "body_notes", "takeaway")),
               label + "missing editorial text")
        expect(c["type"] in config["requirements"]["allowed_types"] and
               c["media_type"] == ("video" if video else "image") and (video or c["image_urls"]),
               label + "invalid type or missing video")
        expect(date.fromisoformat(c["date"]) <= date.fromisoformat(data["updated_at"]), label + "invalid date")
        expect(re.fullmatch(r"[A-Za-z0-9_]{1,15}", account) and author == f"https://x.com/{account}",
               label + "incorrect posting account")
        expect(c["dedup_key"] == source == c["source_urls"][0] and c["id"] == "x-" + source.split("/")[-1],
               label + "incorrect identity")
        expect(source == author + "/status/" + c["id"][2:], label + "primary account mismatch")
        expect(len(set(c["source_urls"])) == len(c["source_urls"]), label + "duplicate source link")
        for url in c["source_urls"]:
            expect(re.fullmatch(r"https://x\.com/[a-zA-Z0-9_]{1,15}/status/\d+", url),
                   label + "incorrect source")
            sources.add(url)
        expect(c["content_file"] == f"usecases/{number:03d}.md", label + "invalid path")
        expect(c["comparison"] is (number in config["comparison_numbers"]), label + "comparison flag")
        prompt = c.get("prompt")
        digest = hashlib.sha256(prompt.encode()).hexdigest() if prompt else None
        expect(c.get("prompt_sha256") == digest and (prompt is None or prompt.strip()), label + "prompt digest")
        origin = c.get("prompt_source")
        expect((bool(prompt) and origin in ("post", "image")) or (not prompt and origin is None),
               label + "prompt origin")
        expect(origin != "image" or c["image_urls"], label + "missing prompt image")
        expected = dict(number=number, category=c["category"], slug=Path(c["content_file"]).stem,
                        source=source, author=author, handle=account, preview=c["gallery_preview_url"],
                        videos=video, images=c["image_urls"], type=c["type"], date=c["date"], prompt_sha256=digest)
        expect(layout["cases"][i] == expected, label + "layout differs from JSON")
        expect(c["expected_public_visual_count"] == len(video) + len(c["image_urls"]), label + "image count")
        assets = [(url, "jpg") for url in c["image_urls"]]
        if video:
            assets.append((c["gallery_preview_url"], "gif"))
            expect(video[0]["playable_video_url"][:-4] == c["gallery_preview_url"][:-4], label + "preview mismatch")
        else:
            expect(c["gallery_preview_url"] == c["image_urls"][0], label + "incorrect image preview")
        for pair in video:
            full, still = pair["playable_video_url"], pair["poster_url"]
            expect(full[:-4] == still[:-4], label + "poster belongs to another video")
            assets.extend([(full, "mp4"), (still, "jpg")])
        for url, extension in assets:
            expect(url not in media and re.fullmatch(re.escape(MEDIA) + r"[0-9a-f]{14}\." + extension, url),
                   label + "unexpected or duplicate asset " + url)
            media.add(url)
        for key in CSV_KEYS:
            value = c.get(key, "")
            if isinstance(value, list):
                value = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
            expect(rows[i][key] == str(value), label + f"CSV {key} differs")
        expect(None not in rows[i], label + "extra CSV cells")
        links = " · ".join(f"[{j}]({url})" for j, url in enumerate(c["source_urls"], 1))
        row = (f'| {number} | [{c["title"]}](../{c["content_file"]}) | [@{account}]({author}) '
               f'| {c["date"]} | {links} |')
        expect(index_rows[i] == row, label + "source index differs")
    expect(sum(c["expected_public_visual_count"] for c in cases) == data["expected_public_visual_count"],
           "Source visual count differs")
    return len(sources), len(media)


def check_detail(case, locale):
    rel = detail(case, locale)
    content = read(rel)
    number = case["public_number"]
    title_label, by, kind, day, prompt_label = LABELS[locale]
    anchor = f"case-{number}"
    prefix = ("../" if locale == "en" else "../../") + scene(case["category"], locale)
    prompt = case.get("prompt")
    body = content.partition("\n\n" + FENCE)[0]
    parts = body.strip().split("\n\n")
    heading = re.fullmatch(
        rf'<a id="{anchor}"></a>\n### {title_label} {number}: \[([^\]\n]+)\]\(([^)]+)\) '
        rf'\({by} \[@([^\]]+)\]\(([^)]+)\)\)', parts[0]
    )
    if not heading:
        raise ValueError(f"{rel} invalid heading or language")
    title, source, handle, author = heading.groups()
    expect((source, handle, author) == (case["source_url"], case["author_handle"], case["author_url"]),
           f"{rel} incorrect source or credit")
    expect(re.fullmatch(r"\[[^\]]+\]\(" + re.escape(prefix + "#" + anchor) + r"\)", parts[1]),
           f"{rel} wrong return link")
    expect(re.fullmatch(r"\*\*[^*\n]+\*\*", parts[2]) and parts[3].strip(), f"{rel} missing viewing notes")
    expected_copy = (case["title"], case["takeaway"], case["body_notes"])
    actual_copy = (html.unescape(title), parts[2][2:-2], parts[3])
    for original, actual in zip(expected_copy, actual_copy):
        expect((original == actual) == (locale == "en"), f"{rel} incorrect or untranslated text")
    expect(parts[4] == f'{kind}: {case["type"]} | {day}: {case["date"]}', f"{rel} incorrect type or date")
    videos = [pair["playable_video_url"] for pair in case["videos"]]
    images = [pair["poster_url"] for pair in case["videos"]] + case["image_urls"]
    expect(re.findall(r'<img src="([^"]+)"', body) == images, f"{rel} poster or reference mismatch")
    for i, pair in enumerate(case["videos"], 1):
        full, still = pair["playable_video_url"], pair["poster_url"]
        poster = f'<a href="{full}"><img src="{still}" alt="{title}"></a>'
        expect(body.count(poster) == 1 and re.search(rf"(?:^|\| )\[[^\]]+ {i}\]\({re.escape(full)}\)(?:$| \|)", body, re.M),
               f"{rel} incomplete video link or poster {i}")
    if case["comparison"] and len(videos) > 1:
        poster_rows = [line for line in body.splitlines() if line.startswith("| ") and "<img " in line]
        expect(len(poster_rows) == 1 and poster_rows[0].count("<img ") == len(videos),
               f"{rel} comparison posters must share one row")
        expect(body.count(":---:") == len(videos), f"{rel} comparison column count")
        if locale != "en":
            get_labels = lambda value: next(line for line in value.splitlines() if line.startswith("| "))
            expect(get_labels(body) == get_labels(read(detail(case, "en"))), f"{rel} comparison labels")
    for model in ("Muse Video 2", "Muse Image 2", "Muse Charm"):
        if model in " ".join(expected_copy):
            expect(model in " ".join(actual_copy), f"{rel} model name missing")
    destinations = [url for pair in LINK.findall(body) for url in pair if url.startswith("https://")]
    expected = case["source_urls"] + [author] + videos * 2 + images
    expect(sorted(destinations) == sorted(expected), f"{rel} external links missing, duplicated or added")
    if prompt:
        suffix = f"## {prompt_label}\n\n{FENCE}\n{prompt}\n{FENCE}\n"
        expect(content.endswith(suffix) and content.count(FENCE) == 2, f"{rel} prompt bytes differ")
    else:
        expect(FENCE not in content and f"## {prompt_label}" not in content, f"{rel} unexpected prompt")
    return title


def check_gallery(cases, layout, config, locale):
    rel = gallery(locale)
    text = read(rel)
    first, _, rest = text.partition('<a id="menu"></a>')
    menu, _, _ = rest.partition("<table>")
    expect(len(first.encode("utf-8")) < 20000 and len(text.encode("utf-8")) < 450 * 1024, f"{rel} too large")
    expect(re.search(r"^# .*Muse Video 2", first.replace(chr(160), " "), re.M) and str(len(cases)) in first, f"{rel} heading or count")
    expect(re.findall(r"\]\((README[^)]*\.md)\)", first) == [gallery(l) for l in LABELS],
           f"{rel} language navigation")
    banner = config["presentation"]["banner_url"]
    landing = MODEL_URL + f"?utm_source=github&utm_medium=banner&utm_campaign={SLUG}&utm_content=readme_banner"
    action = MODEL_URL + f"?utm_source=github&utm_medium=badge&utm_campaign={SLUG}&utm_content=model_try#playground"
    quick = MODEL_URL + f"?utm_source=github&utm_medium=quickstart&utm_campaign={SLUG}&utm_content=browser_try#playground"
    for role in ("preview", "title"):
        url = MODEL_URL + f"?utm_source=github&utm_medium=gallery&utm_campaign={SLUG}&utm_content=gallery_{role}#playground"
        definitions = re.findall(rf"^\[mv-{role}\]: (.*)$", text, re.M)
        expect(definitions == [url], f"{rel} incorrect gallery UTM for {role}")
    expect(menu.count("<details>") == 1 and menu.count("</details>") == 1 and
           menu.count("<summary>") == 1 and "<details open" not in text, f"{rel} invalid menu")
    expect(config["presentation"]["banner_policy"] == "shared-r2" and
           f"]({quick})" in first and first.count('width="760"') == 1, f"{rel} header and quick start")
    expect(config["presentation"]["banner_link"] == landing and banner.startswith(MEDIA + "cover-") and
           f'<a href="{html.escape(landing)}"><img src="{banner}"' in first and f"]({action})" in first and
           text.count("https://evolink.ai/") == 5, f"{rel} incorrect cover or destination")
    creators = {c["author_url"]: c["author_handle"] for c in sorted(cases, key=lambda c: c["public_number"])}
    credit = ", ".join(f"[@{name}]({url})" for url, name in creators.items())
    expect(credit in text.partition('<a id="acknowledge"></a>')[2] and text.count(credit) == 1,
           f"{rel} missing, repeated or reordered credits")
    expect(config["presentation"]["gallery_pagination"] == "scene-pages", "Missing pagination policy")
    expect(text.count("<table>") == 1 and text.count("<td ") == 12, f"{rel} scene preview grid")
    docs = []
    for category in layout["categories"]:
        name = scene(category, locale)
        doc = read(name)
        docs.append(doc)
        expect(len(doc.encode()) < 450 * 1024, f"{name} too large")
        expect(doc.count("<table>") == doc.count("</table>") == 1 and
               f"](../{rel}#menu)" in doc and f'<a id="{category}"></a>' in doc,
               f"{name} wrong scene page or home link")
        for role in ("title", "preview"):
            refs = rf"^\[mv-{role}\]: (.*)$"
            expect(re.findall(refs, doc, re.M) == re.findall(refs, text, re.M),
                   f"{name} wrong {role} UTM")
        expect(doc.count("https://evolink.ai/") == 2, f"{name} unexpected external target")
        subset = [c for c in cases if c["category"] == category]
        ids = re.findall(r'<a id="case-(\d+)"></a>', doc)
        expect(ids == [str(c["public_number"]) for c in subset], f"{name} cases misplaced")
        cell = next((v for v in re.findall(r"<td [^>]+>(.*?)</td>", text, re.S)
                     if f'href="{name}"' in v), "")
        sample = next((c for c in subset if c["gallery_preview_url"] in cell), None)
        expect(sample and sample["videos"] and f'href="{detail(sample, locale)}"' in cell
               and f'href="{sample["author_url"]}"' in cell
               and f'[<b>{check_detail(sample, locale)}</b>][mv-title]' in cell.replace('&#8203;', '')
               and cell.count("][mv-preview]") == 1 and cell.count("<img ") == 1,
               f"{rel} missing or incorrect scene example {category}")
    text = "\n".join(docs)
    anchors = re.findall(r'<a id="([^"]+)"></a>', text)
    expect(len(anchors) == len(set(anchors)), f"{rel} repeated anchor")
    expect([v for v in anchors if v.startswith("case-")] == [f'case-{c["public_number"]}' for c in cases],
           f"{rel} case anchors out of order")
    groups = re.findall(r'<a id="(category-[a-z-]+)"></a>\s+## ([^\n]+)\s+<table>(.*?)</table>', text, re.S)
    expect([g[0] for g in groups] == layout["categories"], f"{rel} missing or reordered categories")
    index_path = f"docs/browse-{locale}.md"
    index = read(index_path)
    techniques = list(config["techniques"])
    expect(len(groups) == 12 and len(techniques) == 10, f"{rel} taxonomy size")
    for case in cases:
        expect(case["tags"] == [t for t in techniques if t in case["tags"]], f"{rel} invalid tags")
    sets = {"tag-" + t: [c for c in cases if t in c["tags"]] for t in techniques}
    sets["comparisons"] = [c for c in cases if c["comparison"]]
    sets["prompts"] = [c for c in cases if c.get("prompt")]
    sets["untagged"] = [c for c in cases if not c["tags"]]
    sections = re.split(r'<a id="([a-z-]+)"></a>', index)
    expect(sections[1::2] == list(sets), f"{index_path} section order")
    for key, body in zip(sections[1::2], sections[2::2]):
        members = sorted(sets[key], key=lambda c: c["public_number"])
        entries = [f'- [{c["public_number"]} · {html.unescape(check_detail(c, locale))}](../{detail(c, locale)})'
                   for c in members]
        expect([v for v in body.splitlines() if v.startswith("- ")] == entries,
               f"{index_path} incorrect entries for {key}")
        expect(f"](#{key}) ({len(entries)})" in sections[0], f"{index_path} count for {key}")
    for suffix in ("", "#comparisons", "#prompts"):
        expect(f"]({index_path}{suffix})" in first, f"{rel} missing index link {suffix}")
    for category, heading, table in groups:
        subset = [c for c in cases if c["category"] == category]
        link = f"- [{heading}]({scene(category, locale)}) ({len(subset)})"
        expect(menu.splitlines().count(link) == 1, f"{rel} incorrect menu for {category}")
        rows = re.findall(r"<tr>(.*?)</tr>", table, re.S)
        expect(len(rows) == (len(subset) + 2) // 3 and all(row.count("<td ") == 3 for row in rows),
               f"{rel} incomplete three-column row")
        cells = re.findall(r'<td width="33%"(?: valign="top")?>(.*?)</td>', table, re.S)
        expect(len(cells) == len(rows) * 3 and not any(cells[len(subset):]), f"{rel} unexpected cells")
        for cell, c in zip(cells, subset):
            title = check_detail(c, locale)
            path = "../" + detail(c, locale)
            case_id = f'case-{c["public_number"]}'
            urls = re.findall(r'href="([^"]+)"', cell)
            expect(urls == [c["author_url"], path] and
                   f'<a id="{case_id}"></a>' in cell and f'[<b>{title}</b>][mv-title]' in cell.replace('&#8203;', '') and
                   f'<sub>@{c["author_handle"]}</sub>' in cell, f"{rel} {case_id} credit, title or link differs")
            image = f'[<img src="{c["gallery_preview_url"]}" alt="№ {c["public_number"]}" width="100%">][mv-preview]'
            expect(image in cell and cell.count("<img ") == 1, f"{rel} {case_id} wrong preview or target")


@lru_cache(maxsize=None)
def anchors(rel):
    body = read(rel)
    ids = set(re.findall(r'<a id="([^"]+)"', body))
    for title in re.findall(r"^#{1,6} (.+)$", body, re.M):
        ids.add(re.sub(r"[^\w\- ]", "", title.lower()).replace(" ", "-"))
    return ids


def check_links(paths):
    for rel in paths:
        expect(len(read(rel).encode()) < 450 * 1024, f"{rel} Markdown exceeds limit")
        body = read(rel).partition("\n" + FENCE)[0]
        expect(not re.search(r"<(?:video|source|iframe)\b", body, re.I), f"{rel} unsupported player")
        for pair in LINK.findall(body):
            link = html.unescape(pair[0] or pair[1])
            parsed = urlsplit(link)
            if parsed.scheme or parsed.netloc:
                expect(parsed.scheme == "https" and parsed.hostname, f"{rel} unexpected URL {link}")
                continue
            target = (ROOT / rel).parent / unquote(parsed.path) if parsed.path else ROOT / rel
            target = target.resolve()
            if not target.is_relative_to(ROOT) or not target.is_file():
                ERRORS.append(f"{rel} missing or unsafe link {link}")
            elif parsed.fragment:
                expect(unquote(parsed.fragment) in anchors(target.relative_to(ROOT).as_posix()),
                       f"{rel} invalid anchor {link}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--english-only", action="store_true")
    args = parser.parse_args()
    data = json.loads(read("data/use-cases.json"))
    config = json.loads(read("data/usecase-update-config.json"))
    layout = json.loads(read("data/content-layout.json"))
    cases = data["items"]
    sources, media = check_data(data, layout, config)
    locales = ["en"] if args.english_only else list(LABELS)
    pages = {detail(c, locale) for c in cases for locale in locales}
    actual = {p.relative_to(ROOT).as_posix() for p in (ROOT / "usecases").rglob("*.md")
              if not args.english_only or p.parent == ROOT / "usecases"}
    expect(actual == pages, "Case file set differs from the data")
    expect({p.name for p in ROOT.glob("README*.md")} == {gallery(l) for l in LABELS}, "Incorrect edition set")
    if not args.english_only:
        expected_scenes = {scene(cat, loc) for loc in locales for cat in layout["categories"]}
        found = {p.relative_to(ROOT).as_posix() for p in (ROOT / "docs").glob("gallery-*.md")}
        expect(found == expected_scenes, "Scene page set differs")
    for locale in locales:
        check_gallery(cases, layout, config, locale)
    ancillary = {p.relative_to(ROOT).as_posix() for p in ROOT.rglob("*.md")
                 if p.relative_to(ROOT).parts[0] not in {".git", ".codex", "usecases"}
                 and not p.name.startswith("README")}
    check_links(sorted(pages | ancillary | {gallery(l) for l in locales}))
    if ERRORS:
        print(f"FAIL ({len(ERRORS)} findings)")
        print("\n".join(ERRORS[:40]))
        return 1
    prompts = sum(bool(c.get("prompt")) for c in cases)
    comparisons = sum(c["comparison"] for c in cases)
    print(f"PASS: {len(cases)} cases, {sources} posts, {comparisons} comparisons, {prompts} full prompts, "
          f"{media} case assets, {len(locales)} galleries, {12 * len(locales)} scene pages, {len(pages)} detail pages, exports and local links.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (StopIteration, KeyError, ValueError, TypeError, IndexError, OSError, csv.Error) as exc:
        sys.exit(f"FAIL: {exc}")
