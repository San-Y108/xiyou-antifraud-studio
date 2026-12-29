"""只读查《真假西游记》逐镜索引。默认不写文件，不触发制作。"""
import argparse
import csv
import hashlib
import json
from pathlib import Path


def read_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, strict=True))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def project(path):
    start = path.expanduser().resolve() if path else Path.cwd().resolve()
    choices = [start] if path else [start, *start.parents, Path.home() / "Desktop/真假西游记_Jcode协作"]
    for root in choices:
        if (root / "xiyou-postproduction/SKILL.md").is_file():
            return root
    raise ValueError("找不到项目，请用 --root 指向含 xiyou-postproduction 的共享根目录")


def inside(root, relative):
    path = (root / relative).resolve()
    path.relative_to(root)
    return path


def lookup(root, shot):
    p = root / "xiyou-postproduction"
    table = p / "制片管理/五集并行准备"
    rows = read_csv(table / "逐镜分工.csv")
    matches = [r for r in rows if r["原镜号"] == shot]
    if len(matches) != 1:
        raise ValueError("原镜号缺失或重复，请查指定版工作单。不要猜测镜号或自动建单")
    row = matches[0]
    ep = row["集号"]
    episode = sorted([r for r in rows if r["集号"] == ep], key=lambda r: int(r["播放序"]))
    if [int(r["播放序"]) for r in episode] != list(range(1, len(episode) + 1)):
        raise ValueError("播放序有缺漏或重复，请复核原表")
    pos = episode.index(row)
    work = inside(root, row["工作单"])
    version = work.parent
    voices = p / "assets/声线库/已确认.json"
    cast = read_json(voices)["roles"]
    aliases = {name: r["role"] for r in read_json(p / "assets/角色库/登记.json")["entries"]
               for name in [r["role"], *r["alias"]]}
    def confirmed(name):
        role = cast.get(aliases.get(name, name), {})
        return role.get("id") if role.get("confirmed") is True else None

    lines = []
    for line in read_csv(table / (ep + "_声画预排.csv")):
        if line["镜号"] != shot:
            continue
        role = line["角色"]
        lines.append({"角色": role, "发声位置": line["发声位置"], "原句": line["原句"],
                      "当前确认ID": confirmed(role),
                      "口型要求": "嘴帧留空，核听者" if line["发声位置"] == "画外音" else "需逐句实测"})
    def details(file, fields, overlays=False):
        target = version / file
        if not target.is_file():
            return None
        return [{k: item.get(k, "") for k in fields} for item in read_csv(target)
                if item["镜号"] == shot and (not overlays or item["类型"] not in
                ("对白", "画外对白", "画外音", "音效"))]

    overlay = details("对白与浮窗表.csv", ["类型", "原稿", "镜内次序或触发点", "位置及遮挡", "状态"], True)
    measured = details("口型与语音验收表.csv", ["角色", "状态", "口部首帧", "口部结束帧不含",
                       "首音毫秒", "尾音毫秒不含", "字幕入毫秒", "字幕出毫秒不含", "输出复验"])
    if ep == "EP005" and shot == "SHOT-EP005-007":
        timing = details("制片记录/007_浮窗时序.csv", ["节拍", "成片入帧含", "成片出帧不含", "成片触屏帧",
                         "成片落锁帧", "叠字原文", "状态"])
    else:
        timing = None
    approval = version / "制片记录/本批批复.json"
    record = read_json(approval) if approval.is_file() else {}
    if record and record.get("episode") != ep:
        raise ValueError("批复集号与索引不符，需回查原件")
    keys = ("artApproved", "contentApproved", "budgetApproved", "launchApproved",
            "artVersion", "approvedCeiling", "includesReserve", "reserve", "currency",
            "launchCondition", "scope", "submitted", "inFlight", "spent", "recordedAt")
    source = row["已验净片路径"]
    return {
        "用途": "仅为预排和批复快照，非实测、授权或账单。以最新原件和用户指令为准",
        "项目": str(root), "索引": row,
        "上一镜": episode[pos - 1]["原镜号"] if pos else None,
        "下一镜": episode[pos + 1]["原镜号"] if pos + 1 < len(episode) else None,
        "工作单存在": work.is_file(),
        "净片存在": inside(root, source).is_file() if source else None,
        "索引声线版本匹配": read_json(table / "五集状态.json").get("声线版本") == hashlib.sha256(voices.read_bytes()).hexdigest(),
        "对白预排及当前确认": lines,
        "本批四人当前确认ID": {name: confirmed(name) for name in ("假判官", "红孩儿", "飞舆车夫", "真观音")},
        "当版验收表原始栏位": measured,
        "当版界面要求": overlay,
        **({"逐帧计划": timing} if timing else {}),
        "当集批复快照": {k: record.get(k) for k in keys} if record else None,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shot", help="如 SHOT-EP005-007")
    parser.add_argument("--root", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(lookup(project(args.root), args.shot), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, csv.Error) as exc:
        parser.error(str(exc))
