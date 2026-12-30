"""仅在临时目录用系列现有图音测试，测试记录不属于任何真实批次。"""
from pathlib import Path
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave


HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from check_preflight import inspect, compare, SECTIONS


class PreflightTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.sheet = self.root / "送审.md"
        self.record = self.root / "测试记录.json"
        self.assets = HERE.parent / "assets/角色库"
        self.a = self.root / "角色 A.wav"
        self.role = self.root / "角色.png"
        self.img = self.root / "动作.png"
        shutil.copyfile(self.assets / "BJ_八戒/定声/定音_01D_八戒.wav", self.a)
        shutil.copyfile(self.assets / "BJ_八戒/造型/八戒.png", self.role)
        shutil.copyfile(self.assets / "WK_悟空/造型/悟空.png", self.img)
        self.original = """# 仅测试
测试批次一 v01 镜头 T001
## 重要帧
![开场](动作.png)
## 人物与声音
### 八戒
**形象** 沿用
![八戒 · 正面](角色.png)
**声音** 复试02-01D_八戒
[试听八戒 · 代表原句](<角色 A.wav>)
---
仅测试
"""
        self.sheet.write_text(self.original)

    def run_cli(self, flag, expect):
        r = subprocess.run([sys.executable, str(HERE / "check_preflight.py"),
                            str(self.sheet), flag, str(self.record)], capture_output=True, text=True)
        self.assertEqual(r.returncode, expect, (r.stdout, r.stderr))
        return r.stdout

    def test_pending_partial_and_complete(self):
        self.run_cli("--snapshot", 0)
        self.run_cli("--record", 2)
        data = json.loads(self.record.read_text())
        current = inspect(self.sheet)
        self.assertEqual(set(compare(current, data)), set(SECTIONS))
        data["声音"].update(状态="已确认", 确认依据="测试用模拟记录")
        self.assertEqual(set(compare(current, data)), {"人物形象", "重要帧"})
        data["人物形象"]["状态"] = "已确认"
        self.assertIn("人物形象", compare(current, data))
        for item in data.values():
            item.update(状态="已确认", 确认依据="测试用模拟记录")
        self.record.write_text(json.dumps(data, ensure_ascii=False))
        self.run_cli("--snapshot", 1)  # 不覆盖已有记录
        self.run_cli("--record", 0)
        self.sheet.write_text(self.original.replace("批次一", "批次二"))
        self.assertEqual(set(compare(inspect(self.sheet), data)), set(SECTIONS))
        self.run_cli("--record", 2)

    def test_same_name_replaced(self):
        sent = inspect(self.sheet)
        for item in sent.values():
            item.update(状态="已确认", 确认依据="仅单测使用")
        shutil.copyfile(self.assets / "BJ_八戒/定声/确认试听01_01D_八戒_抢功.wav", self.a)
        self.assertEqual(set(compare(inspect(self.sheet), sent)), {"声音"})
        shutil.copyfile(self.assets / "BJ_八戒/仅作参考/02_八戒表情.png", self.role)
        self.assertEqual(set(compare(inspect(self.sheet), sent)), {"声音", "人物形象"})
        self.sheet.write_text(self.original.replace("开场", "改动开场"))
        self.assertEqual(set(compare(inspect(self.sheet), sent)), set(SECTIONS))

    def test_incomplete_or_wrong_media(self):
        with self.assertRaises(ValueError):
            inspect(HERE.parent / "模板/开拍前确认.md")
        for bad in ("", "人物.png", "角色.png", "http://example.invalid/a.wav", "〈待补〉"):
            self.sheet.write_text(self.original.replace("角色 A.wav", bad))
            with self.assertRaises(ValueError, msg=bad):
                inspect(self.sheet)
        self.sheet.write_text(self.original)
        self.a.write_bytes(b"not a wave")
        with self.assertRaises(ValueError):
            inspect(self.sheet)
        with wave.open(str(self.a), "wb") as f:
            f.setparams((1, 2, 8000, 0, "NONE", ""))
            f.writeframes(bytes(16000))
        with self.assertRaises(ValueError):
            inspect(self.sheet)

    def test_no_speaker_or_cast_is_explicit(self):
        self.sheet.write_text(self.original.split("### 八戒")[0] + "本批无出镜人物且无人声\n")
        current = inspect(self.sheet)
        self.assertEqual([v["文件数"] for v in current.values()], [1, 0, 0])
        self.assertEqual(set(compare(current, current)), set(SECTIONS))
        self.sheet.write_text(self.original.replace("![开场](动作.png)", ""))
        with self.assertRaises(ValueError):
            inspect(self.sheet)

    def test_known_wrong_actor_even_if_renamed(self):
        for file, dest in (("WK_悟空/造型/悟空.png", self.role),
                           ("WK_悟空/定声/确认试听01_02_悟空_B_喝止.wav", self.a)):
            orig = dest.read_bytes()
            shutil.copyfile(self.assets / file, dest)
            with self.assertRaisesRegex(ValueError, "档案"):
                inspect(self.sheet)
            dest.write_bytes(orig)
        self.sheet.write_text(self.original.replace("复试02-01D_八戒", "错误声线"))
        with self.assertRaisesRegex(ValueError, "已定声线"):
            inspect(self.sheet)

    def test_pairing_layout_and_cast(self):
        for replacement in (
            self.original.replace("### 八戒", "### 悟空"),
            self.original.replace("试听八戒", "试听悟空"),
            self.original.replace("### 八戒", "### 八戒、悟空"),
            self.original.replace("**声音**", "## 声音"),
            self.original.replace("![八戒 · 正面](角色.png)", ""),
            self.original.replace("## 人物与声音", "## 人物形象"),
            self.original + "[试听另一个人](<角色 A.wav>)",
            self.original.replace("## 人物与声音", "## 人物与声音\n### 猪八戒\n**形象** 仅出声\n**声音** 复试02-01D_八戒\n[试听猪八戒](<角色 A.wav>)"),
        ):
            self.sheet.write_text(replacement)
            with self.assertRaises(ValueError, msg=replacement):
                inspect(self.sheet)

    def test_two_people_and_one_sided_roles(self):
        wk = self.assets / "WK_悟空/定声/确认试听01_02_悟空_B_喝止.wav"
        second = f"### 孙悟空\n**形象**\n![孙悟空](动作.png)\n**声音** 选角01-02B\n[试听孙悟空](<{wk}>)\n"
        for card, expected in ((second, [1, 2, 2]),
                               (second.replace("![孙悟空](动作.png)", "仅出声"), [1, 1, 2]),
                               (second.split("**声音**")[0]+"**声音** 不发声\n", [1, 2, 1])):
            self.sheet.write_text(self.original.replace("---", card+"---"))
            self.assertEqual([v["文件数"] for v in inspect(self.sheet).values()], expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
