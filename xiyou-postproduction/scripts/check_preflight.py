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
ABSENT = {"人物形象": "本批无出镜人物", "声音": "本批无人声"}
LINK = re.compile(r'(!?)\[[^\]\n]*\]\((?:<([^>\n]+)>|([^\s()]+))\)')
IMAGES = {".png", ".jpg", ".jpeg", ".webp"}
SOUNDS = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".aiff"}


def media_sha(path, sound):
    """限定本地静图和音频，避免空文件、坏图或全零音轨进入送审单。"""
    if path.suffix.lower() not in (SOUNDS if sound else IMAGES) or not path.is_file():
        raise ValueError(f"缺少本地{'样音' if sound else '图片'}或格式不支持 {path}")
    formats = "wav,mp3,mov,mp4,m4a,3gp,3g2,mj2,aac,flac,ogg,aiff" if sound else "png_pipe,jpeg_pipe,webp_pipe"
    cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-abort_on", "empty_output",
           "-protocol_whitelist", "file", "-format_whitelist", formats, "-i", str(path)]
    if sound:
        cmd += ["-map", "0:a:0", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1"]
    else:
        cmd += ["-map", "0:v:0", "-frames:v", "1", "-f", "null", "-"]
    result = subprocess.run(cmd, capture_output=True, timeout=45)
    if result.returncode or (sound and not any(result.stdout)):
        raise ValueError(f"文件无法正常解码或样音全静音 {path}")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inspect(sheet):
    text = sheet.read_text(encoding="utf-8-sig")
    if "〈" in text or "〉" in text:
        raise ValueError("先用实际内容替换确认单中的占位符")
    parts = re.split(r"^##[ \t]+(.+?)\s*$", text, flags=re.M)
    header = parts[0].strip()
    if not re.sub(r"^# .*$", "", header, flags=re.M).strip():
        raise ValueError("缺少本批回目、版本和镜号范围")
    if tuple(parts[1::2]) != SECTIONS:
        raise ValueError("请依次保留重要帧、人物形象、声音三个二级标题")
    records, cache = {}, {}
    for name, block in zip(SECTIONS, parts[2::2]):
        if name == "声音":
            block = block.split("\n---\n", 1)[0]
        block = block.strip()
        hashes = []
        if block != ABSENT.get(name):
            links = LINK.findall(block)
            if not links or len(links) != block.count("]("):
                raise ValueError(f"{name} 缺实际图音链接或链接格式错误，含空格的路径请用尖括号包住")
            for bang, bracketed, plain in links:
                if bool(bang) != (name != "声音"):
                    raise ValueError(f"{name} 图片须直接显示，样音用试听链接")
                file = unquote(bracketed or plain)
                if re.match(r"^(?:[a-zA-Z][\w+.-]*:|//)", file):
                    raise ValueError(f"{name} 只检查本地文件")
                path = (sheet.parent / Path(file).expanduser()).resolve()
                key = path, name == "声音"
                if key not in cache:
                    cache[key] = media_sha(*key)
                hashes.append(cache[key])
        payload = json.dumps([header, name, block, hashes], ensure_ascii=False).encode()
        records[name] = {"sha256": hashlib.sha256(payload).hexdigest(), "文件数": len(hashes),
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--snapshot", type=Path, help="新建本地待确认记录，拒绝覆盖旧记录")
    mode.add_argument("--record", type=Path, help="核对已据实填写的确认记录与实际文件")
    args = parser.parse_args()
    current = inspect(args.sheet)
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
    except (ValueError, OSError, AttributeError, subprocess.TimeoutExpired) as exc:
        sys.exit(f"送审检查未完成，请先处理 {exc}")
