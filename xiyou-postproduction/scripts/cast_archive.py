#!/usr/bin/env python3
"""立即保存单人造型或干声。保留每版原件，按人物查找，不写入正式定声或批复。"""
import argparse
from collections import defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from check_preflight import cast_index, media_sha

SKILL = Path(__file__).resolve().parents[1]
STUDIO = SKILL.parent
INDEX = SKILL / "assets/角色库/复用清单.json"
DEFAULT = (SKILL if INDEX.is_file() else Path.cwd()) / "制片管理/角色留档"
PREVIEW = "逐人看图试听.md"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def safe(text):
    if not text or text in (".", "..") or re.search(r'[/\\<>\x00-\x1f#\[\]*|]', text):
        raise ValueError("请使用明确的单个角色名、形态及版本，勿使用路径或格式标记")
    return text


def put(path, data):
    """同内容重复入库沿用原件。并行写入也不会替换已有文件。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        tmp = Path(temp.name)
        temp.write(data)
    try:
        try:
            os.link(tmp, path)
        except FileExistsError:
            pass
        if path.read_bytes() != data:
            raise ValueError(f"已有留档不符，保留原件并检查 {path}")
    finally:
        tmp.unlink()


def records(root, role=None, verify=False):
    folders = [root / "人物" / safe(role)] if role else (root / "人物").glob("*")
    for folder in sorted(folders):
        for path in sorted((folder / "版本").glob("*.json")):
            if digest(path.read_bytes()) != path.stem:
                raise ValueError(f"记录已变 {path}")
            entry = read(path)
            if entry["角色"] != folder.name or not any(k in entry for k in ("图", "音")):
                raise ValueError(f"人物目录与记录不符 {path}")
            for key in ("图", "音"):
                item = entry.get(key)
                if not item:
                    continue
                copy = root / item["文件"]
                if (copy.parent != folder / "原件" or copy.stem != item["sha256"]
                        or not copy.is_file() or copy.is_symlink()):
                    raise ValueError(f"留档路径不符 {copy}")
                if verify and media_sha(copy, key == "音") != item["sha256"]:
                    raise ValueError(f"原件已变 {copy}")
            yield entry


def archive(root, role, look, origin, photo=None, audio=None, voice_id=None, kind="候选", note=""):
    aliases, roles, known = cast_index()
    name = safe(aliases.get(role.strip(), role.strip()))
    if re.search(r"[、,，/＋+&]", name):
        raise ValueError("每次只留一个角色，合照只在来源中列人名")
    if not photo and not audio:
        raise ValueError("至少需要一个本地文件")
    if bool(audio) != bool(voice_id):
        raise ValueError("样音和对应完整编号一同提供")
    if kind not in ("候选", "剧照", "识别特写", "合照原件") or (kind in ("合照原件", "识别特写") and audio):
        raise ValueError("原始合照和识别特写只存图片，样音按对应角色单独留档")
    if not origin.strip() or any(c in origin or c in note for c in ("\n", "\r", "](")):
        raise ValueError("注明来源回目、版本及镜号")
    fixed = roles.get(name, {}).get("voice_id")
    if voice_id and fixed and fixed != voice_id and kind != "剧照":
        raise ValueError(f"{name} 已定声 {fixed}，请核对来源，不能另定")
    entry = {"角色": name, "形态": safe(look), "来源": origin, "类别": kind, "说明": note}
    folder = root / "人物" / name
    files = []
    used = {r[k]["sha256"]: r["角色"] for r in records(root)
            for k in ("图", "音") if k in r and r["类别"] != "合照原件"}
    for key, media in (("图", photo), ("音", audio)):
        if not media:
            continue
        path = Path(media).resolve()
        stamp = media_sha(path, key == "音")
        if kind != "合照原件":
            if stamp in known and known[stamp] != {name}:
                raise ValueError("图音不属于此人或为合照、旧声，请核对档案")
            if stamp in used and used[stamp] != name:
                raise ValueError(f"此文件已归 {used[stamp]}，请检查身份")
        dest = folder / "原件" / (stamp + path.suffix.lower())
        entry[key] = {"文件": str(dest.relative_to(root)), "原名": path.name, "sha256": stamp}
        if key == "音":
            entry[key]["编号"] = safe(voice_id)
        data = path.read_bytes()
        if digest(data) != stamp:
            raise ValueError("来源在复制时已变化")
        files.append((dest, data))
    for path, data in files:
        put(path, data)
    data = (json.dumps(entry, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    target = folder / "版本" / (digest(data) + ".json")
    put(target, data)
    return target


def catalog(root):
    """正式参考在前。待选项始终独立，存在合照时不把群像用作单人图。"""
    aliases, roles, owners = cast_index()
    if INDEX.is_file():
        index = read(INDEX)
        for field, src in (("voiceRevision", SKILL / "assets/声线库/已确认.json"),
                           ("castRevision", INDEX.with_name("登记.json"))):
            if index[field] != digest(src.read_bytes()):
                raise ValueError("系列索引与登记版本不同，先核对角色及定声来源")
    saved = defaultdict(list)
    for entry in records(root, verify=True):
        if entry["类别"] != "合照原件":
            saved[aliases.get(entry["角色"], entry["角色"])].append(entry)
    out = ["# 《真假西游记》逐人看图试听", "",
           "同一人物的造型和独立样音放在一起。点图片可看原图，点试听听本人干声。剧照仅供辨认，未选声音保留在当集。此页只供查档。", ""]
    groups = []
    confirmed = 0
    for role in list(roles) + sorted(set(saved) - set(roles)):
        item = roles.get(role, {})
        pictures = [p for p in item.get("images", []) if p["use"] == "单人"]
        references = [r for r in saved.get(role, []) if r["类别"] == "识别特写"]
        if not pictures and not references:
            pictures = [p for p in item.get("images", []) if p["use"] == "识别"][:1]
        if item.get("voice_id") and ((not pictures and not references) or not item.get("samples")):
            raise ValueError(f"{role} 需要可辨认本人图和独立试听")
        if not pictures and not any("图" in r for r in saved.get(role, [])):
            continue
        groups.append(role)
        out.extend([f"## {role}", ""])
        if pictures or references:
            label = "本人识别图，仅供认人" if references or pictures[0]["use"] == "识别" else "系列造型"
            out.extend([f"**{label}**　{item.get('look', '')}".rstrip(), ""])
        for p in pictures:
            path = STUDIO / p["path"]
            if media_sha(path, False) != p["sha256"] or owners[p["sha256"]] != {role}:
                raise ValueError(f"{role} 形象与登记不符")
            label = "剧照识别" if p["use"] == "识别" else p["note"]
            out.extend([f"![{role} · {label}]({link(path, root)})", ""])
        for r in references:
            out.extend([f"![{role} · 识别特写]({link(root/r['图']['文件'], root)})", ""])
        if item.get("voice_id"):
            sample = item["samples"][0]
            path = STUDIO / sample["path"]
            if media_sha(path, True) != sample["sha256"] or owners[sample["sha256"]] != {role}:
                raise ValueError(f"{role} 试听与登记不符")
            out.extend([f"**系列定声**　{item['voice_id']}　[试听{role} · {sample.get('emotion') or '定声'}]({link(path, root)})",
                        "", "「" + sample["text"] + "」", ""])
            confirmed += 1
        elif pictures or references:
            out.extend(["暂无系列定声。", ""])
        entries = saved.get(role, [])
        paired = {r["图"]["sha256"] for r in entries if "图" in r and "音" in r}
        for r in sorted(entries, key=lambda x: (x["类别"] != "候选", x["形态"], x["来源"])):
            if r["类别"] == "识别特写" or ("图" not in r and not (pictures or references)):
                continue
            if "图" in r and "音" not in r and r["图"]["sha256"] in paired:
                continue
            stage = "待确认" if r["类别"] == "候选" else "往集剧照"
            out.extend([f"**{stage} · {r['形态']}**　{r['来源']}", ""])
            if r["说明"]:
                out.extend([r["说明"], ""])
            if "图" in r:
                out.extend([f"![{role} · {r['形态']}]({link(root/r['图']['文件'], root)})", ""])
            if "音" in r:
                status = "当集用声，未定为系列声线" if r["类别"] == "剧照" else "候选，待确认"
                if r["音"]["编号"] == item.get("voice_id"):
                    status = "本集同一声线"
                elif item.get("voice_id"):
                    status = "历史用声，仅供追溯，后续沿用本人的系列定声"
                out.extend([f"[试听{role} · {r['形态']}]({link(root/r['音']['文件'], root)})　{status}　{r['音']['编号']}", ""])
            elif not item.get("voice_id"):
                out.extend(["本版仅留形象，暂无对应定声。", ""])
    out[2:2] = [f"共 {len(groups)} 位有图角色，{confirmed} 位已有系列定声。", "",
                "　·　".join(f"[{name}](#{name})" for name in groups), ""]
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=root, mode="w", encoding="utf-8", delete=False) as tmp:
        tmp.write("\n".join(out).rstrip() + "\n")
    os.replace(tmp.name, root / PREVIEW)
    return len(groups), confirmed


def link(path, root):
    return "<" + os.path.relpath(path, root).replace("%", "%25").replace("#", "%23") + ">"


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--archive", type=Path, default=DEFAULT, help="本机系列留档目录")
    mode = cmd.add_mutually_exclusive_group(required=True)
    mode.add_argument("--role", help="角色名或已登记别名")
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--preview", action="store_true")
    cmd.add_argument("--look", help="造型或形态")
    cmd.add_argument("--source", help="来源回目、版本和镜号")
    cmd.add_argument("--image", type=Path)
    cmd.add_argument("--audio", type=Path)
    cmd.add_argument("--voice-id")
    cmd.add_argument("--kind", choices=("候选", "剧照", "识别特写", "合照原件"), default="候选")
    cmd.add_argument("--note", default="")
    a = cmd.parse_args()
    root = a.archive.resolve()
    if a.role:
        if not a.look or not a.source:
            cmd.error("保存时须写明 --look 和 --source")
        print(archive(root, a.role, a.look, a.source, a.image, a.audio, a.voice_id, a.kind, a.note))
    elif a.preview:
        count, fixed = catalog(root)
        print(f"{count} 位有图，{fixed} 位有系列定声。{root / PREVIEW}")
    else:
        print(f"已核对 {len(list(records(root, verify=True)))} 份独立留档。")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"留档检查未完成，请核对 {exc}")
