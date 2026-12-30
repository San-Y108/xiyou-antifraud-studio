#!/usr/bin/env python3
"""对照本批 Markdown 和本地图片、样音，检查三项送审记录。不会批准、提交或调用生成服务。"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote


SECTIONS = ("重要帧", "人物形象", "声音")
ABSENT = {"人物形象": "仅出声", "声音": "不发声"}
LINK = re.compile(r'(!?)\[([^\]\n]*)\]\((?:<([^>\n]+)>|([^\s()]+))\)')
IMAGES = {".png", ".jpg", ".jpeg", ".webp"}
SOUNDS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".aiff"}


def media_sha(path, sound):
    """限定本地静图和音频，避免空文件、坏图或全零音轨进入送审单。"""
    if path.suffix.lower() not in (SOUNDS if sound else IMAGES) or not path.is_file():
        raise ValueError(f"缺少本地{'样音' if sound else '图片'}或格式不支持 {path}")
    formats = "wav,mp3,mov,mp4,m4a,3gp,3g2,mj2,aac,flac,ogg,aiff" if sound else "png_pipe,jpeg_pipe,webp_pipe"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output",
           "-protocol_whitelist", "file", "-format_whitelist", formats]
    # 静帧只读指定文件。某些 FFmpeg 版本会将单张 JPEG 自动识别为 image2 序列。
    if not sound:
        codec = {".png": "png_pipe", ".webp": "webp_pipe"}.get(path.suffix.lower(), "jpeg_pipe")
        cmd += ["-f", codec]
    cmd += ["-i", str(path)]
    if sound:
        cmd += ["-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1"]
    else:
        cmd += ["-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, timeout=45)
    if result.returncode or (sound and not any(result.stdout)):
        raise ValueError(f"文件无法正常解码或样音全静音 {path}")
    with path.open("rb") as stream:
        return hashlib.sha256(stream.read()).hexdigest()


def cast_index():
    """有系列索引时校对别名和已知图音。独立安装可仅做版式与文件核对。"""
    source = Path(__file__).resolve().parents[1] / "assets/角色库/复用清单.json"
    if not source.is_file():
        return {}, {}, {}
    index = json.loads(source.read_text(encoding="utf-8-sig"))
    owners = {}
    for name, item in index["roles"].items():
        for asset in (item.get("images", []) + item.get("samples", []) +
                      item.get("takes", []) + ([item["reference"]] if item.get("reference") else [])):
            if asset.get("use") == "合板" or not asset.get("current", True):
                # 合照和旧声可以留作内部参考，不能充当单人图或本期定声。
                owners[asset["sha256"]] = None
            else:
                owners.setdefault(asset["sha256"], set())
                if owners[asset["sha256"]] is not None:
                    owners[asset["sha256"]].add(name)
    return index["alias"], index["roles"], owners


def archive_owners(root, aliases, roles, owners):
    """另核对本机留存的单人图、剧照和干声，不把旧声或合照当作本期单人素材。"""
    for file in (root / "人物").glob("*/版本/*.json"):
        data = file.read_bytes()
        if hashlib.sha256(data).hexdigest() != file.stem:
            raise ValueError(f"本机图音留档记录有变化 {file.name}")
        row = json.loads(data)
        name = aliases.get(row["角色"], row["角色"])
        selected = roles.get(name, {}).get("voice_id")
        for field in ("图", "音"):
            if field not in row:
                continue
            asset = row[field]
            stamp = asset["sha256"]
            if row["类别"] == "合照原件" or (field == "音" and selected and asset["编号"] != selected):
                owners[stamp] = None
            elif owners.setdefault(stamp, set()) is not None:
                owners[stamp].add(name)


def inspect(sheet, archive=None):
    text = sheet.read_text(encoding="utf-8-sig")
    if "〈" in text or "〉" in text:
        raise ValueError("先用实际内容替换确认单中的占位符")
    parts = re.split(r"^##[ \t]+(.+?)[ \t]*$", text, flags=re.M)
    header = parts[0].strip()
    if not re.sub(r"^# .*$", "", header, flags=re.M).strip():
        raise ValueError("缺少本批回目、版本和镜号范围")
    if parts[1::2] != ["重要帧", "人物与声音"]:
        raise ValueError("按模板先放重要帧，再在「人物与声音」中逐人展示本人的图和声音")
    aliases, roles, owners = cast_index()
    if archive is None:
        base = Path(__file__).resolve().parents[1] if roles else Path.cwd()
        archive = base / "制片管理/角色留档"
    archive_owners(archive, aliases, roles, owners)
    records, cache, used = {}, {}, {}
    groups = {key: [] for key in SECTIONS}

    def add(section, block, role=""):
        block = block.strip()
        hashes = []
        sound = section == "声音"
        if block != ABSENT.get(section):
            links = LINK.findall(block)
            if not links or len(links) != block.count("]("):
                raise ValueError(f"{role} {section} 缺实际图音链接或链接格式错误，含空格的路径请用尖括号包住")
            for bang, label, bracketed, plain in links:
                if bool(bang) == sound:
                    raise ValueError(f"{role} {section} 图片须直接显示，样音用试听链接")
                if role and re.split(r"[ ·｜|]", label.strip(), maxsplit=1)[0] != ("试听" if sound else "") + role:
                    raise ValueError(f"{role} 的图音标签须用本人姓名，样音写「试听{role} · 版本」")
                file = unquote(bracketed or plain)
                if re.match(r"^(?:[a-zA-Z][\w+.-]*:|//)", file):
                    raise ValueError(f"{section} 只检查本地文件")
                path = (sheet.parent / Path(file).expanduser()).resolve()
                key = path, sound
                if key not in cache:
                    cache[key] = media_sha(*key)
                digest = cache[key]
                if role:
                    identity = aliases.get(role, role)
                    if digest in owners and owners[digest] != {identity}:
                        raise ValueError(f"{role} 的{section}与系列档案不符，检查串角、合照或旧声")
                    if used.setdefault(digest, role) != role:
                        raise ValueError(f"{role} 与 {used[digest]} 共用了同一个文件，请逐人分开")
                hashes.append(digest)
            if role and sound:
                if not block.split("[", 1)[0].strip():
                    raise ValueError(f"{role} 请在试听链接前说明声线编号与状态")
                selected = roles.get(aliases.get(role, role), {}).get("voice_id")
                if selected and not re.search(r"(?<![\w-])" + re.escape(selected) + r"(?![\w-])",
                                              block.split("[", 1)[0]):
                    raise ValueError(f"{role} 需标出已定声线 {selected}，改选时保留原声对照")
        groups[section].append((role, block, hashes))

    add("重要帧", parts[2])
    cards, _, footer = parts[4].partition("\n---\n")
    if "](" in footer or re.search(r"^###\s|\*\*(形象|声音)\*\*", footer, flags=re.M):
        raise ValueError("全部图音与角色须放在确认请求上方")
    if cards.strip() != "本批无出镜人物且无人声":
        chunks = re.split(r"^###[ \t]+(.+?)[ \t]*$", cards, flags=re.M)
        if chunks[0].strip() or len(chunks) < 3:
            raise ValueError("每人使用独立的三级标题，角色不得混排")
        seen = set()
        for name, card in zip(chunks[1::2], chunks[2::2]):
            name = name.strip()
            identity = aliases.get(name, name)
            if not name or identity in seen or re.search(r"[、,，/＋+&|｜]", name):
                raise ValueError(f"一个角色只列一次，请检查 {name}")
            seen.add(identity)
            sections = re.split(r"^\*\*(形象|声音)\*\*", card, flags=re.M)
            if sections[0].strip() or sections[1::2] != ["形象", "声音"]:
                raise ValueError(f"{name} 须先放本人形象，再放本人声音")
            if [s.strip() for s in sections[2::2]] == list(ABSENT.values()):
                raise ValueError(f"{name} 既未出镜也无声音，请检查")
            for section, block in zip(SECTIONS[1:], sections[2::2]):
                add(section, block, name)

    for name, group in groups.items():
        payload = json.dumps([header, name, group], ensure_ascii=False).encode()
        records[name] = {"sha256": hashlib.sha256(payload).hexdigest(),
                         "文件数": sum(len(item[2]) for item in group),
                         "状态": "待确认", "确认依据": ""}
    return records


def compare(current, saved):
    pending = {}
    for name in SECTIONS:
        prior = saved.get(name, {})
        reason = prior.get("确认依据")
        if prior.get("sha256") != current[name]["sha256"]:
            pending[name] = "未送审或批次、说明、图音已变"
        elif (prior.get("状态") != "已确认" or not isinstance(reason, str)
              or reason.strip() in {"", "待确认", "未确认", "待填", "无", "-"}):
            pending[name] = "缺用户明确确认记录"
    return pending


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", type=Path, help="依照模板填写的开拍前确认单.md")
    parser.add_argument("--archive", type=Path, help="可指定本项目的本机角色留档目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--snapshot", type=Path, help="新建本地待确认记录，拒绝覆盖旧记录")
    mode.add_argument("--record", type=Path, help="核对已据实填写的确认记录与实际文件")
    args = parser.parse_args()
    current = inspect(args.sheet, args.archive)
    if args.record:
        saved = json.loads(args.record.read_text(encoding="utf-8-sig"))
        pending = compare(current, saved)
        print(json.dumps({"需核对": pending, "记录齐备": not pending}, ensure_ascii=False, indent=2))
        print("主会话仍须核实用户原话、覆盖范围、实际提交素材与费用授权。")
        return 2 if pending else 0
    report = json.dumps(current, ensure_ascii=False, indent=2)
    if args.snapshot:
        dest = args.snapshot.resolve()
        if dest.suffix != ".json" or {"成片", "前期"}.intersection(dest.parts):
            raise ValueError("仅在制片工作目录新建独立 JSON 记录，不能写入前期或成片目录")
        with args.snapshot.open("x", encoding="utf-8") as out:
            out.write(report + "\n")
    print(report)
    print("仅检查送审材料，三项尚待用户确认。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError, AttributeError, KeyError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"送审检查未完成，请先处理 {exc}")
