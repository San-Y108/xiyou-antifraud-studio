"""本地单源剪辑。默认只读查规格，指定 --keep 和 --out 才会另存审看片。"""
import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import subprocess
import tempfile


def run(args):
    process = subprocess.run(args, capture_output=True, text=True)
    if process.returncode or process.stderr.strip():
        raise ValueError(process.stderr.strip()[-900:] or "媒体处理出错")
    return process.stdout


def probe(path, *args):
    return json.loads(run(["ffprobe", "-v", "error", "-protocol_whitelist", "file",
                           *args, "-of", "json", str(path)]))


def inspect(path):
    if not path.is_file():
        raise ValueError("需提供本地视频文件")
    fields = ("stream=index,codec_type,codec_name,width,height,pix_fmt,r_frame_rate,"
              "avg_frame_rate,time_base,start_time,duration,nb_frames,channels,sample_rate,"
              "color_space,color_range,color_transfer,color_primaries,field_order:"
              "stream_side_data=rotation:stream_tags=rotate:format=duration,format_name")
    return probe(path, "-show_entries", fields)


def timeline(path, video):
    fps = Fraction(video["avg_frame_rate"])
    base = Fraction(video["time_base"])
    step = 1 / fps / base
    if fps <= 0 or step < 1:
        raise ValueError("帧率或时间基无效")
    frames = probe(path, "-select_streams", "v:0", "-show_frames",
                   "-show_entries", "frame=best_effort_timestamp,duration")["frames"]
    for i, frame in enumerate(frames):
        if abs(int(frame["best_effort_timestamp"]) - i * step) > 1:
            raise ValueError("非零起始或变帧率，请按实际时间戳单独剪辑")
        if frame.get("duration") and abs(int(frame["duration"]) - step) > 1:
            raise ValueError("单帧时长不一致，请按实际时间戳单独剪辑")
    return fps, len(frames)


def layout(streams):
    videos = [s for s in streams if s["codec_type"] == "video"]
    audio = [s for s in streams if s["codec_type"] == "audio"]
    if len(videos) != 1 or len(audio) > 1 or len(streams) != 1 + len(audio):
        raise ValueError("仅支持一个画面轨、至多一个音轨且无其他流。请在工程中明确选轨")
    if any(Fraction(s.get("start_time", "0")) != 0 for s in streams):
        raise ValueError("存在轨道起始偏移，请保留原时间基另行剪辑")
    v = videos[0]
    if (v["pix_fmt"] != "yuv420p" or v["width"] % 2 or v["height"] % 2
            or v.get("color_transfer") in ("smpte2084", "arib-std-b67")
            or v.get("field_order") not in (None, "progressive", "unknown")
            or int(v.get("tags", {}).get("rotate", 0))
            or any(t.get("rotation") for t in v.get("side_data_list", []))):
        raise ValueError("需常规 SDR、无旋转、偶数宽高、逐行 8 位 yuv420p 素材")
    if audio and audio[0]["channels"] not in (1, 2):
        raise ValueError("多声道请按工程混音")
    return v, audio[0] if audio else None


def ordered_ranges(ranges, count, approved_reorder=None):
    """默认只顺接互不重叠的原段。已审重排须保留当次依据。"""
    selected = []
    for value in ranges:
        start, stop = map(int, value.split(":"))
        if not 0 <= start < stop <= count:
            raise ValueError(f"源帧段 {value} 越界，应在 0 至 {count} 内，结束帧不计入")
        if selected and start < selected[-1][1] and not (approved_reorder or "").strip():
            raise ValueError(f"源帧段 {value} 倒序或重复使用原画面，请核对已审镜序和接点")
        selected.append((start, stop))
    if not selected:
        raise ValueError("缺少要保留的原段")
    return selected


def cut(source, info, ranges, dest, approved_reorder=None):
    if dest.suffix.lower() != ".mp4" or dest.exists() or dest.is_symlink():
        raise ValueError("输出必须是新的 MP4 文件，禁止覆盖原件或已有文件")
    video, audio = layout(info["streams"])
    fps, count = timeline(source, video)
    graph, clips, mapping = [], [], []
    cursor = 0
    segments = ordered_ranges(ranges, count, approved_reorder)
    for i, (start, stop) in enumerate(segments):
        after = cursor + stop - start
        mapping.append({"源": [start, stop], "输出": [cursor, after]})
        graph.append(f"[0:v:0]trim=start_frame={start}:end_frame={stop},setpts=PTS-STARTPTS[v{i}]")
        clips.append(f"[v{i}]")
        if audio:
            rate = int(audio["sample_rate"])
            a = round(start * rate / fps)
            b = a + round(after * rate / fps) - round(cursor * rate / fps)
            graph.append(f"[0:a:0]atrim=start_sample={a}:end_sample={b},asetpts=PTS-STARTPTS[a{i}]")
            clips.append(f"[a{i}]")
        cursor = after
    n = len(segments)
    graph.append("".join(clips) + f"concat=n={n}:v=1:a={int(bool(audio))}[c]" + ("[a]" if audio else ""))
    graph.append(f"[c]settb=expr={fps.denominator}/{fps.numerator},setpts=N[v]")
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".cut-") as folder:
        result = Path(folder) / "preview.mp4"
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-n", "-protocol_whitelist", "file",
               "-i", str(source), "-filter_complex", ";".join(graph), "-map", "[v]",
               "-c:v", "libx264", "-preset", "fast", "-crf", "17", "-r", str(fps),
               "-fps_mode", "cfr", "-map_chapters", "-1"]
        if audio:
            cmd.extend(["-map", "[a]", "-c:a", "aac", "-b:a", "192k"])
        run(cmd + ["-movflags", "+faststart", str(result)])
        out = inspect(result)
        v, a = layout(out["streams"])
        if timeline(result, v) != (fps, cursor) or (v["width"], v["height"]) != (video["width"], video["height"]):
            raise ValueError("输出帧数、帧率或尺寸不符")
        if bool(a) != bool(audio) or (a and (a["channels"] != audio["channels"]
                or abs(Fraction(a["duration"]) - cursor / fps) > 1 / fps)):
            raise ValueError("音轨缺失或长度不合，请检查源音轨和实际剪点")
        run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-i", str(result),
             "-map", "0:v", "-map", "0:a?", "-f", "null", "-"])
        os.link(result, dest)
    return {"原片": str(source), "已审重排依据": approved_reorder, "输出": str(dest), "帧率": str(fps), "总帧数": cursor, "音轨": bool(audio),
            "帧段含入不含出": mapping, "完整解码": True, "待复验": "切点、内容、音画同步与字幕"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--keep", nargs="+", metavar="IN:OUT", help="按顺序保留的源帧区间，零起点且不含出帧")
    parser.add_argument("--out", type=Path, help="全新 MP4 路径")
    parser.add_argument("--approved-reorder", metavar="依据", help="仅用于用户明确确认的重排，记录分镜或批复依据")
    args = parser.parse_args()
    if args.approved_reorder is not None and (not args.keep or not args.approved_reorder.strip()):
        parser.error("重排时须写明已确认的分镜依据和保留区间")
    if bool(args.keep) != bool(args.out):
        parser.error("--keep 与 --out 须同时提供")
    try:
        source = args.input.expanduser().resolve(strict=True)
        info = inspect(source)
        if args.keep:
            info = cut(source, info, args.keep, args.out.expanduser().absolute(), args.approved_reorder)
        print(json.dumps(info, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, ZeroDivisionError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
