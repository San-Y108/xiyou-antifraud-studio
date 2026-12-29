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
        shutil.copyfile(self.assets / "WK_悟空/造型/悟空.png", self.role)
        shutil.copyfile(self.assets / "BJ_八戒/造型/八戒.png", self.img)
        self.original = """# 仅测试
测试批次一 v01 镜头 T001
## 重要帧
![开场](动作.png)
## 人物形象
![人物](角色.png)
## 声音
[试听](<角色 A.wav>)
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
        shutil.copyfile(self.assets / "WK_悟空/成片干声/SHOT-EP005-012.wav", self.a)
        self.assertEqual(set(compare(inspect(self.sheet), sent)), {"声音"})
        shutil.copyfile(self.img, self.role)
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
        self.sheet.write_text(self.original.replace("![人物](角色.png)", "本批无出镜人物")
                              .replace("[试听](<角色 A.wav>)", "本批无人声"))
        current = inspect(self.sheet)
        self.assertEqual([v["文件数"] for v in current.values()], [1, 0, 0])
        self.assertEqual(set(compare(current, current)), set(SECTIONS))
        self.sheet.write_text(self.original.replace("![开场](动作.png)", ""))
        with self.assertRaises(ValueError):
            inspect(self.sheet)


if __name__ == "__main__":
    unittest.main(verbosity=2)
