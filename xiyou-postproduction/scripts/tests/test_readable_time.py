"""只测已标注的区间，不依赖真实剧集、网络和渲染工具。"""
import csv
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch


base = Path(__file__).resolve().parents[1]
if (base / 'verify_video.py').is_file():
    script = base / 'verify_video.py'
    template = base.parent / '模板/画内文字留读.csv'
else:
    skill = base / 'skills/xiyou-antifraud-short-drama'
    script = skill / 'scripts/verify_video.py'
    template = skill / 'assets/templates/screen-text.csv'
spec = importlib.util.spec_from_file_location('verify_video', script)
verify = importlib.util.module_from_spec(spec)
spec.loader.exec_module(verify)


class ReadableTimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / '区间.csv'
        self.clock = [Fraction(i, 30) for i in range(121)]

    def check(self, *intervals):
        header = template.read_text(encoding='utf-8-sig').strip().split(',')
        with self.path.open('w', newline='', encoding='utf-8-sig') as stream:
            out = csv.DictWriter(stream, fieldnames=header)
            out.writeheader()
            for a, b in intervals:
                out.writerow({'原镜号': '007', '准确正文': '转账金额 1,000',
                              '成片清晰入帧含': a, '成片清晰出帧不含': b})
        return verify.check_screen_text(self.path, self.clock)

    def test_boundary_at_30fps_and_end_of_video(self):
        report = self.check((0, 29), (30, 60), (90, 120))
        self.assertEqual([item['满1秒'] for item in report['区间']], [False, True, True])
        self.assertEqual(len(report['问题']), 1)
        self.assertFalse(self.check((0, 30), (61, 120))['问题'])

    def test_interrupted_or_changed_content_is_not_summed(self):
        self.assertEqual(len(self.check((10, 25), (26, 41))['问题']), 2)

    def test_missing_or_invalid_measurements(self):
        self.assertTrue(self.check()['问题'])
        for interval in [('', ''), ('', 30), (-1, 35), (40, 40), (41, 5), (1, 121), ('1.0', 35)]:
            with self.subTest(interval=interval):
                self.assertTrue(self.check(interval)['问题'])
        self.path.write_text('原镜号,准确正文\n001,回执\n', encoding='utf-8')
        with self.assertRaises(ValueError):
            verify.check_screen_text(self.path, self.clock)

    def test_actual_timestamps_override_average(self):
        # 30 frames last 999ms. Last frame then makes a total of exactly 1s.
        pts = [100 + i * 33 for i in range(30)] + [1099]
        frames = [{'best_effort_timestamp': n} for n in pts]
        frames[-1]['duration'] = 1
        result = Mock(returncode=0, stdout=json.dumps({'frames': frames}))
        with patch.object(verify.subprocess, 'run', return_value=result):
            self.clock = verify.video_clock(self.path, '1/1000')
        self.assertEqual(len(self.check((0, 30))['问题']), 1)
        self.assertFalse(self.check((0, 31))['问题'])

    def test_unknown_end_or_invalid_clock(self):
        self.clock[-1] = None
        self.assertTrue(self.check((0, 120))['问题'])
        self.assertFalse(self.check((0, 119))['问题'])
        duplicate = [{'best_effort_timestamp': 1}] * 2
        result = Mock(returncode=0, stdout=json.dumps({'frames': duplicate}))
        with patch.object(verify.subprocess, 'run', return_value=result):
            with self.assertRaises(ValueError):
                verify.video_clock(self.path, '1/30')


if __name__ == '__main__':
    unittest.main()
