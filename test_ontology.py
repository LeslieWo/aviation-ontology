"""用自带小样例检查：建库对不对、关系走不走得通、动作规则拦不拦得住。

    python3 test_ontology.py
"""
import os
import sqlite3
import tempfile
import unittest

import actions
import app
import load
import ontology

HERE = os.path.dirname(os.path.abspath(__file__))


class Case(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = os.path.join(tempfile.mkdtemp(), "t.db")
        load.build(os.path.join(HERE, "data", "fixture"), cls.path, "2015-01-01", "2015-01-07")

    def setUp(self):
        self.db = sqlite3.connect(self.path)
        self.db.row_factory = sqlite3.Row

    def tearDown(self):
        self.db.close()

    def count(self, table):
        return self.db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def test_load(self):
        # 10 行里：1 行在日期外，1 行机场是数字编号 -> 剩 8 班
        self.assertEqual(self.count("flight"), 8)
        self.assertEqual(self.count("aircraft"), 3)          # N101AA N202AA N303DL
        # 延误 95、120、70、60 生成警报；59 分钟和取消的不生成
        self.assertEqual(self.count("flight_alert"), 4)
        row = self.db.execute("SELECT sched_dep, main_cause FROM flight WHERE flight_number='55'").fetchone()
        self.assertEqual(row["sched_dep"], "00:05")
        self.assertIsNone(row["main_cause"])
        # 上一段航班：1 月 2 日这班从 JFK 出发，但同一架飞机前一班落在 LAX，接不上，所以不连
        prev = dict(self.db.execute("SELECT flight_id, prev_flight_id FROM flight").fetchall())
        self.assertIsNone(prev["2015-01-02_AA100_JFK_0600"])
        self.assertEqual(prev["2015-01-01_DL401_JFK_1300"], "2015-01-01_DL400_ATL_0900")
        self.assertEqual(sum(v is not None for v in prev.values()), 3)

    def test_links(self):
        # 从一条警报出发，沿关系走到飞机，再走回这架飞机的所有航班
        alert = app.get_object(self.db, "flight_alert", "A-2015-01-01_AA210_ORD_1000")
        flight_link = next(l for l in alert["links"] if l["label"] == "对应航班")
        flight = app.get_object(self.db, "flight", flight_link["items"][0]["id"])
        labels = {l["label"] for l in flight["links"]}
        self.assertEqual(labels, {"出发机场", "到达机场", "承运航空公司", "执飞飞机", "这班航班的警报",
                                  "同一架飞机的上一段航班", "同一架飞机的下一段航班"})
        # 这班是 N101AA 当天第二段：上一段是 JFK→ORD，下一段是 DFW→LAX
        by_label = {l["label"]: l for l in flight["links"]}
        self.assertEqual([i["id"] for i in by_label["同一架飞机的上一段航班"]["items"]],
                         ["2015-01-01_AA100_JFK_0600"])
        self.assertEqual([i["id"] for i in by_label["同一架飞机的下一段航班"]["items"]],
                         ["2015-01-01_AA20_DFW_1400"])
        plane = next(l for l in flight["links"] if l["label"] == "执飞飞机")["items"][0]["id"]
        self.assertEqual(plane, "N101AA")
        flown = app.get_object(self.db, "aircraft", plane)["links"][0]
        self.assertEqual(flown["count"], 4)
        # 列出来要按起飞先后排，不是按航班号排。真实数据里航班号和先后没关系，
        # 所以假数据里当天第三段故意用了一个小航班号（20）。
        self.assertEqual([i["id"] for i in flown["items"][:3]],
                         ["2015-01-01_AA100_JFK_0600", "2015-01-01_AA210_ORD_1000",
                          "2015-01-01_AA20_DFW_1400"])

    def test_action_rules(self):
        a = "A-2015-01-01_AA100_JFK_0600"
        with self.assertRaises(actions.Rejected):            # 没分配就想结案
            actions.resolve(self.db, a, "我", "已改签")
        with self.assertRaises(actions.Rejected):            # 优先级乱填
            actions.set_priority(self.db, a, "我", "紧急")
        self.assertEqual(self.count("action_log"), 0)        # 被拒绝的动作不留痕、不改数据
        actions.set_priority(self.db, a, "我", "高")
        self.assertEqual(actions.assign(self.db, a, "我", "小王")["status"], "处理中")
        with self.assertRaises(actions.Rejected):            # 结论不能空
            actions.resolve(self.db, a, "小王", "  ")
        self.assertEqual(actions.resolve(self.db, a, "小王", "已改签")["status"], "已处理")
        for again in (lambda: actions.set_priority(self.db, a, "我", "低"),
                      lambda: actions.assign(self.db, a, "我", "小李"),
                      lambda: actions.resolve(self.db, a, "我", "再来一次")):
            with self.assertRaises(actions.Rejected):        # 已处理的不能再动
                again()
        self.assertEqual(self.count("action_log"), 3)


if __name__ == "__main__":
    unittest.main()
