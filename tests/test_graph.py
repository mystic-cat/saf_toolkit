"""The interaction graph's places and arrows (graph.py, 2.5.123)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_interact import edge, interact, piece, siren  # noqa: E402
import graph  # noqa: E402


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[3] < b[1] and b[3] < a[1]


def laid(ps, entry, size=(200, 120)):
    keys = [graph.BEGIN, *range(len(ps)), graph.END]
    pos = graph.place(ps, entry, {k: size for k in keys})
    return pos, {k: (x, y, x + size[0], y - size[1]) for k, (x, y) in pos.items()}


class Graph(unittest.TestCase):
    def test_every_box_has_its_own_place(self):
        ps = siren() + [piece("lost", interact.IDLE)]
        pos, boxes = laid(ps, "arrive")
        self.assertEqual(len(pos), len(ps) + 2)
        keys = list(boxes)
        for i, a in enumerate(keys):
            for b in keys[i + 1:]:
                self.assertFalse(overlap(boxes[a], boxes[b]), (a, b))

    def test_steps_go_right(self):
        ps = siren()
        pos, _boxes = laid(ps, "arrive")
        at = {p["id"]: pos[i][0] for i, p in enumerate(ps)}
        order = [pos[graph.BEGIN][0], at["arrive"], at["stand"], at["pet_start"], at["pet"], at["pet_end"]]
        self.assertEqual(order, sorted(set(order)))
        self.assertEqual(at["pet_end"], at["treat"])

    def arrows(self, ps, boxes, entry):
        out = []
        for k, b in boxes.items():
            for n, t in enumerate(graph.targets(ps, k, entry)):
                if t is not None:
                    out.append((k, (b[2], b[1] - 30 - 20 * n), t, (boxes[t][0], boxes[t][3] + 15)))
        return out

    def test_ways_back_go_round_every_box(self):
        ps = siren()
        _pos, boxes = laid(ps, "arrive")
        asked = self.arrows(ps, boxes, "arrive")
        ways = graph.ways(asked, boxes)
        backs = [(a, pts) for a, (pts, back) in zip(asked, ways) if back]
        self.assertEqual({ps[a[0]]["id"] for a, _p in backs}, {"pet_end", "treat", "harder"})
        for a, pts in backs:
            self.assertEqual((pts[0], pts[-1]), (a[1], a[3]))
            for p, q in zip(pts, pts[1:]):
                for t in range(1, 20):
                    x, y = p[0] + (q[0] - p[0]) * t / 20, p[1] + (q[1] - p[1]) * t / 20
                    for box in boxes.values():
                        self.assertFalse(box[0] < x < box[2] and box[3] < y < box[1], (a, (x, y)))

    def test_ways_back_to_different_boxes_do_not_share_a_line(self):
        ps = siren()
        _pos, boxes = laid(ps, "arrive")
        asked = self.arrows(ps, boxes, "arrive")
        down = {}
        for a, (pts, back) in zip(asked, graph.ways(asked, boxes)):
            if back:
                down.setdefault(max(p[0] for p in pts), set()).add(a[2])
                down.setdefault(min(p[1] for p in pts), set()).add(a[2])
        self.assertTrue(all(len(v) == 1 for v in down.values()), down)

    def test_an_arrow_that_leads_nowhere(self):
        ps = [piece("a", interact.IDLE, edge("", "advance", "x", "X"))]
        self.assertEqual(graph.targets(ps, 0, "a"), [None])
        self.assertTrue(any("does not lead anywhere" in p for p in interact.problems(ps, "a")))


if __name__ == "__main__":
    unittest.main()
