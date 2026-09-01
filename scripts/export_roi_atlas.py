#!/usr/bin/env python3
"""Export reference-locked ROI evidence and an item-by-item review UI."""

from __future__ import annotations

import argparse
import html
import hashlib
import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from _audit_inventory import audit_inventory
from _paths import resolve_job_member

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

FAMILY_COLORS = (
    "#2563eb", "#7c3aed", "#d97706", "#dc2626", "#65a30d",
    "#0284c7", "#be123c", "#4b5563", "#0f766e", "#9333ea",
)
REVIEW_STATES = ("unresolved", "pass", "adjust", "split", "merge", "missing", "uncertain")

STATE_LABELS = {
    "unresolved": "尚未判断",
    "pass": "正确，可以继续",
    "adjust": "边界需要调整",
    "split": "混入了旁边对象，需要拆开",
    "merge": "这些部分本来属于同一对象，需要合并",
    "missing": "漏掉了一个对象或明显部分",
    "uncertain": "仅凭原图无法判断",
}

CONTEXT_LABELS = {"global": "全图", "legend": "图例"}


def family_color(value: object) -> str:
    family = str(value or "unclassified").encode("utf-8")
    digest = hashlib.sha256(family).digest()
    return FAMILY_COLORS[digest[0] % len(FAMILY_COLORS)]


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"expected a JSON object: {path}")
    return value


def root_context(value: object) -> str:
    return str(value or "global").split(".", 1)[0]


def font(size: int, *, bold: bool = False) -> ImageFont.ImageFont:
    candidates = [
        Path("C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf"),
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return ImageFont.truetype(str(candidate), size=size)
    return ImageFont.load_default()


def bbox_int(raw: object, width: int, height: int, padding: int = 0) -> tuple[int, int, int, int]:
    if not isinstance(raw, list) or len(raw) != 4:
        raise ValueError("bbox must be [x,y,width,height]")
    x, y, box_width, box_height = (float(value) for value in raw)
    left, top = max(0, math.floor(x) - padding), max(0, math.floor(y) - padding)
    right, bottom = min(width, math.ceil(x + box_width) + padding), min(height, math.ceil(y + box_height) + padding)
    if right <= left or bottom <= top:
        raise ValueError(f"invalid or empty bbox: {raw!r}")
    return left, top, right, bottom


def intersects(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def is_structural_container(item: dict[str, Any]) -> bool:
    return str(item.get("family")) in {"canvas", "panel", "frame"}


def target_mask_path(job: Path, item: dict[str, Any]) -> Path:
    declared = item.get("mask")
    value = str(declared) if declared else f"objects/{item['id']}/roi-mask.png"
    return resolve_job_member(job, value, "ROI mask path")


def needs_mask(item: dict[str, Any], neighbors: list[str]) -> bool:
    return bool(item.get("evidence_status") == "roi-mask-required" or neighbors)


def make_atlas(cards: list[dict[str, Any]], output: Path, *, title: str, columns: int) -> None:
    card_width, card_height, header_height = 320, 270, 70
    rows = max(1, math.ceil(len(cards) / columns))
    canvas = Image.new("RGB", (columns * card_width, header_height + rows * card_height), "#e5e7eb")
    draw = ImageDraw.Draw(canvas)
    draw.rectangle((0, 0, canvas.width, header_height), fill="#111827")
    draw.text((18, 10), title, fill="white", font=font(25, bold=True))
    draw.text((18, 42), "BOX = CONTEXT ONLY · MASK = TARGET ISOLATION", fill="#fbbf24", font=font(14, bold=True))
    for position, card in enumerate(cards):
        row, column = divmod(position, columns)
        x0, y0 = column * card_width + 8, header_height + row * card_height + 8
        x1, y1 = x0 + card_width - 16, y0 + card_height - 16
        draw.rounded_rectangle((x0, y0, x1, y1), radius=8, fill="white", outline="#9ca3af")
        crop = Image.open(card["crop_path"]).convert("RGB")
        crop.thumbnail((card_width - 32, 155), Image.Resampling.LANCZOS)
        canvas.paste(crop, (x0 + (card_width - 16 - crop.width) // 2, y0 + 8 + (155 - crop.height) // 2))
        draw.rectangle((x0 + 8, y0 + 8, x0 + 50, y0 + 36), fill=card["color"])
        draw.text((x0 + 14, y0 + 11), str(card["number"]), fill="white", font=font(17, bold=True))
        text_y = y0 + 169
        draw.text((x0 + 10, text_y), card["id"][:38], fill="#111827", font=font(14, bold=True))
        draw.text((x0 + 10, text_y + 22), card["label"][:42], fill="#374151", font=font(13))
        mask_text = "MASK PRESENT" if card["mask_exists"] else ("MASK REQUIRED" if card["mask_required"] else "MASK OPTIONAL")
        draw.text((x0 + 10, text_y + 44), mask_text, fill="#15803d" if card["mask_exists"] else "#b91c1c", font=font(13, bold=True))
        draw.text((x0 + 10, text_y + 65), f"neighbors: {len(card['neighbor_ids'])} · risks: {len(card['risk_flags'])}", fill="#6b7280", font=font(12))
    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output)


def make_overlay(reference: Image.Image, cards: list[dict[str, Any]], output: Path, title: str) -> None:
    header = 54
    overlay = Image.new("RGBA", (reference.width, reference.height + header), (255, 255, 255, 255))
    base = Image.alpha_composite(reference.convert("RGBA"), Image.new("RGBA", reference.size, (255, 255, 255, 72)))
    overlay.paste(base, (0, header))
    draw = ImageDraw.Draw(overlay)
    draw.rectangle((0, 0, overlay.width, header), fill=(17, 24, 39, 255))
    draw.text((14, 11), title, fill="white", font=font(22, bold=True))
    number_font = font(16, bold=True)
    for card in cards:
        left, top, right, bottom = card["raw_box"]
        top, bottom = top + header, bottom + header
        draw.rectangle((left, top, right, bottom), outline=card["color"], width=4)
        number = str(card["number"])
        text_box = draw.textbbox((0, 0), number, font=number_font)
        label_width = max(28, text_box[2] - text_box[0] + 12)
        label_top = max(header, top - 25)
        draw.rectangle((left, label_top, left + label_width, label_top + 25), fill=card["color"])
        draw.text((left + 6, label_top + 3), number, fill="white", font=number_font)
    output.parent.mkdir(parents=True, exist_ok=True)
    overlay.convert("RGB").save(output)


def component_html(components: object) -> str:
    if not isinstance(components, list) or not components:
        return "single editable leaf"
    rows = []
    for item in components:
        if not isinstance(item, dict):
            continue
        rows.append(f"<code>{html.escape(str(item.get('id')))}</code> — {html.escape(str(item.get('carrier')))} · bbox={html.escape(str(item.get('bbox', 'MISSING')))} · evidence={html.escape(str(item.get('evidence_status', 'MISSING')))}")
    return "<br>".join(rows)


def friendly_location(value: object) -> str:
    parts = str(value or "global").split(".")
    return " · ".join(CONTEXT_LABELS.get(part, part) for part in parts)


def friendly_label(value: object) -> str:
    return str(value or "未命名对象")


def friendly_ai_note(decision: dict[str, Any]) -> str:
    state = str(decision.get("decision") or "unresolved")
    if state == "pass":
        return "已检查：没有记录需要人工处理的边界问题。"
    if state == "uncertain":
        return "仅凭原图无法可靠确定完整边界，需要人工根据上下文判断。"
    if state in {"adjust", "split", "merge", "missing"}:
        return "已有审查意见，请根据原图上下文修正对象边界或对象拆分。"
    return "这项尚未完成判断；重点确认目标是否完整、是否误包含邻近对象。"


def review_context_box(raw_box: tuple[int, int, int, int], width: int, height: int, padding: int) -> tuple[int, int, int, int]:
    left, top, right, bottom = raw_box
    span = max(right - left, bottom - top)
    margin = max(padding, min(96, max(28, round(span * 0.5))))
    return max(0, left - margin), max(0, top - margin), min(width, right + margin), min(height, bottom + margin)


def checkerboard(size: tuple[int, int], tile: int = 12) -> Image.Image:
    canvas = Image.new("RGB", size, "#f8fafc")
    draw = ImageDraw.Draw(canvas)
    for y in range(0, size[1], tile):
        for x in range(0, size[0], tile):
            if (x // tile + y // tile) % 2:
                draw.rectangle((x, y, min(size[0], x + tile), min(size[1], y + tile)), fill="#e2e8f0")
    return canvas


def load_exact_mask(path: Path, raw_box: tuple[int, int, int, int], reference_size: tuple[int, int]) -> Image.Image | None:
    if not path.is_file():
        return None
    left, top, right, bottom = raw_box
    roi_size = (right - left, bottom - top)
    with Image.open(path) as opened:
        mask = opened.convert("L")
    if mask.size == reference_size:
        mask = mask.crop(raw_box)
    elif mask.size != roi_size:
        return None
    return mask.point(lambda value: 255 if value >= 128 else 0)


def save_review_visuals(
    reference: Image.Image,
    raw_box: tuple[int, int, int, int],
    context_box: tuple[int, int, int, int],
    target_mask: Path,
    output: Path,
    stem: str,
) -> dict[str, str]:
    visual_root = output / "review-visuals"
    for name in ("context", "selection", "isolated", "placement"):
        (visual_root / name).mkdir(parents=True, exist_ok=True)

    context = reference.crop(context_box).convert("RGB")
    context_marked = context.copy()
    context_draw = ImageDraw.Draw(context_marked)
    x0, y0 = raw_box[0] - context_box[0], raw_box[1] - context_box[1]
    x1, y1 = raw_box[2] - context_box[0] - 1, raw_box[3] - context_box[1] - 1
    context_draw.rectangle((x0, y0, x1, y1), outline="#f59e0b", width=4)
    context_path = visual_root / "context" / stem
    context_marked.save(context_path)

    mask = load_exact_mask(target_mask, raw_box, reference.size)
    if mask is None:
        return {"context": f"review-visuals/context/{stem}"}

    roi = reference.crop(raw_box).convert("RGB")
    outer = mask.filter(ImageFilter.MaxFilter(5))
    inner = mask.filter(ImageFilter.MinFilter(5))
    boundary = ImageChops.difference(outer, inner)

    selection = roi.convert("RGBA")
    red_layer = Image.new("RGBA", roi.size, (239, 68, 68, 0))
    red_layer.putalpha(mask.point(lambda value: 92 if value else 0))
    selection = Image.alpha_composite(selection, red_layer)
    cyan_layer = Image.new("RGBA", roi.size, (6, 182, 212, 0))
    cyan_layer.putalpha(boundary)
    selection = Image.alpha_composite(selection, cyan_layer).convert("RGB")
    selection_path = visual_root / "selection" / stem
    selection.save(selection_path)

    isolated = checkerboard(roi.size)
    isolated.paste(roi, (0, 0), mask)
    isolated_path = visual_root / "isolated" / stem
    isolated.save(isolated_path)

    context_mask = Image.new("L", context.size, 0)
    context_mask.paste(mask, (x0, y0))
    placement = Image.blend(context, Image.new("RGB", context.size, "white"), 0.18).convert("RGBA")
    green_layer = Image.new("RGBA", context.size, (34, 197, 94, 0))
    green_layer.putalpha(context_mask.point(lambda value: 100 if value else 0))
    placement = Image.alpha_composite(placement, green_layer).convert("RGB")
    placement_path = visual_root / "placement" / stem
    placement.save(placement_path)

    return {
        "context": f"review-visuals/context/{stem}",
        "selection": f"review-visuals/selection/{stem}",
        "isolated": f"review-visuals/isolated/{stem}",
        "placement": f"review-visuals/placement/{stem}",
    }


def html_report(cards: list[dict[str, Any]], outputs: dict[str, dict[str, str]], decisions: dict[str, dict[str, Any]], review_key: str) -> str:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for card in cards:
        groups[card["root_context"]].append(card)
    sections: list[str] = []
    context_order = sorted(groups, key=lambda value: (value not in {"global", "legend"}, value))
    for context in context_order:
        context_cards = groups.get(context, [])
        if not context_cards:
            continue
        rendered = []
        for card in context_cards:
            decision = decisions.get(card["id"], {})
            risks = "".join(f"<li>{html.escape(flag)}</li>" for flag in card["risk_flags"]) or "<li>未发现自动风险提示</li>"
            options = "".join(f'<option value="{state}">{html.escape(STATE_LABELS[state])}</option>' for state in REVIEW_STATES)
            visual = card["review_visuals"]
            if card["mask_exists"] and {"selection", "isolated", "placement"}.issubset(visual):
                visual_html = f'''<div class="views">
<figure><a href="{html.escape(visual['context'])}"><img src="{html.escape(visual['context'])}" alt="原图上下文"></a><figcaption><b>① 原图位置</b><span>黄色框是本次检查的对象范围</span></figcaption></figure>
<figure><a href="{html.escape(visual['selection'])}"><img src="{html.escape(visual['selection'])}" alt="AI 圈选边界"></a><figcaption><b>② AI 圈选</b><span>红色是选中区域，青色是边界</span></figcaption></figure>
<figure><a href="{html.escape(visual['isolated'])}"><img src="{html.escape(visual['isolated'])}" alt="单独抠出的对象"></a><figcaption><b>③ 单独对象</b><span>以后会依据这一块重建可编辑形状</span></figcaption></figure>
<figure><a href="{html.escape(visual['placement'])}"><img src="{html.escape(visual['placement'])}" alt="放回原图的效果"></a><figcaption><b>④ 放回检查</b><span>绿色部分应只覆盖目标，不应吃进邻居</span></figcaption></figure>
</div>'''
            else:
                visual_html = f'''<div class="views no-mask-view">
<figure><a href="{html.escape(visual['context'])}"><img src="{html.escape(visual['context'])}" alt="原图上下文"></a><figcaption><b>原图位置</b><span>黄色框是登记的对象范围</span></figcaption></figure>
<div class="not-needed"><b>这个对象不需要像素抠图</b><span>它属于面板、边框、文字或清晰的规则对象；只需确认黄色框指向了正确元素。</span></div>
</div>'''
            rendered.append(f'''<article class="card" id="{html.escape(card['id'])}" data-risk="{int(bool(card['risk_flags']))}">
<header class="card-head"><div><span class="number" style="background:{card['color']}">{card['number']}</span><div><h3>{html.escape(friendly_label(card['label']))}</h3><p>{html.escape(friendly_location(card['context']))}</p></div></div><span class="status-pill" data-id="{html.escape(card['id'])}"></span></header>
{visual_html}
<div class="review-box"><div class="ai-note"><b>为什么需要看这一项</b><span>{html.escape(friendly_ai_note(decision))}</span></div>
<div class="question"><b>请重点看第③和第④格：</b>这个对象是否完整，而且没有把旁边对象算进来？</div>
<div class="answer"><label>你的判断<select class="decision" data-id="{html.escape(card['id'])}">{options}</select></label><label>补充说明（可选）<textarea class="note" data-id="{html.escape(card['id'])}" placeholder="例如：红色头部应该属于右边对象"></textarea></label></div>
<details class="technical"><summary>技术详情（通常不用看）</summary><dl><dt>对象 ID</dt><dd>{html.escape(card['id'])}</dd><dt>表示方式</dt><dd>{html.escape(card['carrier'])}</dd><dt>坐标范围</dt><dd>{html.escape(card['bbox'])}</dd><dt>相邻对象</dt><dd>{html.escape(', '.join(card['neighbor_ids']) or '无')}</dd></dl><b>自动风险提示</b><ul>{risks}</ul><b>子部件</b><div>{component_html(card.get('components'))}</div></details>
</div></article>''')
        links = outputs[context]
        sections.append(f'''<section><h2>{html.escape(CONTEXT_LABELS.get(context, context))} · {len(context_cards)} 项</h2><p class="section-links"><a href="{links['overlay']}">查看整图区位图</a> · <a href="{links['atlas']}">查看全部缩略图</a></p><div class="grid">{"".join(rendered)}</div></section>''')
    def script_json(value: object) -> str:
        return (
            json.dumps(value, ensure_ascii=False)
            .replace("&", "\\u0026")
            .replace("<", "\\u003c")
            .replace(">", "\\u003e")
        )

    initial = script_json({card["id"]: decisions.get(card["id"], {"review_number": card["number"], "decision": "unresolved", "reviewer": "", "note": "", "updated_at": None}) for card in cards})
    storage_key = script_json(review_key)
    labels = script_json(STATE_LABELS)
    return f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>图件拆解审查</title><style>
:root{{--ink:#18212f;--muted:#64748b;--line:#dbe3ee;--paper:#fff;--bg:#eef2f7;--accent:#2563eb}}*{{box-sizing:border-box}}body{{font-family:"Microsoft YaHei","PingFang SC",Arial,sans-serif;margin:0;background:var(--bg);color:var(--ink)}}main{{max-width:1500px;margin:auto;padding:28px}}h1{{margin:0 0 8px;font-size:30px}}.lead{{margin:0;color:var(--muted);font-size:16px}}.guide{{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin:22px 0}}.guide div{{background:#fff;border:1px solid var(--line);border-radius:12px;padding:15px}}.guide b{{display:block;margin-bottom:5px}}.guide span{{color:var(--muted);font-size:14px}}.toolbar{{position:sticky;top:0;background:rgba(255,255,255,.96);padding:12px 16px;border:1px solid var(--line);border-radius:12px;z-index:10;display:flex;gap:14px;align-items:end;flex-wrap:wrap;box-shadow:0 8px 25px rgba(15,23,42,.08)}}.toolbar label{{font-size:13px;color:var(--muted)}}select,textarea,input,button{{font:inherit}}select,input{{display:block;margin-top:5px;padding:9px 11px;border:1px solid #cbd5e1;border-radius:8px;background:#fff}}button{{padding:10px 14px;border:0;border-radius:8px;background:var(--accent);color:#fff;cursor:pointer}}#summary{{margin-left:auto;padding:9px 0}}section{{margin-top:34px}}section h2{{margin-bottom:3px}}.section-links{{margin-top:0;font-size:14px}}a{{color:#0369a1}}.grid{{display:grid;grid-template-columns:1fr;gap:18px}}.card{{background:var(--paper);border:1px solid var(--line);border-radius:16px;overflow:hidden;box-shadow:0 4px 18px rgba(15,23,42,.05)}}.card-head{{display:flex;justify-content:space-between;align-items:center;padding:16px 18px;border-bottom:1px solid var(--line)}}.card-head>div{{display:flex;align-items:center}}.card-head h3{{margin:0;font-size:20px}}.card-head p{{margin:3px 0 0;color:var(--muted)}}.number{{display:inline-grid;place-items:center;color:#fff;min-width:42px;height:42px;border-radius:10px;margin-right:12px;font-weight:700}}.status-pill{{border-radius:999px;padding:7px 11px;font-size:13px;font-weight:700;background:#e2e8f0}}.status-pill.pass{{background:#dcfce7;color:#166534}}.status-pill.uncertain,.status-pill.unresolved{{background:#fef3c7;color:#92400e}}.status-pill.problem{{background:#fee2e2;color:#991b1b}}.views{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:1px;background:var(--line)}}figure{{margin:0;background:#f8fafc;min-width:0}}figure img{{display:block;width:100%;height:230px;object-fit:contain;background:#fff}}figcaption{{padding:10px 12px;background:#fff;min-height:68px}}figcaption b,figcaption span{{display:block}}figcaption span{{color:var(--muted);font-size:13px;margin-top:3px}}.not-needed{{grid-column:span 3;display:grid;place-content:center;padding:30px;text-align:center;background:#f8fafc}}.not-needed span{{color:var(--muted);margin-top:6px}}.review-box{{padding:16px 18px}}.ai-note{{display:flex;gap:12px;padding:12px 14px;background:#f8fafc;border-radius:10px}}.ai-note b{{white-space:nowrap}}.ai-note span{{color:#475569}}.question{{font-size:17px;margin:16px 0 10px}}.answer{{display:grid;grid-template-columns:minmax(260px,420px) 1fr;gap:14px;align-items:start}}.answer label{{font-weight:700}}.answer select,.answer textarea{{width:100%;margin-top:6px;padding:10px;border:1px solid #cbd5e1;border-radius:8px;background:#fff}}.answer textarea{{min-height:70px;resize:vertical}}.technical{{margin-top:13px;color:var(--muted);font-size:13px}}.technical summary{{cursor:pointer}}dl{{display:grid;grid-template-columns:90px 1fr;gap:3px 8px}}dt{{color:#64748b}}dd{{margin:0;overflow-wrap:anywhere}}code{{font-size:12px}}.hidden{{display:none}}@media(max-width:1000px){{.views{{grid-template-columns:repeat(2,1fr)}}.not-needed{{grid-column:span 1}}.guide{{grid-template-columns:1fr}}}}@media(max-width:640px){{main{{padding:14px}}.views,.answer{{grid-template-columns:1fr}}figure img{{height:200px}}#summary{{margin-left:0;width:100%}}}}
</style></head><body><main>
<h1>图件拆解审查</h1><p class="lead">你不需要理解 mask、坐标或算法，只判断“对象有没有认错、切多、切少”。页面默认只显示需要你判断的项目。</p>
<div class="guide"><div><b>先看 ① 原图位置</b><span>确认黄色框指向了正确对象。</span></div><div><b>再看 ③ 单独对象</b><span>确认形状完整，没有把邻居一起抠进来。</span></div><div><b>最后看 ④ 放回检查</b><span>绿色覆盖应该与目标重合；重叠处按结构含义判断。</span></div></div>
<div class="toolbar"><label>显示哪些项目<select id="filter"><option value="needs-human" selected>只看需要我判断的</option><option value="all">查看全部</option><option value="pass">AI 已确认</option><option value="risk">存在自动风险提示</option></select></label><label>审查人（可选）<input id="reviewer" placeholder="你的名字"></label><button id="export">导出审查结果</button><b id="summary"></b></div>
{''.join(sections)}
<script>const defaults={initial};const stateLabels={labels};const storageKey={storage_key};let stored={{}};try{{stored=JSON.parse(localStorage.getItem(storageKey)||'{{}}')}}catch(e){{stored={{}}}}const data={{...defaults,...stored}};const reviewer=document.getElementById('reviewer');reviewer.value=localStorage.getItem(storageKey+'-reviewer')||'';function save(){{localStorage.setItem(storageKey,JSON.stringify(data));localStorage.setItem(storageKey+'-reviewer',reviewer.value);refresh()}}document.querySelectorAll('.decision').forEach(el=>{{const item=data[el.dataset.id]||defaults[el.dataset.id];el.value=item.decision;el.onchange=()=>{{item.decision=el.value;item.reviewer=reviewer.value;item.updated_at=new Date().toISOString();save()}}}});document.querySelectorAll('.note').forEach(el=>{{const item=data[el.dataset.id]||defaults[el.dataset.id];el.value=item.note||'';el.onchange=()=>{{item.note=el.value;item.reviewer=reviewer.value;item.updated_at=new Date().toISOString();save()}}}});reviewer.onchange=save;const filter=document.getElementById('filter');filter.onchange=refresh;function refresh(){{let counts={{}};Object.values(data).forEach(v=>counts[v.decision]=(counts[v.decision]||0)+1);const waiting=Object.entries(counts).filter(([k])=>k!=='pass').reduce((n,[,v])=>n+v,0);document.getElementById('summary').textContent=`AI 已确认 ${{counts.pass||0}} 项 · 需要你判断 ${{waiting}} 项`;document.querySelectorAll('.card').forEach(card=>{{const d=data[card.id].decision;const show=filter.value==='all'||(filter.value==='needs-human'&&d!=='pass')||(filter.value==='pass'&&d==='pass')||(filter.value==='risk'&&card.dataset.risk==='1');card.classList.toggle('hidden',!show);const badge=card.querySelector('.status-pill');badge.textContent=stateLabels[d]||d;badge.className='status-pill '+(d==='pass'?'pass':(d==='uncertain'||d==='unresolved'?d:'problem'))}})}}document.getElementById('export').onclick=()=>{{const payload={{schema_version:1,reviewer:reviewer.value,exported_at:new Date().toISOString(),items:Object.entries(data).map(([id,v])=>({{id,...v}}))}};const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([JSON.stringify(payload,null,2)],{{type:'application/json'}}));a.download='roi-decisions.json';a.click()}};refresh();</script></main></body></html>'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Export ROI crops, target-mask status, risk flags, and a review UI.")
    parser.add_argument("job_dir")
    parser.add_argument("--ledger", help="legacy decomposition ledger; defaults to canonical object-inventory.json")
    parser.add_argument("--output-dir", default="qa/roi-review")
    parser.add_argument("--padding", type=int, default=12)
    parser.add_argument("--columns", type=int, default=4)
    parser.add_argument("--decisions", help="optional reviewed decisions JSON, relative to the job directory")
    args = parser.parse_args()
    job = Path(args.job_dir).expanduser().resolve()
    output = resolve_job_member(job, args.output_dir, "ROI output directory")
    ledger, inventory_source = audit_inventory(job, args.ledger)
    reference_path = resolve_job_member(job, str(ledger.get("reference", "reference.png")), "reference path")
    reference = Image.open(reference_path).convert("RGB")
    instances = ledger.get("instances")
    if not isinstance(instances, list) or not instances:
        raise ValueError("ledger has no instances")
    output.mkdir(parents=True, exist_ok=True)
    crops_dir = output / "crops"
    crops_dir.mkdir(parents=True, exist_ok=True)
    normalized, seen_numbers = [], set()
    for index, item in enumerate(instances, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"instances[{index - 1}] must be an object")
        number = int(item.get("review_number", index))
        if number in seen_numbers:
            raise ValueError(f"duplicate review_number: {number}")
        seen_numbers.add(number)
        normalized.append((number, item, bbox_int(item.get("bbox"), reference.width, reference.height)))
    cards = []
    for number, item, raw_box in normalized:
        item_id = str(item["id"])
        neighbors = [
            str(other[1]["id"])
            for other in normalized
            if other[1] is not item
            and not is_structural_container(item)
            and not is_structural_container(other[1])
            and intersects(raw_box, other[2])
        ]
        required, target_mask = needs_mask(item, neighbors), target_mask_path(job, item)
        risks = []
        if neighbors: risks.append(f"bbox overlaps {len(neighbors)} registered ROI(s)")
        if raw_box[0] == 0 or raw_box[1] == 0 or raw_box[2] == reference.width or raw_box[3] == reference.height: risks.append("ROI touches reference edge")
        components = item.get("components")
        if isinstance(components, list) and any(isinstance(c, dict) and ("bbox" not in c or "z_index" not in c or "evidence_status" not in c) for c in components): risks.append("component metadata incomplete")
        if required and not target_mask.is_file(): risks.append("required target mask missing")
        padded = bbox_int(item.get("bbox"), reference.width, reference.height, max(0, args.padding))
        filename = f"{number:03d}-{item_id}.png"
        crop_path = crops_dir / filename
        reference.crop(padded).save(crop_path)
        context_box = review_context_box(raw_box, reference.width, reference.height, max(0, args.padding))
        review_visuals = save_review_visuals(reference, raw_box, context_box, target_mask, output, filename)
        mask_rel = target_mask.relative_to(output).as_posix() if target_mask.is_file() and output in target_mask.parents else target_mask.as_uri() if target_mask.is_file() else ""
        cards.append({"number": number, "id": item_id, "label": str(item.get("label") or item_id), "context": str(item.get("context") or "global"), "root_context": root_context(item.get("context")), "family": str(item.get("family") or "unclassified"), "carrier": str(item.get("carrier") or "unresolved"), "bbox": ",".join(str(v) for v in item.get("bbox", [])), "raw_box": raw_box, "components": components, "color": family_color(item.get("family")), "crop_path": str(crop_path), "crop_rel": f"crops/{filename}", "review_visuals": review_visuals, "neighbor_ids": neighbors, "risk_flags": risks, "mask_required": required, "mask_exists": target_mask.is_file(), "mask_rel": mask_rel})
    cards.sort(key=lambda card: card["number"])
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for card in cards: grouped[card["root_context"]].append(card)
    outputs = {}
    for context, context_cards in grouped.items():
        atlas_name, overlay_name = f"atlas-{context}.png", f"overlay-{context}.png"
        make_atlas(context_cards, output / atlas_name, title=f"{context.upper()} ROI atlas — {len(context_cards)} instances", columns=max(1, args.columns))
        make_overlay(reference, context_cards, output / overlay_name, f"{context.upper()} ROI overlay — stable review numbers")
        outputs[context] = {"atlas": atlas_name, "overlay": overlay_name}
    decisions_path = Path(args.decisions).expanduser().resolve() if args.decisions else output / "ai-roi-decisions.json"
    decisions_payload = load_json(decisions_path) if decisions_path.is_file() else {"items": []}
    decisions = {str(item.get("id")): item for item in decisions_payload.get("items", []) if isinstance(item, dict)}
    template_items = [decisions.get(c["id"], {"number": c["number"], "id": c["id"], "decision": "unresolved", "reviewer": "", "note": "", "updated_at": None}) for c in cards]
    unresolved = sum(decisions.get(c["id"], {}).get("decision") != "pass" for c in cards)
    missing_masks = sum(c["mask_required"] and not c["mask_exists"] for c in cards)
    manifest = {"schema_version": 2, "reference": str(reference_path), "inventory_source": inventory_source, "status": "review_required" if unresolved or missing_masks else "pass", "instance_count": len(cards), "unresolved_count": unresolved, "required_mask_missing_count": missing_masks, "items": [{"number": c["number"], "id": c["id"], "crop": c["crop_rel"], "bbox": c["bbox"], "context": c["context"], "neighbor_ids": c["neighbor_ids"], "risk_flags": c["risk_flags"], "mask_required": c["mask_required"], "mask_exists": c["mask_exists"]} for c in cards]}
    (output / "roi-review.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output / "review-template.json").write_text(json.dumps({"schema_version": 1, "items": template_items}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    review_key = f"roi-review-v4-{decisions_path.stat().st_mtime_ns if decisions_path.is_file() else 'unresolved'}"
    (output / "index.html").write_text(html_report(cards, outputs, decisions, review_key), encoding="utf-8")
    print(f"Exported {len(cards)} ROI contexts: {output}")
    print(f"Required masks currently missing: {manifest['required_mask_missing_count']}")
    print(f"Review index: {output / 'index.html'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
