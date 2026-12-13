"""三个动作的实现。

动作和直接 UPDATE 的区别有两点，这也是本体里要有"动作"这一层的原因：
  1. 先过规则。不合规则的修改会被拒绝，并说明原因。
  2. 留痕。每次成功的动作都在 action_log 里记下谁、什么时候、改之前和改之后。
"""
import datetime
import json

import ontology


class Rejected(Exception):
    """动作没通过规则。"""


def _alert(db, alert_id):
    cur = db.execute("SELECT * FROM flight_alert WHERE alert_id = ?", (alert_id,))
    row = cur.fetchone()
    if row is None:
        raise Rejected(f"没有这条警报：{alert_id}")
    return dict(zip([c[0] for c in cur.description], row))


def _apply(db, action, alert_id, actor, params, before, changes):
    sets = ", ".join(f"{k} = ?" for k in changes)
    db.execute(f"UPDATE flight_alert SET {sets} WHERE alert_id = ?", (*changes.values(), alert_id))
    after = {**before, **changes}
    db.execute("INSERT INTO action_log (at, actor, action, alert_id, params, before, after) "
               "VALUES (?,?,?,?,?,?,?)",
               (datetime.datetime.now().isoformat(timespec="seconds"), actor, action, alert_id,
                json.dumps(params, ensure_ascii=False), json.dumps(before, ensure_ascii=False),
                json.dumps(after, ensure_ascii=False)))
    db.commit()
    return after


def set_priority(db, alert_id, actor, priority):
    before = _alert(db, alert_id)
    if priority not in ontology.PRIORITIES:
        raise Rejected("优先级只能是 高 / 中 / 低")
    if before["status"] == "已处理":
        raise Rejected("已处理的警报不能再改优先级")
    return _apply(db, "set_priority", alert_id, actor, {"priority": priority}, before,
                  {"priority": priority})


def assign(db, alert_id, actor, assignee):
    before = _alert(db, alert_id)
    assignee = (assignee or "").strip()
    if not assignee:
        raise Rejected("负责人不能为空")
    if before["status"] == "已处理":
        raise Rejected("已处理的警报不能再分配")
    return _apply(db, "assign", alert_id, actor, {"assignee": assignee}, before,
                  {"assignee": assignee, "status": "处理中"})


def resolve(db, alert_id, actor, note):
    before = _alert(db, alert_id)
    note = (note or "").strip()
    if not note:
        raise Rejected("处理结论必填")
    if before["status"] == "已处理":
        raise Rejected("这条警报已经处理过了")
    if not before["assignee"]:
        raise Rejected("必须先分配负责人才能标记已处理")
    return _apply(db, "resolve", alert_id, actor, {"note": note}, before,
                  {"resolution_note": note, "status": "已处理"})


RUN = {"set_priority": set_priority, "assign": assign, "resolve": resolve}
assert set(RUN) == set(ontology.ACTION_TYPES), "actions.py 和 ontology.py 的动作清单对不上"
