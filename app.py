"""界面的后端：一个只用标准库的小服务器。

    python3 app.py            然后浏览器打开 http://127.0.0.1:8920

注意这个文件里没有写死任何一条"航班连机场"之类的关联。
看一个对象时该显示哪些关联对象，全是照 ontology.LINK_TYPES 走出来的。
"""
import json
import os
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import actions
import ontology

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("AVIATION_DB", os.path.join(HERE, "aviation.db"))
PORT = 8920


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db


def get_object(db, typ, oid):
    """一个对象 = 它自己的属性 + 沿每条关系能走到的其他对象。"""
    t = ontology.OBJECT_TYPES[typ]
    row = db.execute(f"SELECT *, {t['title']} AS _title FROM {typ} WHERE {t['pk']} = ?",
                     (oid,)).fetchone()
    if row is None:
        return None
    links = []
    for link in ontology.LINK_TYPES:
        if link["from"] == typ and row[link["fk"]] is not None:      # 我指向别人：最多一个
            links.append({"label": link["cn"], "type": link["to"],
                          **_linked(db, link["to"], ontology.OBJECT_TYPES[link["to"]]["pk"],
                                    row[link["fk"]])})
        if link["to"] == typ:                                         # 别人指向我：可能很多个
            links.append({"label": link["reverse_cn"], "type": link["from"],
                          **_linked(db, link["from"], link["fk"], oid)})
    return {"type": typ, "type_cn": t["cn"], "id": oid, "title": row["_title"],
            "properties": [{"name": p, "desc": d[1], "value": row[p]}
                           for p, d in t["properties"].items()],
            "links": links}


def _linked(db, typ, column, value, limit=200):
    # limit 是一条关系最多列出多少个。真实数据里一架飞机一周能飞 90 多班，
    # 定得太小，后几天的航班会被截掉，就看不到"当天的前序航班"了。
    t = ontology.OBJECT_TYPES[typ]
    count = db.execute(f"SELECT COUNT(*) FROM {typ} WHERE {column} = ?", (value,)).fetchone()[0]
    rows = db.execute(
        f"SELECT {t['pk']} AS id, {t['title']} AS title, {t.get('subtitle', 'NULL')} AS subtitle "
        f"FROM {typ} WHERE {column} = ? ORDER BY {t.get('order', t['pk'])} LIMIT ?", (value, limit)).fetchall()
    return {"count": count, "items": [dict(r) for r in rows]}


def list_alerts(db, status):
    where, args = "", []
    if status in ontology.STATUSES:
        where, args = "WHERE a.status = ?", [status]
    title = ontology.OBJECT_TYPES["flight"]["title"]
    rows = db.execute(
        f"SELECT a.alert_id, a.delay_minutes, a.status, a.priority, a.assignee, "
        f"f.main_cause, (SELECT {title} FROM flight WHERE flight_id = a.flight_id) AS flight "
        f"FROM flight_alert a JOIN flight f USING (flight_id) {where} "
        f"ORDER BY a.delay_minutes DESC LIMIT 200", args).fetchall()
    counts = dict(db.execute("SELECT status, COUNT(*) FROM flight_alert GROUP BY status").fetchall())
    return {"counts": counts, "alerts": [dict(r) for r in rows]}


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/":
            with open(os.path.join(HERE, "web", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        db = connect()
        try:
            if url.path == "/api/ontology":
                return self._send(200, {"object_types": ontology.OBJECT_TYPES,
                                        "link_types": ontology.LINK_TYPES,
                                        "action_types": ontology.ACTION_TYPES,
                                        "alert_rule": ontology.ALERT_DELAY_MINUTES})
            if url.path == "/api/alerts":
                return self._send(200, list_alerts(db, q.get("status")))
            if url.path == "/api/object" and q.get("type") in ontology.OBJECT_TYPES:
                obj = get_object(db, q["type"], q.get("id", ""))
                return self._send(200, obj) if obj else self._send(404, {"error": "没有这个对象"})
            if url.path == "/api/log":
                rows = db.execute("SELECT at, actor, action, params FROM action_log "
                                  "WHERE alert_id = ? ORDER BY id DESC", (q.get("alert_id"),))
                return self._send(200, [{**dict(r), "action": ontology.ACTION_TYPES[r["action"]]["cn"]}
                                        for r in rows])
            self._send(404, {"error": "没有这个地址"})
        finally:
            db.close()

    def do_POST(self):
        if urlparse(self.path).path != "/api/action":
            return self._send(404, {"error": "没有这个地址"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            run = actions.RUN[body["action"]]
        except (ValueError, KeyError):
            return self._send(400, {"error": "请求格式不对或没有这个动作"})
        db = connect()
        try:
            after = run(db, body.get("alert_id"), body.get("actor") or "我", **body.get("params", {}))
            self._send(200, {"ok": True, "alert": after})
        except actions.Rejected as e:
            self._send(409, {"ok": False, "error": str(e)})
        except TypeError:
            self._send(400, {"ok": False, "error": "动作参数不对"})
        finally:
            db.close()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if not os.path.exists(DB):
        sys.exit("还没有数据库。先跑 make load（真实数据）或 make demo（小样例）。")
    print(f"打开 http://127.0.0.1:{PORT}   按 Ctrl+C 停止")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
