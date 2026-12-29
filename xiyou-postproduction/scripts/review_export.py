#!/usr/bin/env python3
"""从 30 fps 西游成片复听同角各句，或按含片头帧号放大检查口部、手机、纸面。只写新目录。"""
import argparse
from collections import defaultdict
import csv
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import wave

from voice_render import LIB, voice_name

SR = 48000
FPS = 30


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def positions(path, offset):
    if path.suffix.lower() == ".csv":
        if offset:
            raise ValueError("口型表使用含片头的成片毫秒，不能重复加片头")
        with path.open(encoding="utf-8-sig", newline="") as stream:
            for item in csv.DictReader(stream):
                yield (item["镜号"], item["角色"], round(Fraction(item["首音毫秒"]) * SR / 1000),
                       round(Fraction(item["尾音毫秒不含"]) * SR / 1000))
    else:
        if offset is None:
            raise ValueError("对白.json 须明确 --offset-frames，已含片头用 0，正戏从片头后开始则填实际片头帧数")
        shift = offset * (SR // FPS)
        rows = read(path)
        if not isinstance(rows, list):
            raise ValueError("需要声音/对白.json 或实测口型表")
        for r in rows:
            yield (r["tag"] + "/" + str(r["idx"]), r["speaker"],
                   shift + int(r["start_sample"]), shift + int(r["end_sample"]))
        fx = path.with_name("表演声.json")
        if fx.is_file():
            for r in read(fx):
                yield (r["tag"] + "/" + r["fx"], r["speaker"],
                       shift + round(r["start"] * SR), shift + round(r["end"] * SR))


def listen(movie, takes, offset, out):
    data = subprocess.check_output(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", movie,
        "-map", "0:a:0", "-vn", "-ar", str(SR), "-ac", "1", "-f", "s16le", "-"])
    actors = defaultdict(list)
    cast = read(LIB)
    for key, who, a, b in positions(takes, offset):
        if not who.strip() or not 0 <= a < b <= len(data) // 2:
            raise ValueError(f"{key} 缺身份或超出实际声轨，核对时基")
        actors[voice_name(who, cast)].append((a, b, key))
    if not actors:
        raise ValueError("没有对白")
    order = []
    for idx, (who, spans) in enumerate(actors.items(), 1):
        filename = f"{idx:02d}_" + re.sub(r"[^\w-]", "_", who)[:40] + ".wav"
        with wave.open(str(out / filename), "wb") as fp:
            fp.setparams((1, 2, SR, 0, "NONE", "not compressed"))
            for a, b, key in sorted(spans):
                if fp.tell():
                    fp.writeframes(bytes(SR // 4 * 2))
                order.append(dict(role=who, shot=key, file=filename, replay_ms=round(fp.tell()/48),
                                  export_samples=[a, b]))
                fp.writeframes(data[a*2:b*2])
    return order


def inspect(movie, frames, crop, out):
    if frames[0] < 0 or len(frames) > 120:
        raise ValueError("按事件选取 1 至 120 个非负成片帧号，长段分开查看")
    filters = ["select=" + "+".join(f"eq(n\\,{n})" for n in frames)]
    if crop:
        x, y, w, h = crop
        if min(x, y) < 0 or min(w, h) < 1 or x+w > 720 or y+h > 1280:
            raise ValueError("取景框应在成片内")
        filters.append(f"crop={w}:{h}:{x}:{y}:exact=1")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", movie, "-an",
                    "-vf", ",".join(filters), "-fps_mode", "passthrough", "-frames:v", str(len(frames)),
                    out / "%06d.png"], check=True)
    for i, frame in enumerate(frames, 1):
        (out / f"{i:06d}.png").rename(out / f"F{frame:06d}.png")


def export(movie, out, takes=None, offset=None, frames=(), crop=None):
    out = out.resolve()
    if out.exists() or "前期" in out.parts or "成片" in out.parts:
        raise ValueError("仅写复验用新目录，不能写入前期或成片目录")
    movie = movie.resolve()
    if not frames and not takes:
        raise ValueError("指定 --takes 或 --frames")
    if crop and not frames:
        raise ValueError("--crop 与 --frames 同用")
    details = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,start_time,nb_frames",
        "-of", "json", movie]))["streams"][0]
    if ((details["width"], details["height"]) != (720, 1280)
            or any(Fraction(details[k]) != FPS for k in ("avg_frame_rate", "r_frame_rate"))
            or float(details["start_time"]) != 0):
        raise ValueError("本工具只适配从零开始的 720×1280、30 fps 恒帧率交付版")
    frames = sorted(set(frames))
    if frames and frames[-1] >= int(details["nb_frames"]):
        raise ValueError("帧号超出视频")
    report = dict(mp4=movie.name, frames=frames, crop=crop, offset_frames=offset, samples=[])
    with movie.open("rb") as f:
        report["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        staged = Path(temp) / "review"
        staged.mkdir()
        if takes:
            report["samples"] = listen(movie, takes, offset, staged)
        if frames:
            inspect(movie, frames, crop, staged)
        (staged / "复查索引.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf8")
        if out.exists():
            raise FileExistsError(out)
        staged.rename(out)
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("movie", type=Path)
    p.add_argument("--out", required=True, type=Path, help="复验目录下的新子目录")
    p.add_argument("--takes", type=Path, help="实测口型表或 48 kHz 声音/对白.json")
    p.add_argument("--offset-frames", type=int)
    p.add_argument("--frames", nargs="+", type=int, help="含片头，第一帧是 0")
    p.add_argument("--crop", type=int, nargs=4, metavar=("X","Y","W","H"))
    args = p.parse_args()
    try:
        r = export(**vars(args))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
    print(f"待看 {len(r['frames'])} 帧，待听 {len(r['samples'])} 段。保留原混音和重叠对白，结果须实际看听。")
