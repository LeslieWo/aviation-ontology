"""The agent's tools, generated from ontology.py.

Nothing in this file names a particular object type, link or action. Add one to
ontology.py and the agent can use it at once, the same way the UI shows a new
link without a line of app.py changing.

Reading tools:  get_object, follow_link, list_links
Action tools:   one per entry in ontology.ACTION_TYPES, each a thin wrapper
                around the function of the same name in actions.py
Wiki tool:      search_wiki, only when the wiki/ package exists
"""
import importlib
import inspect
import os
import sqlite3

import actions
import app
import ontology

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# A link from a big airport reaches thousands of flights. The model needs the
# count and the first few, not a page it would have to read through.
LINK_LIST_LIMIT = 25

TYPE_NAMES = list(ontology.OBJECT_TYPES)
LINK_LABELS = sorted({lk["label"] for lk in ontology.LINK_TYPES} |
                     {lk["reverse_label"] for lk in ontology.LINK_TYPES})


def _label(object_type):
    return ontology.OBJECT_TYPES[object_type]["label"]


def links_from(object_type):
    """Every link that can be followed from this type, keyed by the label it has
    when read from this end. A link is stored once, from its `from` end; read
    from its `to` end it goes by `reverse_label` (as in app.get_object)."""
    out = {}
    for link in ontology.LINK_TYPES:
        if link["from"] == object_type:
            out[link["label"]] = (link, "forward")
        if link["to"] == object_type:
            out[link["reverse_label"]] = (link, "reverse")
    return out


def find_wiki_search():
    """The teammate's wiki.search(query, k) if the wiki/ package exists, else None."""
    if not os.path.isdir(os.path.join(ROOT, "wiki")):
        return None
    try:
        wiki = importlib.import_module("wiki")
    except ImportError:
        return None
    search = getattr(wiki, "search", None)
    # The agreed contract is wiki.search(query, k). The package may export the
    # function itself, or only have the submodule wiki/search.py that defines it.
    if search is None or inspect.ismodule(search):
        try:
            search = importlib.import_module("wiki.search").search
        except (ImportError, AttributeError):
            return None
    return search


def _object_type_schema():
    return {"type": "string", "enum": TYPE_NAMES,
            "description": "Object type: " + ", ".join(f"{n} ({_label(n)})" for n in TYPE_NAMES)}


def _object_id_schema():
    keys = "; ".join(f"{_label(n)}: {t['pk']}" for n, t in ontology.OBJECT_TYPES.items())
    return {"type": "string", "description": "The object's primary key (" + keys + ")"}


def _schema(properties):
    return {"type": "object", "properties": properties, "required": list(properties),
            "additionalProperties": False}


def _reading_specs():
    return [
        {"name": "get_object",
         "description": "Return the properties of one object, found by its type ("
                        + ", ".join(_label(n) for n in TYPE_NAMES) + ") and primary key.",
         "input_schema": _schema({"object_type": _object_type_schema(),
                                  "object_id": _object_id_schema()})},
        {"name": "follow_link",
         "description": "Follow a link from one object, such as "
                        + ", ".join(f"'{lk['label']}'" for lk in ontology.LINK_TYPES[-2:])
                        + f", and return the linked objects (the total count and at most "
                          f"{LINK_LIST_LIMIT} of them).",
         "input_schema": _schema({"object_type": _object_type_schema(),
                                  "object_id": _object_id_schema(),
                                  "link_label": {"type": "string", "enum": LINK_LABELS,
                                                 "description": "The link's label, as list_links gives it"}})},
        {"name": "list_links",
         "description": "List the labels of the links that can be followed from an object type.",
         "input_schema": _schema({"object_type": _object_type_schema()})},
    ]


def _action_spec(name, action):
    on = ontology.OBJECT_TYPES[action["on"]]
    props = {on["pk"]: {"type": "string", "description": f"The {on['label']}'s {on['pk']}"}}
    for param, hint in action["params"].items():
        # No JSON-schema enum here, on purpose: actions.py is the one place that
        # checks parameter values, so a bad value is rejected by the rule, with a
        # reason, rather than silently steered away by the schema.
        desc = "One of: " + hint if " / " in hint else hint
        props[param] = {"type": "string", "description": desc}
    return {"name": name,
            "description": f"{action['label']} on a {on['label']}; rule: {action['rule']}.",
            "input_schema": _schema(props)}


class Toolbox:
    """The tools, bound to one database connection and one actor name.

    `actor` is what actions.py writes into action_log, so every change the agent
    makes is traceable to the agent. `wiki_search` is "auto" (use wiki/ if it
    exists), None (no wiki tool), or a function with wiki.search's signature.
    """

    def __init__(self, db, actor="agent", wiki_search="auto"):
        self.db = db
        # Reads go through a cursor that returns rows by column name, as
        # app._linked expects, without changing how the caller's connection
        # returns rows. Actions get the connection itself, since they commit.
        self.read = db.cursor()
        self.read.row_factory = sqlite3.Row
        self.actor = actor
        self.wiki_search = find_wiki_search() if wiki_search == "auto" else wiki_search

    def specs(self):
        """The tool definitions sent to the model: name, description, JSON schema."""
        specs = _reading_specs()
        specs += [_action_spec(name, a) for name, a in ontology.ACTION_TYPES.items()]
        if self.wiki_search is not None:
            specs.append({
                "name": "search_wiki",
                "description": "Search the team's operations wiki (procedures, data definitions "
                               "and caveats) and return the best sections with their page and section.",
                "input_schema": _schema({"query": {"type": "string", "description": "What to look for"}})})
        return specs

    def call(self, name, args):
        """Run one tool. Always returns a dict; problems come back as {"error": ...}
        so the model can read them and correct itself."""
        args = dict(args or {})
        try:
            if name == "get_object":
                return self.get_object(args["object_type"], args["object_id"])
            if name == "follow_link":
                return self.follow_link(args["object_type"], args["object_id"], args["link_label"])
            if name == "list_links":
                return self.list_links(args["object_type"])
            if name in ontology.ACTION_TYPES:
                return self.act(name, args)
            if name == "search_wiki" and self.wiki_search is not None:
                return {"results": self.wiki_search(args["query"], k=3)}
        except KeyError as e:
            return {"error": f"Missing argument {e} for {name}"}
        return {"error": f"No tool named {name}"}

    def _check_type(self, object_type):
        if object_type not in ontology.OBJECT_TYPES:
            return {"error": f"No object type {object_type!r}; types are " + ", ".join(TYPE_NAMES)}
        return None

    def get_object(self, object_type, object_id):
        bad = self._check_type(object_type)
        if bad:
            return bad
        t = ontology.OBJECT_TYPES[object_type]
        row = self.read.execute(f"SELECT *, {t['title']} AS _title FROM {object_type} WHERE {t['pk']} = ?",
                              (object_id,)).fetchone()
        if row is None:
            return {"error": f"No {t['label']} with {t['pk']} = {object_id!r}"}
        return {"type": object_type, "id": object_id, "title": row["_title"],
                "properties": {p: row[p] for p in t["properties"]}}

    def list_links(self, object_type):
        bad = self._check_type(object_type)
        if bad:
            return bad
        return {"object_type": object_type,
                "links": [{"label": label, "to_type": link["to"] if way == "forward" else link["from"]}
                          for label, (link, way) in links_from(object_type).items()]}

    def follow_link(self, object_type, object_id, link_label):
        found = self.get_object(object_type, object_id)
        if "error" in found:
            return found
        links = links_from(object_type)
        if link_label not in links:
            return {"error": f"A {_label(object_type)} has no link {link_label!r}; its links are "
                             + ", ".join(repr(x) for x in links)}
        link, way = links[link_label]
        if way == "forward":     # this object holds the key of the one it points at: at most one
            target, column, value = link["to"], ontology.OBJECT_TYPES[link["to"]]["pk"], \
                found["properties"][link["fk"]]
        else:                    # other objects hold this object's key: possibly many
            target, column, value = link["from"], link["fk"], object_id
        out = {"from": {"type": object_type, "id": object_id}, "link": link_label, "to_type": target}
        if value is None:
            return {**out, "count": 0, "items": []}
        # The same query the UI uses, so the agent and the table view list the same objects.
        listed = app._linked(self.read, target, column, value, LINK_LIST_LIMIT)
        out.update(listed)
        if listed["count"] > len(listed["items"]):
            out["note"] = f"Showing the first {len(listed['items'])} of {listed['count']}"
        return out

    def act(self, name, args):
        """Run an action through actions.py and nothing else, so its rule and its
        entry in action_log apply exactly as they do for a click in the UI."""
        pk = ontology.OBJECT_TYPES[ontology.ACTION_TYPES[name]["on"]]["pk"]
        object_id = args.pop(pk, None)
        if object_id is None:
            return {"error": f"Missing argument {pk!r} for {name}"}
        try:
            after = actions.RUN[name](self.db, object_id, self.actor, **args)
        except actions.Rejected as e:
            return {"ok": False, "rejected": str(e)}
        except TypeError:
            return {"error": f"Wrong parameters for {name}; expected {pk} and "
                             + ", ".join(ontology.ACTION_TYPES[name]["params"])}
        return {"ok": True, pk: object_id, "after": after}
