"""用临时副本复现同 ID 换声、听者代说、句中缺检、换条抢跑和手机旧提示。"""
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from check_dialogue_sync import verify, REVIEW_FIELDS
from check_voice_sources import audit, sha, read, LIB, verify_origin
from shot_intake import first_prompt, protect, tab


def put(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")


class ReviewTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.table = self.root / "口型与语音验收表.csv"
        self.srt = self.root / "输出.srt"
        self.cast = read(LIB)["roles"]
        voice = self.cast["悟空"]["id"]
        self.line = dict(镜号="TEST-033", 角色="孙悟空", 声线ID=voice, 音轨声线ID=voice,
                         镜入帧含=0, 镜出帧不含=165, 原句="俺老孙……明明只答应让他看一眼啊。",
                         发声位置="画内", 口部首帧=12, 口部结束帧不含=158,
                         首音毫秒=400, 尾音毫秒不含=5267, 字幕入毫秒=400, 字幕出毫秒不含=5267,
                         逐字复听="是", 听者未代说="是", 唇形与停顿="是", 输出复验="是",
                         声线与形象复听="是", 句中口部复查帧="30 59 64 109 120", 换条首音毫秒="2067")

    def run_line(self, switch="02,033", replacement="明明只答应让他看一眼啊。", **changes):
        self.srt.write_text(f"1\n00:00:00,400 --> 00:00:{switch}\n俺老孙……\n\n"
                            f"2\n00:00:{switch} --> 00:00:05,267\n{replacement}\n", encoding="utf-8")
        tab(self.table, [dict(self.line, **changes)])
        return verify(self.table, srt=self.srt)

    def test_second_cue_early_only(self):
        self.assertTrue(self.run_line()["complete"])
        bad = self.run_line(switch="01,333")
        self.assertEqual(bad["failed"], 1)
        self.assertLess(bad["rows"][0]["delta_frames"]["第2条入"], -20)
        self.assertEqual(self.run_line(replacement="明明只答应他看一眼啊。")["failed"], 1)
        self.assertFalse(self.run_line(换条首音毫秒="")["complete"])

    def test_visible_and_phone(self):
        for key in ("句中口部复查帧", "声线与形象复听", "唇形与停顿"):
            self.assertFalse(self.run_line(**{key: ""})["complete"])
        self.assertEqual(self.run_line(句中口部复查帧="12 158")["failed"], 1)
        self.assertEqual(self.run_line(唇形与停顿="闭嘴有声")["failed"], 1)
        off = dict(发声位置="画外音", 口部首帧="", 口部结束帧不含="", 唇形与停顿="")
        self.assertEqual(self.run_line(**off)["failed"], 1)
        off.update(句中口部复查帧="")
        self.assertTrue(self.run_line(**off)["complete"])
        self.assertEqual(self.run_line(听者未代说="否", **off)["failed"], 1)
        self.assertFalse(verify(self.table)["complete"])

    def test_protect_new_fields(self):
        with (HERE.parent / "模板" / self.table.name).open(encoding="utf-8-sig") as f:
            header = next(csv.reader(f))
        for field in REVIEW_FIELDS:
            self.assertIn(field, header)
            tab(self.table, [{"状态": "待动画与混音", field: "已记录"}])
            with self.assertRaises(ValueError):
                protect(self.root)
        self.table.unlink()
        tab(self.root / "镜头表.csv", [{"执行状态": "待造型与分集费用确认，未提交动画", "屏幕与纸面复验": "第80帧"}])
        with self.assertRaises(ValueError):
            protect(self.root)

    def test_shot_prompt(self):
        original = "左手泛着柔和光晕与模糊色块的素面手机，远景化作虚焦色块。"
        actual = first_prompt(original, "唐僧未出场")
        self.assertNotIn("模糊色块", actual)
        self.assertIn("清晰具体内容", actual)
        self.assertNotIn("后期跟踪", actual)
        self.assertNotIn("严禁汉字", actual)
        self.assertIn("远景化作虚焦色块", actual)
        self.assertIn("唐僧未出场", actual)
        self.assertNotIn("沿用原持机方向", first_prompt("此处无手机，背后远山虚焦。", ""))
        self.assertNotIn("虚焦界面", first_prompt("手机屏面透出暗金色虚焦界面的光晕色块", ""))
        corrected = first_prompt("手持手机", "无妖印，膝软揉膝后递出流水，手机只有模糊色块。")
        self.assertNotIn("模糊色块", corrected)
        self.assertIn("膝软揉膝后递出流水", corrected)

    def test_native_evidence(self):
        phone = first_prompt("手中手机正面清晰无字屏，界面由后期跟踪合成。", "未付，不显示回执")
        self.assertNotIn("无字屏", phone)
        self.assertNotIn("后期", phone)
        self.assertIn("未付，不显示回执", phone)
        self.assertIn("手机熄屏", first_prompt("手机熄屏", ""))
        self.assertIn("木牌七号", first_prompt("木牌七号", ""))
        self.assertIn("文书故意空白", first_prompt("文书故意空白", ""))
        for field in ("逐秒分镜依据", "即梦原段验收", "本地必要剪接", "即梦原段文件与源入出点"):
            tab(self.root / "镜头表.csv", [{"执行状态":"待造型与分集费用确认，未提交动画", field:"已记录"}])
            with self.assertRaises(ValueError):
                protect(self.root)

    def test_keep_the_approved_content(self):
        prompt = first_prompt("悟空手持手机绿幕屏，后期跟踪贴屏。", "禁止后期贴图")
        self.assertIn("即梦按本拍已核参考原生呈现", prompt)
        self.assertNotIn("绿幕", prompt)
        self.assertNotIn("跟踪贴屏", prompt)
        self.assertIn("禁止后期贴图", prompt)
        self.assertNotIn("正面亮屏", first_prompt("手机黑屏，纸面剧情空白", ""))
        self.assertNotIn("正面亮屏", first_prompt("只见手机背面", ""))
        self.assertIn("“后期贴字”", first_prompt("木牌原文“后期贴字”", ""))

    def test_no_inversion_of_negative_directions(self):
        for text in ("禁止手机绿幕屏", "手机不要无字底", "不要后期合成", "禁止手机模糊色块"):
            self.assertIn(text, first_prompt("手持手机", text))
            self.assertIn(text, first_prompt(text, ""))
        self.assertIn('"手机绿幕屏"', first_prompt('木牌写着"手机绿幕屏"', ""))
        prompt = first_prompt("手持手机", "手机只有模糊色块")
        self.assertNotIn("已核清晰页面", prompt.split("首帧禁入。")[-1])
        for text in ("熄屏手机", "黑屏手机", "仅见手机背面"):
            self.assertNotIn("正面亮屏", first_prompt(text, ""))

    def test_source_order(self):
        import importlib.util
        path = HERE.parents[1] / "skills/codex-video-edit/scripts/cut.py"
        spec = importlib.util.spec_from_file_location("xiyou_cut", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual(module.ordered_ranges(["4:18", "18:42", "51:88"], 90),
                         [(4, 18), (18, 42), (51, 88)])
        for ranges in (["6:14", "2:6"], ["2:9", "2:9"], ["2:7", "6:9"], ["3:3"], ["0:101"], []):
            with self.assertRaises(ValueError):
                module.ordered_ranges(ranges, 100)
        self.assertEqual(module.ordered_ranges(["10:20", "2:5"], 20, "模拟已审重排"),
                         [(10, 20), (2, 5)])
        with self.assertRaises(ValueError):
            module.ordered_ranges(["10:20", "2:5"], 20, "  ")

    def test_wrong_reference_with_correct_id(self):
        index = self.root / "对白.json"
        profile = self.cast["八戒"]
        ref = profile["reference"]
        source = LIB.parent / ref["path"]
        row = dict(speaker="猪八戒", voice=profile["id"], tag="TEST-008", idx=0,
                   raw=str(source), raw_sha256=ref["sha256"], reference_sha256=ref["sha256"],
                   path=str(source), sha256=ref["sha256"])
        put(index, [row])
        self.assertTrue(audit([index])["source_check_ok"])
        other = self.cast["唐僧"]["reference"]
        wrong = dict(row, tag="TEST-009", raw=str(LIB.parent / other["path"]),
                     raw_sha256=other["sha256"], reference_sha256=other["sha256"])
        put(index, [row, wrong])
        self.assertFalse(audit([index])["source_check_ok"])
        put(index, [dict(row, voice="A")])
        self.assertFalse(audit([index])["source_check_ok"])
        put(index, [dict(row, sha256="0" * 64)])
        self.assertFalse(audit([index])["source_check_ok"])

    def test_derived_reference_matches_selected_samples_in_order(self):
        profile = self.cast["悟空"]
        origin = dict(voice_id=profile["id"], mix=profile["mix"], model="test", pitch=0,
                      sample_sha256=[s["sha256"] for s in profile["samples"]])
        meta = dict(model=origin["model"], pitch=origin["pitch"],
                    params={"ref_text": "".join(s["text"] for s in profile["samples"])})
        self.assertEqual(verify_origin(profile, meta, origin), "mix:" + profile["mix"])
        for wrong in [None, dict(origin, voice_id="其他"),
                      dict(origin, sample_sha256=origin["sample_sha256"][::-1]),
                      dict(origin, mix="其他"), dict(origin, pitch=2)]:
            with self.assertRaises(ValueError):
                verify_origin(profile, meta, wrong)

    def test_actor_collision_and_laugh(self):
        index = self.root / "对白.json"
        sample = self.root / "录音.wav"
        sample.write_bytes(b"hash-test")
        h = sha(sample)
        put(sample.with_suffix(".json"), dict(sha256=h, model="test", mix="sample"))
        row = dict(speaker="甲住持", voice="test-A", tag="D020", idx=0,
                   raw=sample.name, raw_sha256=h, path=sample.name, sha256=h)
        put(index, [row])
        self.assertEqual(audit([index])["local_only"], ["甲住持"])
        put(index, [row, dict(row, speaker="乙住持", voice="test-B", tag="D021")])
        self.assertFalse(audit([index])["source_check_ok"])
        put(index, [row])
        put(index.with_name("表演声.json"), [dict(tag="D023", speaker="甲住持", fx="笑声",
            source=sample.name, path=sample.name, sha256="f" * 64)])
        self.assertFalse(audit([index])["source_check_ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
