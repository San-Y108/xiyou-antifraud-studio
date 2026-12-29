#!/usr/bin/env python3
"""只读核对西游配音的角色、参考音与实际文件。接受声音/对白.json 或配音记录/采用索引.json。"""
import argparse
from collections import defaultdict
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import sys

from voice_render import LIB, voice_name

DERIVED = Path(__file__).resolve().parents[1] / "references" / "派生参考来源.json"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    with path.open("rb") as f:
        digest = hashlib.sha256()
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
        return digest.hexdigest()


def checked(path, expected):
    actual = sha(path)
    if actual != expected:
        raise ValueError(f"文件指纹不符或未记录 {path.name}")
    return actual


def trace_source(path, expected, visited):
    """沿用上版干声时回溯录音，不把处理后波形当成另一个人。"""
    path = path.resolve()
    if path in visited:
        raise ValueError("干声来源循环")
    visited.add(path)
    actual = checked(path, expected)
    sidecar = path.with_suffix(".json")
    if sidecar.is_file():
        meta = read(sidecar)
        if meta.get("sha256") != actual:
            raise ValueError(f"参数文件与录音不匹配 {sidecar.name}")
        return actual, meta
    prev = path.parent.parent / "对白.json"
    if path.parent.name == "干声" and prev.is_file():
        matches = [r for r in read(prev) if (prev.parent / r["path"]).resolve() == path]
        if len(matches) != 1 or matches[0]["sha256"] != actual:
            raise ValueError("上版干声无法定位")
        row = matches[0]
        return trace_source(prev.parent / row["raw"], row["raw_sha256"], visited)
    return actual, {}


def entries(index):
    rows = read(index)
    if not rows:
        raise ValueError("采用记录为空")
    if isinstance(rows, dict):
        folder = index.parent.parent
        for item in rows.values():
            meta = read(folder / item["json"])
            for key in ("voice_id", "role", "shot", "sha256", "original_text"):
                if item[key] != meta[key]:
                    raise ValueError(f"{item['shot']} 采用索引与参数文件的 {key} 不同")
            yield item["shot"], item["role"], item["voice_id"], folder / item["wav"], item, meta
    else:
        fx = index.with_name("表演声.json")
        for group, items in (("对白", rows), ("表演声", read(fx) if fx.is_file() else [])):
            for item in items:
                line = str(item.get("idx", item.get("fx", "")))
                key = item["tag"] + "/" + line
                voice = item.get("voice") if group == "对白" else None
                if group == "对白" and not voice:
                    raise ValueError(f"{key} 缺声线 ID")
                yield key, item["speaker"], voice, index.parent / item["path"], item, None


def verify_origin(profile, meta, origin):
    """派生参考必须对应已选配方和样音顺序。一次实际复算的证据不新增选声。"""
    samples = profile.get("samples", [])
    if (not origin or not samples or not profile.get("mix")
            or origin["voice_id"] != profile["id"] or origin["mix"] != profile["mix"]
            or origin["sample_sha256"] != [s["sha256"] for s in samples]):
        raise ValueError("派生参考缺少与当前定声一致的来源记录")
    if (meta.get("model") != origin["model"] or meta.get("pitch") != origin["pitch"]
            or meta.get("params", {}).get("ref_text") != "".join(s["text"] for s in samples)):
        raise ValueError("派生录音的参数或参考原句与来源记录不符")
    return "mix:" + profile["mix"]


def audit(paths):
    library = read(LIB)
    derived = read(DERIVED) if DERIVED.is_file() else {}
    roles = library["roles"]
    owners = {v["id"]: k for k, v in roles.items() if v.get("confirmed")}
    names = lru_cache(None)(lambda s: voice_name(s, library))
    issues, review = [], set()
    uses, ids, anchors, raw_by_role = (defaultdict(set) for _ in range(4))
    counts, checked_roles = defaultdict(int), set()
    variants = defaultdict(set)
    for index in paths:
        context = str(index)
        try:
            for key, speaker, voice, wav, rec, meta in entries(index):
                name = names(speaker)
                context = f"{key} {name}"
                profile = roles.get(name, {})
                confirmed = profile.get("confirmed") is True
                counts[name] += 1
                if voice is not None:
                    ids[name].add(voice)
                    uses[("id", voice)].add(name)
                    if (confirmed and profile["id"] != voice) or owners.get(voice, name) != name:
                        issues.append(f"{context} 与已确认声线不符 {voice}")
                if confirmed and name not in checked_roles:
                    for sample in profile.get("samples", []) + ([profile["reference"]] if profile.get("reference") else []):
                        checked(LIB.parent / sample["path"], sample["sha256"])
                    checked_roles.add(name)
                dry = checked(wav, rec["sha256"])
                uses[("dry", dry)].add(name)
                old_format = meta is not None
                if old_format:
                    raw = dry
                else:
                    raw_path = index.parent / (rec.get("raw") or rec["source"])
                    raw_hash = rec.get("raw_sha256")
                    if raw_hash is None and voice is None:
                        raw_hash = read(raw_path.with_suffix(".json"))["sha256"]
                    raw, meta = trace_source(raw_path, raw_hash, set())
                source_role = meta.get("role") or meta.get("speaker")
                if source_role and names(source_role) != name:
                    issues.append(f"{context} 采用了{source_role}的录音")
                if meta.get("voice_id") and voice and meta["voice_id"] != voice:
                    issues.append(f"{context} 参数文件中的正式声线 ID 不符")
                declared = rec.get("reference_sha256")
                actual = meta.get("reference_sha256")
                if declared and actual and declared != actual:
                    issues.append(f"{context} 参考音与录音记录不符")
                fixed = (profile.get("reference") or {}).get("sha256")
                ref = actual or declared
                if not actual and declared and raw != declared:
                    issues.append(f"{context} 缺少可追溯的参考录音")
                if fixed and (ref or raw) != fixed:
                    issues.append(f"{context} 未使用用户选定的参考录音")
                if raw == fixed:
                    ref = fixed
                anchor = ref
                if confirmed and ref and not fixed:
                    source = index.parent / "参考" / (name + ".wav")
                    checked(source, ref)
                    anchor = verify_origin(profile, meta, derived.get(ref))
                    uses[("reference", ref)].add(name)
                    review.add(f"{name} 已追溯至获选试音，仍须对听原配方与派生录音")
                elif confirmed and meta:
                    for field in ("model", "mix", "pitch"):
                        if meta.get(field) != profile.get(field):
                            issues.append(f"{context} {field} 与选声参数不符")
                if anchor:
                    anchors[name].add(anchor)
                elif meta.get("mix"):
                    anchors[name].add("mix:" + meta["mix"])
                elif not meta:
                    issues.append(f"{context} 无法核对录音来源")
                if confirmed and not fixed:
                    variants[(index, name)].add(ref or "mix:" + str(meta.get("mix")))
                raw_by_role[name].add((raw, ref, meta.get("mix")))
                uses[("raw", raw)].add(name)
        except (OSError, KeyError, ValueError, TypeError, AttributeError) as exc:
            issues.append(f"{context} 无法核对 {exc}")
    for (index, name), sources in variants.items():
        if len(sources) > 1:
            issues.append(f"{index} {name} 同一采用清单内切换了配音来源")
    for name, rows in raw_by_role.items():
        if len(ids[name]) != 1:
            issues.append(f"{name} 声线 ID 缺失或出现多个 {sorted(ids[name])}")
        refs = {ref for _, ref, _ in rows if ref}
        for raw, ref, mix in rows:
            if not ref and raw in refs:
                if mix:
                    anchors[name].discard("mix:" + mix)
            elif not ref and not mix:
                anchors[name].add(raw)
        if len(anchors[name]) > 1:
            issues.append(f"{name} 出现多个参考音或混声配方，请逐句复核")
        for ref in anchors[name]:
            uses[("reference", ref)].add(name)
    for (kind, _), people in uses.items():
        if len(people) > 1:
            issues.append(f"{'、'.join(sorted(people))} 共用 {kind}，核对身份与分声")
    if not counts:
        issues.append("没有可核的采用录音")
    return {"records": sum(counts.values()), "roles": dict(counts),
            "local_only": sorted(set(counts) - checked_roles), "review": sorted(review),
            "issues": issues, "source_check_ok": not issues}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path, nargs="+")
    result = audit(parser.parse_args().index)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    sys.exit(0 if result["source_check_ok"] else 2)
