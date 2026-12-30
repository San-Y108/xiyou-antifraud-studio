"""离线验证逐人留档、重复入库、别名与图音错配。仅生成临时测试文件。"""
from pathlib import Path
import hashlib
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

TESTS = Path(__file__).resolve().parent
SCRIPTS = TESTS.parent
if not (SCRIPTS / "cast_archive.py").is_file():
    SCRIPTS = TESTS.parent / "skills/xiyou-antifraud-short-drama/scripts"
sys.path.insert(0, str(SCRIPTS))
import cast_archive as library
import check_preflight as check


def mock_sha(path, sound):
    return hashlib.sha256(path.read_bytes()).hexdigest()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        self.root = self.temp / "本机留档"
        self.img = self.temp / "试图.png"
        self.wav = self.temp / "试音.wav"
        self.sheet = self.temp / "review.md"
        self.img.write_bytes(b"look1")
        self.wav.write_bytes(b"voice1")
        self.index = ({"猴哥": "悟空"}, {"悟空": {"voice_id": "WK-A"}}, {})
        self.start(patch.object(library, "cast_index", return_value=self.index))
        self.start(patch.object(check, "cast_index", return_value=self.index))
        self.start(patch.object(library, "INDEX", self.temp / "不存在.json"))
        for mod in (check, library):
            self.start(patch.object(mod, "media_sha", mock_sha))

    def start(self, p):
        p.start()
        self.addCleanup(p.stop)

    def save(self, role="猴哥", voice="WK-A", kind="候选"):
        return library.archive(self.root, role, "常服", "测试 01", self.img,
                               self.wav if voice else None, voice, kind)

    def test_immediate_save_alias_version_and_duplicate(self):
        record = self.save(voice=None)
        item = library.read(record)
        self.assertEqual(item["角色"], "悟空")
        self.assertNotIn("音", item)
        self.assertEqual(record, self.save("悟空", None))
        self.assertNotEqual(record, self.save())
        self.img.write_bytes(b"look2")
        new = self.save()
        self.assertNotEqual(new, record)
        self.assertEqual((self.root / item["图"]["文件"]).read_bytes(), b"look1")
        self.img.unlink()
        self.wav.unlink()
        self.assertEqual(len(list(library.records(self.root, verify=True))), 3)
        self.assertEqual(self.index[1]["悟空"], {"voice_id": "WK-A"})

    def test_no_mixing_and_no_reassignment(self):
        self.save()
        for role, voice in (("悟空", "other"), ("八戒", "BJ-A"), ("../越界", "1")):
            with self.assertRaises(ValueError):
                self.save(role, voice)
        self.img.write_bytes(b"other portrait")
        with self.assertRaisesRegex(ValueError, "此文件已归"):
            self.save("八戒", "BJ-A")
        with self.assertRaises(ValueError):
            self.save(kind="合照原件")
        self.assertEqual(len(list(library.records(self.root))), 1)

    def test_tamper_detected_without_overwriting(self):
        record = self.save()
        file = self.root / library.read(record)["音"]["文件"]
        file.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "原件已变"):
            list(library.records(self.root, verify=True))
        with self.assertRaisesRegex(ValueError, "已有留档不符"):
            self.save()
        self.assertEqual(file.read_bytes(), b"changed")
        record.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "记录已变"):
            list(library.records(self.root))

    def test_preview_groups_each_person_and_excludes_group_shot(self):
        self.index[1].clear()
        self.save("甲", None)
        self.save("甲", "A-1")
        self.img.write_bytes(b"other portrait")
        self.wav.write_bytes(b"other voice")
        self.save("乙", "B-1")
        self.img.write_bytes(b"cast board")
        self.save("原始合照", None, "合照原件")
        self.assertEqual(library.catalog(self.root), (2, 0))
        text = (self.root / library.PREVIEW).read_text(encoding="utf-8")
        self.assertNotIn("原始合照", text)
        for role in ("甲", "乙"):
            block = text.split("## " + role + "\n")[1].split("## ")[0]
            self.assertEqual(block.count("!["), 1)
            self.assertLess(block.index("![" + role), block.index("[试听" + role))
            self.assertIn("候选", block)
            self.assertNotIn("系列定声**", block)

    def test_renamed_archive_asset_must_match_actor(self):
        self.save()
        card = ("# 测试\n回目 v01 镜号01\n## 重要帧\n![开场](试图.png)\n"
                "## 人物与声音\n### 猴哥\n**形象**\n![猴哥](试图.png)\n"
                "**声音** WK-A\n[试听猴哥](试音.wav)\n")
        self.sheet.write_text(card, encoding="utf8")
        current = check.inspect(self.sheet, self.root)
        self.assertEqual([v["文件数"] for v in current.values()], [1, 1, 1])
        for bad in (card.replace("猴哥", "八戒"), card.replace("WK-A", "WK-AA"),
                    card.replace("试听猴哥", "试听八戒"), card.replace("## 人物与声音", "## 人物形象")):
            self.sheet.write_text(bad, encoding="utf8")
            with self.assertRaises(ValueError):
                check.inspect(self.sheet, self.root)

    def test_reused_unregistered_audio_rejected(self):
        self.img.with_name("另一人.png").write_bytes(b"look2")
        self.sheet.write_text("# 测试\n回目 v01\n## 重要帧\n![画面](试图.png)\n"
                              "## 人物与声音\n### 甲\n**形象**\n![甲](试图.png)\n"
                              "**声音** A-1\n[试听甲](试音.wav)\n"
                              "### 乙\n**形象**\n![乙](另一人.png)\n"
                              "**声音** B-1\n[试听乙](试音.wav)\n", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "共用"):
            check.inspect(self.sheet, self.root)


if __name__ == "__main__":
    unittest.main()
