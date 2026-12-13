"""把 Kaggle 的三个 CSV 变成本体里的五种对象，存进一个 SQLite 文件。

    python3 load.py                              # 读 data/raw/，默认只取 2015 年 1 月第一周
    python3 load.py --start 2015-03-01 --end 2015-03-31
    python3 load.py --raw data/fixture           # 用自带的小样例（假数据，只为跑通）

航空公司、机场、航班直接来自 CSV。
飞机和航班警报在 CSV 里没有现成的表，是从航班推出来的：
  飞机     = 航班里出现过的每个机尾号
  航班警报 = 到达延误 >= ALERT_DELAY_MINUTES 的每班航班
"""
import argparse
import csv
import os
import sqlite3
import sys

import ontology

CAUSES = {"AIR_SYSTEM_DELAY": "空管", "SECURITY_DELAY": "安检", "AIRLINE_DELAY": "航司自身",
          "LATE_AIRCRAFT_DELAY": "前序航班晚到", "WEATHER_DELAY": "天气"}


def _int(s):
    return int(float(s)) if s not in ("", None) else None


def build(raw, db_path, start, end):
    for f in ("airlines.csv", "airports.csv", "flights.csv"):
        if not os.path.exists(os.path.join(raw, f)):
            sys.exit(f"找不到 {os.path.join(raw, f)}。\n"
                     "请从 Kaggle 的 2015 Flight Delays and Cancellations 下载 "
                     "airlines.csv、airports.csv、flights.csv 放进 data/raw/，"
                     "或者先跑 make demo 用自带小样例。")
    for old in (db_path, db_path + "-journal"):   # 每次都从零重建，上次留下的一并清掉
        if os.path.exists(old):
            os.remove(old)
    db = sqlite3.connect(db_path)
    for stmt in ontology.ddl():
        db.execute(stmt)

    with open(os.path.join(raw, "airlines.csv"), newline="", encoding="utf-8-sig") as f:
        db.executemany("INSERT INTO airline VALUES (?,?)",
                       [(r["IATA_CODE"], r["AIRLINE"]) for r in csv.DictReader(f)])
    with open(os.path.join(raw, "airports.csv"), newline="", encoding="utf-8-sig") as f:
        db.executemany("INSERT INTO airport VALUES (?,?,?,?)",
                       [(r["IATA_CODE"], r["AIRPORT"], r["CITY"], r["STATE"])
                        for r in csv.DictReader(f)])
    airports = {r[0] for r in db.execute("SELECT code FROM airport")}

    seen = skipped_airport = duplicate = 0
    rows, tails = [], set()
    with open(os.path.join(raw, "flights.csv"), newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            date = f"{int(r['YEAR']):04d}-{int(r['MONTH']):02d}-{int(r['DAY']):02d}"
            if not (start <= date <= end):
                continue
            seen += 1
            origin, dest = r["ORIGIN_AIRPORT"], r["DESTINATION_AIRPORT"]
            # 原始数据里 2015 年 10 月整个月（约 48.6 万班）机场写的是 5 位数字编号，
            # 不是三字代码，和 airports.csv 对不上。这些航班连不到机场对象，所以不收，只计数。
            # 其余 11 个月没有这个问题。
            if origin not in airports or dest not in airports:
                skipped_airport += 1
                continue
            hhmm = r["SCHEDULED_DEPARTURE"].zfill(4)
            tail = r["TAIL_NUMBER"] or None
            if tail:
                tails.add(tail)
            cause_minutes = {cn: _int(r.get(col)) or 0 for col, cn in CAUSES.items()}
            top = max(cause_minutes, key=cause_minutes.get)
            rows.append({
                "flight_id": f"{date}_{r['AIRLINE']}{r['FLIGHT_NUMBER']}_{origin}_{hhmm}",
                "date": date, "airline": r["AIRLINE"], "flight_number": r["FLIGHT_NUMBER"],
                "tail_number": tail, "origin": origin, "destination": dest,
                "sched_dep": f"{hhmm[:2]}:{hhmm[2:]}",
                "dep_delay": _int(r["DEPARTURE_DELAY"]), "arr_delay": _int(r["ARRIVAL_DELAY"]),
                "cancelled": _int(r["CANCELLED"]) or 0, "distance": _int(r["DISTANCE"]),
                "main_cause": top if cause_minutes[top] > 0 else None,
                "prev_flight_id": None})

    # 算每班航班的"上一段"：把同一架飞机的航班按计划起飞时间排好，前后两班挨着的就是上下段。
    # 两种情况不连：取消的航班（没真飞）；上一班落地的机场不是这一班出发的机场
    # （说明中间缺了一段数据，硬连起来是错的）。
    by_tail = {}
    for row in rows:
        if row["tail_number"] and not row["cancelled"]:
            by_tail.setdefault(row["tail_number"], []).append(row)
    for legs in by_tail.values():
        legs.sort(key=lambda x: (x["date"], x["sched_dep"]))
        for prev, cur in zip(legs, legs[1:]):
            if prev["destination"] == cur["origin"]:
                cur["prev_flight_id"] = prev["flight_id"]

    cols = list(ontology.OBJECT_TYPES["flight"]["properties"])   # 列的顺序照本体里属性的顺序
    before = db.total_changes
    db.executemany(f"INSERT OR IGNORE INTO flight VALUES ({','.join('?' * len(cols))})",
                   [[row[c] for c in cols] for row in rows])
    loaded = db.total_changes - before
    duplicate = len(rows) - loaded
    db.executemany("INSERT INTO aircraft VALUES (?)", [(t,) for t in sorted(tails)])
    db.execute("INSERT INTO flight_alert "
               "SELECT 'A-' || flight_id, flight_id, arr_delay, '待处理', NULL, NULL, NULL "
               "FROM flight WHERE arr_delay >= ?", (ontology.ALERT_DELAY_MINUTES,))
    db.commit()

    print(f"日期范围 {start} ~ {end}：读到 {seen} 班")
    print(f"  机场代码对不上而跳过 {skipped_airport} 班，编号重复而跳过 {duplicate} 班")
    for name, t in ontology.OBJECT_TYPES.items():
        n = db.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
        print(f"  {t['cn']:<6} {n} 个")
    # 完整性检查：每条关系的外键都必须能找到对方。找不到就说明本体和数据对不上。
    for link in ontology.LINK_TYPES:
        pk = ontology.OBJECT_TYPES[link["to"]]["pk"]
        bad = db.execute(
            f"SELECT COUNT(*) FROM {link['from']} a WHERE a.{link['fk']} IS NOT NULL AND "
            f"NOT EXISTS (SELECT 1 FROM {link['to']} b WHERE b.{pk} = a.{link['fk']})").fetchone()[0]
        if bad:
            sys.exit(f"关系「{link['cn']}」有 {bad} 行找不到对应的{ontology.OBJECT_TYPES[link['to']]['cn']}")
    print(f"  {len(ontology.LINK_TYPES)} 条关系全部能连上")
    db.close()


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=os.path.join(here, "data", "raw"))
    ap.add_argument("--db", default=os.path.join(here, "aviation.db"))
    ap.add_argument("--start", default="2015-01-01")
    ap.add_argument("--end", default="2015-01-07")
    a = ap.parse_args()
    build(a.raw, a.db, a.start, a.end)
