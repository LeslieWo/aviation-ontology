"""本体的类型层：这个项目里"有什么东西、它们怎么连、能对它们做什么"。

整个项目只有这一个文件在定义业务概念。建库（load.py）、动作（actions.py）、
界面（app.py）都是读这里的定义干活，自己不写死任何表名和关联。
想加一个对象或一条关系，改这里就够了。

对照 Palantir Foundry 的叫法：
  OBJECT_TYPES  = Object Type（对象类型）   例：航班
  properties    = Property（属性）          例：到达延误分钟数
  LINK_TYPES    = Link Type（关系类型）     例：航班 → 出发机场
  ACTION_TYPES  = Action Type（动作类型）   例：把警报分配给某人
"""

# 警报规则：到达延误达到这个分钟数，就为这班航班生成一条警报。
ALERT_DELAY_MINUTES = 60

OBJECT_TYPES = {
    "airline": {
        "cn": "航空公司",
        "pk": "code",
        "title": "name",                      # 界面上用哪个表达式当这个对象的名字
        "properties": {
            "code": ("text", "二字代码，如 AA"),
            "name": ("text", "公司全名"),
        },
    },
    "airport": {
        "cn": "机场",
        "pk": "code",
        "title": "code || ' ' || name",
        "properties": {
            "code": ("text", "三字代码，如 JFK"),
            "name": ("text", "机场全名"),
            "city": ("text", "所在城市"),
            "state": ("text", "所在州"),
        },
    },
    "aircraft": {
        "cn": "飞机",
        "pk": "tail_number",
        "title": "tail_number",
        "properties": {
            "tail_number": ("text", "机尾号，一架飞机的唯一编号"),
        },
    },
    "flight": {
        "cn": "航班",
        "pk": "flight_id",
        "title": "airline || flight_number || ' ' || origin || '→' || destination || ' ' || date",
        # 一串航班在列表里按什么排：先日期、再计划起飞时刻，
        # 这样同一架飞机一天飞的几段是按先后排的。不写这一项的对象就按主键排。
        "order": "date, sched_dep",
        # 列表里跟在名字后面的一行小字
        "subtitle": "CASE WHEN cancelled = 1 THEN '已取消' ELSE sched_dep || ' 起飞，到达延误 ' || COALESCE(arr_delay, '?') || ' 分钟' END",
        "properties": {
            "flight_id": ("text", "航班编号：日期_航司航班号_出发机场_计划起飞时刻"),
            "date": ("text", "飞行日期"),
            "airline": ("text", "承运航空公司代码"),
            "flight_number": ("text", "航班号"),
            "tail_number": ("text", "执飞飞机的机尾号，可能为空"),
            "origin": ("text", "出发机场代码"),
            "destination": ("text", "到达机场代码"),
            "sched_dep": ("text", "计划起飞时刻 HH:MM"),
            "dep_delay": ("int", "起飞延误分钟，负数是提前"),
            "arr_delay": ("int", "到达延误分钟，负数是提前"),
            "cancelled": ("int", "1 = 取消"),
            "distance": ("int", "航程（英里）"),
            "main_cause": ("text", "延误主因：数据里五类延误分钟数中最大的那类"),
            "prev_flight_id": ("text", "同一架飞机的上一段航班的编号，找不到就为空"),
        },
    },
    "flight_alert": {
        "cn": "航班警报",
        "pk": "alert_id",
        "title": "'延误 ' || delay_minutes || ' 分钟'",
        "subtitle": "status",
        "properties": {
            "alert_id": ("text", "警报编号：A-航班编号"),
            "flight_id": ("text", "这条警报说的是哪班航班"),
            "delay_minutes": ("int", "到达延误分钟"),
            "status": ("text", "状态：待处理 / 处理中 / 已处理"),
            "priority": ("text", "优先级：高 / 中 / 低，没定之前为空"),
            "assignee": ("text", "负责人，没分配之前为空"),
            "resolution_note": ("text", "处理结论"),
        },
    },
}

# 一条关系 = "from 对象的 fk 属性，存的是 to 对象的主键"。
# cn 是从 from 看过去的叫法，reverse_cn 是从 to 看回来的叫法。
LINK_TYPES = [
    {"from": "flight", "fk": "origin", "to": "airport",
     "cn": "出发机场", "reverse_cn": "从这里出发的航班"},
    {"from": "flight", "fk": "destination", "to": "airport",
     "cn": "到达机场", "reverse_cn": "飞到这里的航班"},
    {"from": "flight", "fk": "airline", "to": "airline",
     "cn": "承运航空公司", "reverse_cn": "承运的航班"},
    {"from": "flight", "fk": "tail_number", "to": "aircraft",
     "cn": "执飞飞机", "reverse_cn": "这架飞机飞过的航班"},
    {"from": "flight_alert", "fk": "flight_id", "to": "flight",
     "cn": "对应航班", "reverse_cn": "这班航班的警报"},
    # 这条关系两头都是航班（对象自己连自己，Foundry 里也允许）。
    # "上一段"怎么算见 load.py：同一架飞机、按计划起飞时间紧挨着的前一班，
    # 而且它落地的机场必须就是这一班出发的机场。
    {"from": "flight", "fk": "prev_flight_id", "to": "flight",
     "cn": "同一架飞机的上一段航班", "reverse_cn": "同一架飞机的下一段航班"},
]

# 动作 = 用户能对对象做的、带规则的修改。规则的实现在 actions.py。
ACTION_TYPES = {
    "set_priority": {
        "cn": "定优先级",
        "on": "flight_alert",
        "params": {"priority": "高 / 中 / 低"},
        "rule": "已处理的警报不能再改优先级",
    },
    "assign": {
        "cn": "分配负责人",
        "on": "flight_alert",
        "params": {"assignee": "负责人名字"},
        "rule": "已处理的警报不能再分配；分配后状态变为 处理中",
    },
    "resolve": {
        "cn": "标记已处理",
        "on": "flight_alert",
        "params": {"note": "处理结论，必填"},
        "rule": "必须先分配负责人才能标记已处理；状态变为 已处理",
    },
}

STATUSES = ("待处理", "处理中", "已处理")
PRIORITIES = ("高", "中", "低")


def ddl():
    """从上面的定义生成建表语句。表结构不另写一份，所以不会和本体对不上。"""
    out = []
    for name, t in OBJECT_TYPES.items():
        cols = []
        for prop, (typ, _desc) in t["properties"].items():
            sql_type = "INTEGER" if typ == "int" else "TEXT"
            cols.append(f"{prop} {sql_type}" + (" PRIMARY KEY" if prop == t["pk"] else ""))
        out.append(f"CREATE TABLE {name} ({', '.join(cols)})")
    for link in LINK_TYPES:   # 关系要走的列都建索引，界面沿关系跳转才快
        out.append(f"CREATE INDEX ix_{link['from']}_{link['fk']} ON {link['from']}({link['fk']})")
    out.append("CREATE TABLE action_log (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, "
               "actor TEXT, action TEXT, alert_id TEXT, params TEXT, before TEXT, after TEXT)")
    return out
