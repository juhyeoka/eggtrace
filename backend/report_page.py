"""Render the consumer report using recorded events and configured store details."""

from __future__ import annotations

import html
import json
import math
import os
import re
from datetime import datetime
from pathlib import Path
from statistics import fmean
from string import Template
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

from tools.weekly_archive import LEGACY_VERSION, VERSION as WEEKLY_VERSION

BASE_DIR = Path(__file__).resolve().parents[1]
EVENTS_FILE = BASE_DIR / "data" / "events.jsonl"
STORE_FILE = BASE_DIR / "configs" / "store.json"
TEMPLATE_FILE = BASE_DIR / "backend" / "templates" / "report.html"
WEEKLY_MANIFEST_FILE = BASE_DIR / "configs" / "weekly_video.json"
VIDEO_CONTEXT_FILE = BASE_DIR / "configs" / "video_context.json"
WEEKLY_DIR = BASE_DIR / "static" / "weekly"
KST = ZoneInfo("Asia/Seoul")
VIDEO_MODES = ("farm", "activity", "density", "pattern")


def _invalid_json_number(value: str) -> None:
    raise ValueError(f"Invalid JSON number: {value}")


def _weekly_video(code: str, manifest: dict | None = None) -> dict | None:
    """Validate all media together, for both the latest release and a selected archive entry."""
    if code != "EGG-0001":
        return None
    try:
        if manifest is None:
            manifest = json.loads(WEEKLY_MANIFEST_FILE.read_text(encoding="utf-8"), parse_constant=_invalid_json_number)
        if not isinstance(manifest, dict) or manifest.get("schemaVersion") != 1:
            return None
        if manifest.get("productCode", code) != code:
            return None
        version = manifest.get("version")
        if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", version):
            return None
        duration = _number(manifest.get("duration"))
        width = _number(manifest.get("width"))
        height = _number(manifest.get("height"))
        if duration is None or not 0 < duration <= 600:
            return None
        if width is None or height is None or not (1 <= width <= 7680 and 1 <= height <= 7680):
            return None

        def asset_path(url: object) -> Path:
            if not isinstance(url, str) or not url.startswith(f"/weekly/{version}/"):
                raise ValueError("asset outside bundle")
            if any(character in url for character in ("%", "?", "#", "\\")):
                raise ValueError("invalid asset URL")
            relative = Path(url.removeprefix("/weekly/"))
            if ".." in relative.parts:
                raise ValueError("invalid asset path")
            path = (WEEKLY_DIR / relative).resolve()
            version_root = (WEEKLY_DIR / version).resolve()
            if not version_root.is_relative_to(WEEKLY_DIR.resolve()) or not path.is_relative_to(version_root):
                raise ValueError("asset outside bundle")
            if not path.is_file() or path.stat().st_size == 0:
                raise ValueError("incomplete bundle")
            return path

        for group in ("videos", "posters"):
            if not isinstance(manifest.get(group), dict):
                return None
            for mode in VIDEO_MODES:
                path = asset_path(manifest[group].get(mode))
                if path.suffix != (".mp4" if group == "videos" else ".webp"):
                    return None
        moments = manifest.get("moments")
        if not isinstance(moments, list) or len(moments) != 3:
            return None
        for moment in moments:
            if not isinstance(moment, dict):
                return None
            time = _number(moment.get("time"))
            if time is None or not 0 <= time < duration:
                return None
            asset_path(moment.get("url"))
        analysis = json.loads(asset_path(manifest.get("analysisUrl")).read_text(encoding="utf-8"), parse_constant=_invalid_json_number)
        if not isinstance(analysis, dict) or not isinstance(analysis.get("frames"), list) or not analysis["frames"]:
            return None
        if analysis.get("version", version) != version:
            return None
        summary = analysis.get("summary")
        if not isinstance(summary, dict):
            return None
        if not isinstance(summary.get("activeZoneLabel"), str):
            return None
        if any(_number(summary.get(key)) is None for key in ("averageMotionPercent", "peakMotionPercent", "peakTime")):
            return None
        average, peak, peak_time = (float(summary[key]) for key in ("averageMotionPercent", "peakMotionPercent", "peakTime"))
        if not (0 <= average <= peak <= 100 and 0 <= peak_time < duration):
            return None
        analysis_duration = _number(analysis.get("duration"))
        if analysis_duration is None or abs(analysis_duration - duration) > 0.1:
            return None
        interval = _number(analysis.get("sampleInterval"))
        if interval is None or not 0 < interval <= duration:
            return None
        previous_time = -1.0
        for frame in analysis["frames"]:
            if not isinstance(frame, dict):
                return None
            time, motion = _number(frame.get("t")), _number(frame.get("motionPercent"))
            if time is None or motion is None or not (0 <= time < duration and previous_time < time and 0 <= motion <= 100):
                return None
            previous_time = time
            zones = frame.get("zones")
            if not isinstance(zones, list) or len(zones) != 9:
                return None
            if any(_number(zone) is None or not 0 <= float(zone) <= 100 for zone in zones):
                return None
        manifest["duration"] = duration
        manifest["width"], manifest["height"] = int(width), int(height)
        manifest["aspectRatio"] = f"{int(width)} / {int(height)}"
        return manifest
    except (OSError, ValueError, TypeError, KeyError):
        return None


def _number(value: object) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _timestamp(value: object) -> float | None:
    number = _number(value)
    if number is None or number < 0:
        return None
    try:
        datetime.fromtimestamp(number, KST)
    except (ValueError, OverflowError, OSError):
        return None
    return number


def _read_records(code: str) -> list[dict]:
    """Ignore malformed rows and keep product/farm boundaries explicit."""
    records = []
    try:
        with EVENTS_FILE.open(encoding="utf-8", errors="replace") as source:
            for line in source:
                try:
                    row = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if not isinstance(row, dict):
                    continue

                product = next(
                    (
                        str(row[key])
                        for key in ("product_code", "egg_code", "product", "code")
                        if row.get(key) not in (None, "")
                    ),
                    None,
                )
                if product is not None:
                    if product != code:
                        continue
                elif not (
                    code == "EGG-0001"
                    and row.get("farm_id") == "farm1"
                    and row.get("lot_id") == "lotA"
                ):
                    continue

                motion = _number(row.get("motion_ratio", row.get("activity_ratio")))
                if motion is None or not 0 <= motion <= 1:
                    continue
                timestamp = _timestamp(row.get("time", row.get("timestamp")))
                records.append({"motion": motion, "timestamp": timestamp})
    except OSError:
        return []

    # Missing observation times do not override the latest dated observation.
    records.sort(key=lambda row: row["timestamp"] if row["timestamp"] is not None else -1)
    return records


def _purchase_url(url: object) -> str:
    if not isinstance(url, str):
        return ""
    url = url.strip()
    try:
        parts = urlsplit(url)
        valid = (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and not any(character.isspace() or ord(character) < 32 for character in url)
            and parts.username is None
            and parts.password is None
        )
    except ValueError:
        valid = False
    return url if valid else ""


def _store_details() -> tuple[str, str, list[dict]]:
    try:
        settings = json.loads(STORE_FILE.read_text(encoding="utf-8"))
        if not isinstance(settings, dict):
            settings = {}
    except (OSError, ValueError):
        settings = {}

    name = settings.get("product_name")
    if not isinstance(name, str) or not name.strip():
        name = "자연방사 유정란"

    variants = []
    configured = settings.get("variants")
    for variant in configured if isinstance(configured, list) else []:
        if not isinstance(variant, dict):
            continue
        quantity, price = variant.get("quantity"), variant.get("price")
        url = _purchase_url(variant.get("url"))
        if type(quantity) is int and quantity > 0 and type(price) is int and price > 0 and url:
            variants.append({"quantity": quantity, "price": price, "url": url})

    url = _purchase_url(os.environ.get("EGGTRACE_PURCHASE_URL", settings.get("purchase_url", "")))
    return url, name.strip(), variants


def _purchase_target(url: str) -> str:
    if not url:
        return 'href="#shop" aria-label="상품 보기"'
    return f'href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer" aria-label="스마트스토어 구매하기 (새 창)"'


def _shop_options(name: str, variants: list[dict], purchase_url: str) -> str:
    if not variants:
        if purchase_url:
            return f'<a class="button button-dark full-width" {_purchase_target(purchase_url)}>스마트스토어에서 구매하기</a>'
        return '<p class="shop-order-info">온라인 판매 준비 중</p>'

    items = []
    for option in variants:
        count = f'{option["quantity"]}구'
        price = f'{option["price"]:,}원'
        label = html.escape(f'{name} {count} {price} 스마트스토어 구매하기 (새 창)', quote=True)
        items.append(
            f'<li><a class="shop-option" href="{html.escape(option["url"], quote=True)}" '
            f'target="_blank" rel="noopener noreferrer" aria-label="{label}">'
            f'<span class="shop-option-count">{count}</span>'
            f'<strong class="shop-option-price">{price}</strong>'
            '<span class="shop-option-action">구매하기</span></a></li>'
        )
    return f'<ul class="shop-options" aria-label="수량별 구매">{"".join(items)}</ul>'


def build_report_data(code: str) -> dict:
    """Keep historical observations labelled with their actual recording period."""
    records = _read_records(code)
    purchase_url, product_name, variants = _store_details()
    weekly_video = _weekly_video(code)
    dated = [row for row in records if row["timestamp"] is not None]
    latest = datetime.fromtimestamp(dated[-1]["timestamp"], KST) if dated else None
    earliest = datetime.fromtimestamp(dated[0]["timestamp"], KST) if dated else None
    average = fmean(row["motion"] for row in records) * 100 if records else None

    if average is None:
        activity_label = "기록 준비 중"
        summary = "농장 영상의 분석 기록이 준비되면 이곳에서 확인할 수 있어요."
    else:
        activity_label = "움직임이 적은 편" if average <= 5 else "움직임 관찰" if average <= 20 else "움직임이 많은 편"
        summary = f"등록된 영상 분석 {len(records)}건에서 평균 움직임 비율 {average:.1f}%가 관찰됐어요."

    if earliest and latest:
        period = earliest.strftime("%Y.%m.%d")
        if earliest.date() != latest.date():
            period += " – " + latest.strftime("%Y.%m.%d")
        else:
            period += earliest.strftime(" %H:%M") + " – " + latest.strftime("%H:%M")
    else:
        period = "관찰 시간 미등록" if records else "기록 준비 중"

    return {
        "productCode": code,
        "hasData": bool(records),
        "recordCount": len(records),
        "latestLabel": latest.strftime("%Y.%m.%d %H:%M · KST") if latest else "기록 준비 중",
        "periodLabel": period,
        "averageMotionPercent": round(average, 1) if average is not None else None,
        "activityLabel": activity_label,
        "summary": summary,
        "chart": [
            {
                "label": datetime.fromtimestamp(row["timestamp"], KST).strftime("%H:%M"),
                "value": round(row["motion"] * 100, 2),
            }
            for row in dated[-10:]
        ],
        "purchaseUrl": purchase_url,
        "productName": product_name,
        "productVariants": variants,
        "weeklyVideo": weekly_video,
        "videoUrl": weekly_video["videos"]["farm"] if weekly_video else "/videos/jcr-farm-web-20261105.mp4",
        "posterUrl": weekly_video["posters"]["farm"] if weekly_video else "/assets/jcr-farm-poster-v2.webp",
    }


def _read_video_context() -> dict:
    try:
        context = json.loads(VIDEO_CONTEXT_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return context if isinstance(context, dict) else {}


def _video_context(weekly: dict | None, context: dict) -> dict:
    source = weekly.get("sourceSha256") if weekly else None
    if not isinstance(source, str) or not re.fullmatch(r"[a-f0-9]{64}", source):
        return {}
    if context.get("source_sha256") == source:
        return context
    sources = context.get("by_source")
    entry = sources.get(source) if isinstance(sources, dict) else None
    return entry if isinstance(entry, dict) else {}


def _story_text(value: object, max_length: int) -> str:
    if not isinstance(value, str) or len(value) > max_length:
        return ""
    text = " ".join(value.split())
    return text if text.isprintable() else ""


def _video_story(weekly: dict | None, context: dict) -> tuple[str, dict[str, str]]:
    if weekly is None:
        return "fallback", {}
    reviewed = context.get("story")
    if isinstance(reviewed, dict) and reviewed.get("version") == weekly["version"]:
        heading = _story_text(reviewed.get("heading"), 80)
        body = _story_text(reviewed.get("body"), 360)
        if heading and body:
            return "reviewed", {
                "heading": heading,
                "body": body,
                "watch_for": _story_text(reviewed.get("watch_for"), 220),
                "note": _story_text(reviewed.get("note"), 180),
                "preview": _story_text(reviewed.get("preview"), 100),
            }
    generated = weekly.get("story")
    if isinstance(generated, dict) and _story_text(generated.get("model"), 100):
        heading = _story_text(generated.get("heading"), 80)
        body = _story_text(generated.get("body"), 360)
        watch_for = _story_text(generated.get("watch_for"), 220)
        if heading and body and watch_for:
            return "generated", {
                "heading": heading,
                "body": body,
                "watch_for": watch_for,
            }
    movement = _story_text(weekly.get("movementNote"), 180)
    if movement:
        return "measured", {
            "heading": "닭들이 가장 바빴던 순간",
            "body": movement,
        }
    return "fallback", {}


def _video_date(weekly: dict) -> datetime | None:
    stamp = weekly.get("createdAt")
    if isinstance(stamp, str):
        try:
            value = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if value.tzinfo is not None:
                return value.astimezone(KST)
        except (ValueError, OverflowError):
            pass
    return None


def _archived_video(version: str, code: str) -> dict | None:
    """Require the clip and poster for the shelf. Check the full bundle on selection."""
    try:
        if version == LEGACY_VERSION:
            # First public web edition, before versioned weekly media.
            clip = {
                "version": version, "createdAt": "2026-11-05T15:48:23+09:00", "duration": 19.958,
                "videos": {"farm": "/videos/jcr-farm-web-20261105.mp4"},
                "posters": {"farm": "/assets/jcr-farm-poster-v2.webp"},
            }
        else:
            if not WEEKLY_VERSION.fullmatch(version):
                return None
            directory = WEEKLY_DIR / version
            path = directory / "manifest.json"
            if directory.is_symlink() or path.is_symlink():
                return None
            clip = json.loads(path.read_text(encoding="utf-8"), parse_constant=_invalid_json_number)
            if (not isinstance(clip, dict) or clip.get("version") != version
                    or clip.get("schemaVersion") != 1 or clip.get("productCode", code) != code
                    or not re.fullmatch(r"[a-f0-9]{64}", clip.get("sourceSha256", ""))
                    or clip["videos"]["farm"] != f"/weekly/{version}/farm.mp4"
                    or clip["posters"]["farm"] != f"/weekly/{version}/farm.webp"):
                return None
        duration = _number(clip.get("duration"))
        if duration is None or not 0 < duration <= 600:
            return None
        clip["duration"] = duration
        for group in ("videos", "posters"):
            media = WEEKLY_DIR.parent / clip[group]["farm"].lstrip("/")
            if media.is_symlink() or not media.is_file() or not media.stat().st_size:
                return None
        return clip
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _archive_entries(weekly: dict | None, code: str) -> list[tuple[datetime, dict]]:
    if not weekly or code != "EGG-0001" or not isinstance(weekly.get("archive"), list):
        return []
    source = weekly.get("sourceSha256")
    seen = {source} if isinstance(source, str) else set()
    clips = []
    for version in weekly["archive"]:
        if not isinstance(version, str) or version == weekly["version"]:
            continue
        clip = _archived_video(version, code)
        if not clip or clip.get("sourceSha256") in seen:
            continue
        date = _video_date(clip)
        if not date:
            continue
        seen.add(clip.get("sourceSha256"))
        clips.append((date, clip))
    return sorted(clips, key=lambda row: row[0], reverse=True)


def _archive_items(clips: list, selected: dict | None, settings: dict) -> str:
    items = []
    titles = settings.get("archive_titles")
    # Pin selected scenes without changing original publication dates or the weekly queue.
    first = settings.get("archive_first")
    order = {v: i for i, v in enumerate(first) if isinstance(v, str)} if isinstance(first, list) else {}
    for date, clip in sorted(clips, key=lambda row: order.get(row[1]["version"], math.inf)):
        version = clip["version"]
        context = _video_context(clip, settings)
        _, story = _video_story(clip, context)
        title = _story_text(titles.get(version), 80) if isinstance(titles, dict) else ""
        title = title or story.get("heading", "농장에서 지내는 닭들")
        preview = story.get("preview")
        if not preview and story.get("body"):
            preview = re.split(r"(?<=[.!?])\s+", story["body"])[0]
        preview_html = f'<span class="archive-preview">{html.escape(preview)}</span>' if preview else ""
        label = _story_text(context.get("collection"), 28)
        caption = (html.escape(label) if label else
                   f'<time datetime="{date.date().isoformat()}">{date.year}년 {date.month}월 {date.day}일</time>')
        marker = ' aria-current="true"' if clip is selected else ''
        href = f'?video={version}#farm-video'
        seconds = int(clip["duration"] + 0.5)
        items.append(
            f'<li data-posted="{date.date().isoformat()}">'
            f'<a class="archive-clip" href="{html.escape(href, quote=True)}"{marker}>'
            '<span class="archive-still">'
            f'<img loading="lazy" src="{html.escape(clip["posters"]["farm"], quote=True)}" alt="">'
            f'<span class="archive-length"><svg class="icon fill" aria-hidden="true"><use href="#i-play"/></svg>'
            f'{seconds // 60}:{seconds % 60:02d}</span></span>'
            '<span class="archive-info">'
            f'<span class="archive-label">{caption}</span>'
            f'<strong>{html.escape(title)}</strong>{preview_html}</span></a></li>'
        )
    return "".join(items)


def _video_guidance(context: dict) -> str:
    indoor = {
        "heading": "실내에서 지내기도 하나요?",
        "body": "네. 야생 새에게서 병이 옮을 수 있는 시기엔 자연방사로 키우는 닭들도 잠시 실내에서 지내요.",
    }
    notice = context.get("indoor_notice")
    if isinstance(notice, dict) and all(isinstance(notice.get(key), str) and notice[key].strip() for key in ("heading", "body")):
        indoor = notice
    explanations = [
        indoor,
        {
            "heading": "왜 한쪽에 옹기종기 모여 있나요?",
            "body": "닭들은 여럿이 모여 모이를 먹곤 해요. 한 마리가 바닥을 쪼면 옆에 있던 닭도 슬그머니 다가오죠.",
        },
        {
            "heading": "부리로 깃털을 자꾸 만져요.",
            "body": "몸단장하는 중이에요. 빗으로 머리를 빗듯이 부리로 깃털을 하나씩 고르고 있어요.",
        },
        {
            "heading": "가만히 서 있는 닭은 쉬는 건가요?",
            "body": "그럴 때도 있어요. 발은 가만히 둔 채 고개만 돌려 주변을 살피기도 해요.",
        },
    ]
    return "".join(
        f'<article class="video-guide-item"><h4>{html.escape(item["heading"])}</h4><p>{html.escape(item["body"])}</p></article>'
        for item in explanations
    )


def render_report(code: str, analytics: dict, *, video: str = "") -> str:
    """Return page HTML; the legacy analytics argument is kept for route compatibility."""
    payload = build_report_data(code)
    template = Template(TEMPLATE_FILE.read_text(encoding="utf-8"))
    latest = payload["weeklyVideo"]
    video_settings = _read_video_context()
    clips = _archive_entries(latest, code)
    aliases = video_settings.get("previous_versions")
    if isinstance(aliases, dict):
        video = aliases.get(video, video)
    # Never use a URL parameter as a file path. Only published, deduplicated clips can be selected.
    weekly = next((clip for _, clip in clips if clip["version"] == video), latest)
    archived = weekly is not latest
    has_analysis = True
    if archived:
        has_analysis = _weekly_video(code, weekly) is not None
        payload["videoUrl"] = weekly["videos"]["farm"]
        payload["posterUrl"] = weekly["posters"]["farm"]
        payload["weeklyVideo"] = weekly if has_analysis else {
            "version": weekly["version"], "duration": weekly["duration"],
            "videos": {"farm": payload["videoUrl"]}, "posters": {"farm": payload["posterUrl"]},
        }
    context = _video_context(weekly, video_settings)
    story_origin, story = _video_story(weekly, context)
    archive_items = _archive_items(clips, weekly, video_settings)
    details = context["story"] if story_origin == "reviewed" else {}
    highlight = _number(details.get("start"))
    if not weekly or highlight is None or not 0 <= highlight < weekly["duration"]:
        highlight = None
    if weekly:
        weekly.pop("story", None)
        weekly.pop("archive", None)
    safe_json = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace("<", "\\u003c")
    duration = weekly["duration"] if weekly else 19.958
    moments = weekly.get("moments", []) if weekly else [
        {"time": time, "url": f"/assets/jcr-moment-{index}-v2.webp"}
        for index, time in enumerate((2, 10, 17), start=1)
    ]
    if not has_analysis:
        moments = []
    moments_html = []
    labels = details.get("scenes")
    if not isinstance(labels, list) or len(labels) != 3 or not all(_story_text(label, 25) for label in labels):
        labels = ("첫 장면", "중간쯤", "끝 무렵")
    for moment, label in zip(moments, labels):
        seconds = float(moment["time"])
        stamp = f"{int(seconds) // 60:02d}:{int(seconds) % 60:02d}"
        url = html.escape(moment["url"], quote=True)
        moments_html.append(
            f'<button type="button" data-seek="{seconds:g}">'
            f'<img src="{url}" alt="{stamp} 장면" loading="lazy">'
            f'<span><strong>{html.escape(label)}</strong><time>{stamp}</time>'
            '<svg class="icon fill"><use href="#i-play"/></svg></span></button>'
        )
    published = _video_date(weekly) if weekly else None
    updated = f"{published.month}월 {published.day}일" if published else ""
    story_label = "최신 영상" if weekly else "농장 소식"
    if archived:
        story_label = _story_text(context.get("collection"), 28) or f"{published.year}년 {published.month}월 {published.day}일에 올린 영상"
        updated = ""
    guide = _video_guidance(context) if context.get("indoor_notice") or story_origin == "fallback" else ""
    comparison = _story_text(details.get("comparison"), 140)
    if story_origin == "generated":
        comparison = _story_text(weekly.get("movementNote"), 180)
        if comparison and story["body"].endswith(comparison):
            story["body"] = story["body"].removesuffix(comparison).rstrip() or comparison
    # Chat crawlers read only the HTML, sometimes without a usable public Host header.
    origin = (os.getenv("RENDER_EXTERNAL_URL") or "https://eggtrace-82hy.onrender.com").rstrip("/")
    share_url = f"{origin}/p/{quote(code, safe='')}"
    if archived:
        share_url += f"?video={weekly['version']}"
    return template.substitute(
        share_url=html.escape(share_url, quote=True),
        share_image=html.escape(f"{origin}/assets/farm-friends/farm-preview-v1.jpg", quote=True),
        share_title="아이뽀컴퍼니 | 자연방사 유정란",
        share_description="달걀을 낳아 준 닭들은 어떻게 지낼까요? 농장에서 찍은 짧은 영상으로 만나 보세요.",
        product_code=html.escape(code, quote=True),
        report_json=safe_json,
        shop_title=html.escape(payload["productName"]),
        shop_options=_shop_options(payload["productName"], payload["productVariants"], payload["purchaseUrl"]),
        purchase_target=('href="#shop" aria-label="달걀 수량과 가격 보기"' if payload["productVariants"]
                         else _purchase_target(payload["purchaseUrl"])),
        purchase_label="구매하기" if payload["purchaseUrl"] else "상품 보기",
        video_url=html.escape(payload["videoUrl"], quote=True),
        video_poster_url=html.escape(payload["posterUrl"], quote=True),
        video_duration=f"{int(duration + 0.5)}초 영상",
        video_aspect="16 / 9",
        archive_items=archive_items,
        archive_hidden="" if archive_items else "hidden",
        latest_hidden="" if archived else "hidden",
        video_analysis_hidden="" if has_analysis else "hidden",
        video_guidance=guide,
        video_guide_hidden="" if guide else "hidden",
        video_comparison=html.escape(comparison),
        video_comparison_hidden="" if comparison else "hidden",
        video_story_label=html.escape(story_label),
        video_highlight=f'data-highlight="{highlight:g}"' if highlight is not None else "hidden",
        video_highlight_label=html.escape(_story_text(details.get("button"), 40) or "가장 바빴던 순간 보기"),
        video_story_origin=story_origin,
        video_story_title=html.escape(story.get("heading", "농장의 한때")),
        video_story_body=html.escape(story.get("body", "한 마리만 눈으로 따라가면 어디로 향하는지 더 잘 보여요.")),
        video_story_watch=html.escape(story.get("watch_for", "")),
        video_story_watch_hidden="" if story.get("watch_for") else "hidden",
        video_story_note=html.escape(story.get("note", "")),
        video_story_note_hidden="" if story.get("note") else "hidden",
        video_update=updated,
        video_update_hidden="" if updated else "hidden",
        video_moments="".join(moments_html),
    )
