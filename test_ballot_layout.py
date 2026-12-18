import unittest
from unittest.mock import patch

import cv2
import numpy as np

import create
from alignment import crop_candidates
from classifier import classify_ballot


COLUMNS = ((30, 162), (234, 366), (438, 570))


class TestBallotLayout(unittest.TestCase):
    def test_generated_columns_and_crops(self):
        with patch.object(create, "draw_stamp", side_effect=lambda img, *a, **kw: img):
            image, _, _ = create.make_ballot()
        ballot = np.asarray(image)
        self.assertEqual(ballot.shape, (400, 600, 3))
        crops = crop_candidates(ballot)
        self.assertEqual(len(crops), 3)
        top_line = np.zeros(600, dtype=bool)
        for (left, right), crop in zip(COLUMNS, crops.values()):
            top_line[left:right + 1] = True
            np.testing.assert_array_equal(crop, ballot[80:371, left:right + 1])
        np.testing.assert_array_equal(ballot[80, :, 0] == 0, top_line)

        sample = np.full_like(ballot, 255)
        create.draw_stamp(sample, (300, 150))
        ink = np.flatnonzero(np.any(sample != 255, axis=(0, 2)))
        stamp_width = ink[-1] - ink[0] + 1
        for (_, right), (left, _) in zip(COLUMNS, COLUMNS[1:]):
            self.assertGreater(left - right - 1, stamp_width)

    def check_vote(self, status, winner, *centres, radius=20):
        image = np.full((400, 600, 3), 255, dtype=np.uint8)
        for centre in centres:
            cv2.circle(image, centre, radius, (0, 0, 220), 4, cv2.LINE_8)
        result = classify_ballot(image)
        self.assertEqual((result["status"], result["winner"]), (status, winner))
        return result

    def test_both_gaps(self):
        # 半徑 20、線寬 4，圓心離格線 22 px 時只有一列紅色像素碰到格線。
        for i, (left, right) in enumerate(((162, 234), (366, 438)), 1):
            middle = (left + right) // 2
            for offset in (0, 12, 22):
                with self.subTest(gap=i, offset=offset):
                    self.check_vote("valid", str(i), (left + offset, 150))
                    self.check_vote("valid", str(i + 1), (right - offset, 150))
            for x in (left + 23, middle, right - 23):
                with self.subTest(x=x):
                    result = self.check_vote("invalid", None, (x, 150))
                    expected = None if x == middle else str(i if x < middle else i+1)
                    self.assertEqual(result["nearest"], expected)
            self.check_vote("uncertain", None, (middle, 150), radius=43)

    def test_antialias_at_line(self):
        # 圓周外的淡色邊緣剛好落在黑線上時，不應多算一個像素。
        for x, winner in ((184, "1"), (185, None), (211, None), (212, "2")):
            image = np.full((400, 600, 3), 255, dtype=np.uint8)
            for left, right in COLUMNS:
                cv2.rectangle(image, (left, 80), (right, 370), (0, 0, 0), 2)
            create.draw_stamp(image, (x, 150))
            self.assertEqual(classify_ballot(image)["winner"], winner)

    def test_outside_and_blank(self):
        self.check_vote("invalid", None)
        self.check_vote("invalid", None, (300, 40))
        # 外接矩形蓋到 1 號右上角，圓形印文沒有碰到格線。
        self.check_vote("invalid", None, (180, 62))

    def test_multiple_marks(self):
        self.check_vote("valid", "2", (300, 150), (300, 300))
        self.check_vote("invalid", None, (150, 150), (246, 150))
        self.check_vote("invalid", None, (302, 150), (402, 179))  # 2 號欄內一章，欄外一章


if __name__ == "__main__":
    unittest.main()
