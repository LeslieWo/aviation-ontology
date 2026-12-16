"""The backend of the UI: a small server that uses only the standard library.

    python3 app.py            then open http://127.0.0.1:8920 in a browser

Note that nothing like "a flight connects to an airport" is hard-coded in this
file. Which related objects to show for an object is worked out entirely by
walking ontology.LINK_TYPES.
"""
import json
import os
import shutil
import sqlite3
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import actions
import ontology

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.environ.get("AVIATION_DB", os.path.join(HERE, "aviation.db"))
PORT = int(os.environ.get("PORT", 8920))   # if 8920 is taken, pick another: PORT=8921 python3 app.py


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    return db


def get_object(db, typ, oid):
    """One object = its own properties + the other objects you can reach along each link."""
    t = ontology.OBJECT_TYPES[typ]
    row = db.execute(f"SELECT *, {t['title']} AS _title FROM {typ} WHERE {t['pk']} = ?",
                     (oid,)).fetchone()
    if row is None:
        return None
    links = []
    for link in ontology.LINK_TYPES:
        if link["from"] == typ and row[link["fk"]] is not None:      # I point at something: at most one
            links.append({"label": link["label"], "type": link["to"],
                          **_linked(db, link["to"], ontology.OBJECT_TYPES[link["to"]]["pk"],
                                    row[link["fk"]])})
        if link["to"] == typ:                                         # others point at me: possibly many
            links.append({"label": link["reverse_label"], "type": link["from"],
                          **_linked(db, link["from"], link["fk"], oid)})
    return {"type": typ, "type_label": t["label"], "id": oid, "title": row["_title"],
            "properties": [{"name": p, "desc": d[1], "value": row[p]}
                           for p, d in t["properties"].items()],
            "links": links}


def _linked(db, typ, column, value, limit=200):
    # limit is the most objects one link will list. In the real data an aircraft can fly
    # more than 90 flights in a week; set this too low and the later days get cut off,
    # so you could no longer see "the earlier flights that day".
    t = ontology.OBJECT_TYPES[typ]
    count = db.execute(f"SELECT COUNT(*) FROM {typ} WHERE {column} = ?", (value,)).fetchone()[0]
    rows = db.execute(
        f"SELECT {t['pk']} AS id, {t['title']} AS title, {t.get('subtitle', 'NULL')} AS subtitle "
        f"FROM {typ} WHERE {column} = ? ORDER BY {t.get('order', t['pk'])} LIMIT ?", (value, limit)).fetchall()
    return {"count": count, "items": [dict(r) for r in rows]}


def list_objects(db, typ, prop=None, value=None, starts=None, limit=60000):
    """List the objects of one type, optionally filtered on one property: equal to a
    value, or starting with some text. The sandbox page uses it to fetch a whole day
    of flights at once. Returns "column names + rows of values", which is smaller
    than repeating the column names on every row."""
    t = ontology.OBJECT_TYPES[typ]
    cols = list(t["properties"])
    where, args = "", []
    if prop in t["properties"] and starts is not None:
        where, args = f"WHERE substr({prop}, 1, ?) = ?", [len(starts), starts]
    elif prop in t["properties"]:
        where, args = f"WHERE {prop} = ?", [value]
    rows = db.execute(f"SELECT {', '.join(cols)} FROM {typ} {where} LIMIT ?", args + [limit])
    return {"columns": cols, "rows": [list(r) for r in rows]}


def list_values(db, typ, prop):
    """Which values a property takes and how many of each. The sandbox page uses it
    to list the dates that have data."""
    if prop not in ontology.OBJECT_TYPES[typ]["properties"]:
        return []
    return [list(r) for r in db.execute(
        f"SELECT {prop}, COUNT(*) FROM {typ} GROUP BY {prop} ORDER BY {prop} LIMIT 500")]


def uniqueness(db, typ, prop):
    """Whether a property has repeated values. The design game uses it to check, against
    the real data, a pick for the primary key (the one property unique to each object)."""
    if prop not in ontology.OBJECT_TYPES[typ]["properties"]:
        return {}
    total, distinct = db.execute(f"SELECT COUNT(*), COUNT(DISTINCT {prop}) FROM {typ}").fetchone()
    worst = db.execute(f"SELECT {prop}, COUNT(*) FROM {typ} WHERE {prop} IS NOT NULL "
                       f"GROUP BY {prop} ORDER BY 2 DESC LIMIT 1").fetchone()
    return {"total": total, "distinct": distinct, "most_common": list(worst) if worst else None}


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


def ask_model():
    """The model behind the page's "Ask AI" box: whatever AGENT_PROVIDER asks for,
    else the logged-in Claude Code CLI if it is installed. None if neither."""
    from agent import llm
    if os.environ.get("AGENT_PROVIDER"):
        return llm.make_model()
    if shutil.which("claude"):
        return llm.ClaudeCLI()
    return None


def ask(db, question, alert_id=None, model=None):
    """Answer a question with the agent (agent/), which looks things up through the
    ontology tools and the wiki, and returns what it did so the page can show it."""
    from agent import run as agent_run
    question = (question or "").strip()
    if not question:
        return {"error": "Type a question first."}
    model = model or ask_model()
    if model is None:
        return {"error": "No model is set up. Install and log in to the Claude Code CLI, "
                         "or set AGENT_PROVIDER and that provider's key."}
    result = agent_run.run(question, db, model, open_alert=alert_id or None)
    short = lambda v: (s if len(s := json.dumps(v, ensure_ascii=False, default=str)) <= 400 else s[:400] + " ...")
    return {
        "answer": result["answer"], "error": result["error"],
        "citations": result["citations"],
        "steps": [{"tool": c["tool"], "input": c["input"], "output": short(c["output"])}
                  for c in result["tool_calls"]],
        "changed_alert": any(c["tool"] in actions.RUN and not c["output"].get("rejected") and not c["output"].get("error")
                             for c in result["tool_calls"]),
        "model": ", ".join(result["served_models"]) or getattr(model, "model", ""),
        "provider": getattr(model, "provider", ""),
    }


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
        pages = {"/": "index.html", "/map": "map.html", "/design": "design.html"}   # toy sandbox, design game
        if url.path in pages:
            with open(os.path.join(HERE, "web", pages[url.path]), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        db = connect()
        try:
            if url.path == "/api/ontology":
                return self._send(200, {"object_types": ontology.OBJECT_TYPES,
                                        "link_types": ontology.LINK_TYPES,
                                        "action_types": ontology.ACTION_TYPES,
                                        "statuses": ontology.STATUSES,
                                        "alert_rule": ontology.ALERT_DELAY_MINUTES})
            if url.path == "/api/objects" and q.get("type") in ontology.OBJECT_TYPES:
                return self._send(200, list_objects(db, q["type"], q.get("prop"), q.get("value"),
                                                    q.get("starts")))
            if url.path == "/api/values" and q.get("type") in ontology.OBJECT_TYPES:
                return self._send(200, list_values(db, q["type"], q.get("prop")))
            if url.path == "/api/unique" and q.get("type") in ontology.OBJECT_TYPES:
                return self._send(200, uniqueness(db, q["type"], q.get("prop")))
            if url.path == "/api/alerts":
                return self._send(200, list_alerts(db, q.get("status")))
            if url.path == "/api/object" and q.get("type") in ontology.OBJECT_TYPES:
                obj = get_object(db, q["type"], q.get("id", ""))
                return self._send(200, obj) if obj else self._send(404, {"error": "No such object"})
            if url.path == "/api/log":
                rows = db.execute("SELECT at, actor, action, params FROM action_log "
                                  "WHERE alert_id = ? ORDER BY id DESC", (q.get("alert_id"),))
                return self._send(200, [{**dict(r), "action": ontology.ACTION_TYPES[r["action"]]["label"]}
                                        for r in rows])
            self._send(404, {"error": "No such address"})
        finally:
            db.close()

    def do_POST(self):
        if urlparse(self.path).path == "/api/ask":
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except ValueError:
                return self._send(400, {"error": "Malformed request"})
            db = connect()
            try:
                return self._send(200, ask(db, body.get("question"), body.get("alert_id")))
            except Exception as e:          # the page shows the reason instead of hanging
                return self._send(500, {"error": f"The agent failed: {e}"})
            finally:
                db.close()
        if urlparse(self.path).path != "/api/action":
            return self._send(404, {"error": "No such address"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            run = actions.RUN[body["action"]]
        except (ValueError, KeyError):
            return self._send(400, {"error": "Malformed request or no such action"})
        db = connect()
        try:
            after = run(db, body.get("alert_id"), body.get("actor") or "me", **body.get("params", {}))
            self._send(200, {"ok": True, "alert": after})
        except actions.Rejected as e:
            self._send(409, {"ok": False, "error": str(e)})
        except TypeError:
            self._send(400, {"ok": False, "error": "Wrong parameters for this action"})
        finally:
            db.close()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if not os.path.exists(DB):
        sys.exit("No database yet. Run make load (real data) or make demo (tiny sample) first.")
    print(f"Open http://127.0.0.1:{PORT}   press Ctrl+C to stop")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
