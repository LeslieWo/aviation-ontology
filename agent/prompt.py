"""The system prompt, built from ontology.py.

Order follows the advice in Palantir's AIP Chatbot Studio (report/team_plan.md):
the task first, then the tools, then the reference material the tools return,
and last the application state (the alert the user has open). Everything about
the data is generated, so the prompt cannot describe a property or rule that
ontology.py no longer has.
"""
import load
import ontology

TASK = """\
# Task

You help an operations team understand and handle flight-delay alerts.

- Answer only from facts you read with the tools. Never guess an ID, a time or a number you did not read.
- When the question asks you to change an alert, use the action tools. They check the business rules.
  If an action is rejected, tell the user the reason it gave and do not try to get around it.
- Mention the ID of every object your answer relies on, written exactly as the tools return it,
  so the answer can be checked.
- Keep the answer short: a few sentences.

A flight gets an alert when it arrives {threshold} or more minutes late. A flight's main delay cause is one
of: {causes}. "{late_aircraft}" means the plane arrived late from its previous flight; follow the link
"{prev_leg}" from the flight to see that flight.
"""


def _tools_section(tool_specs):
    lines = ["# Tools", ""]
    lines += [f"- {t['name']}: {t['description']}" for t in tool_specs]
    return "\n".join(lines)


def _ontology_section():
    lines = ["# The ontology (what the tools read and change)", "", "## Object types", ""]
    for name, t in ontology.OBJECT_TYPES.items():
        lines.append(f"{t['label']} (object_type `{name}`, primary key `{t['pk']}`):")
        lines += [f"  - {prop}: {desc}" for prop, (_typ, desc) in t["properties"].items()]
    lines += ["", "## Links (as named from each end)", ""]
    for link in ontology.LINK_TYPES:
        frm, to = ontology.OBJECT_TYPES[link["from"]]["label"], ontology.OBJECT_TYPES[link["to"]]["label"]
        lines.append(f"- {frm} -> {to}: \"{link['label']}\"; from the {to} back: \"{link['reverse_label']}\"")
    lines += ["", "## Actions", ""]
    for name, a in ontology.ACTION_TYPES.items():
        params = ", ".join(f"{p} ({hint})" for p, hint in a["params"].items())
        lines.append(f"- {a['label']} (`{name}`) on a {ontology.OBJECT_TYPES[a['on']]['label']}, "
                     f"with {params}. Rule: {a['rule']}.")
    lines.append(f"\nAn alert's status moves {' -> '.join(ontology.STATUSES)}.")
    return "\n".join(lines)


def build(tool_specs, open_alert=None):
    prev_leg = next(lk["label"] for lk in ontology.LINK_TYPES if lk["from"] == lk["to"] == "flight")
    task = TASK.format(threshold=ontology.ALERT_DELAY_MINUTES, causes=", ".join(load.CAUSES.values()),
                       late_aircraft=load.CAUSES["LATE_AIRCRAFT_DELAY"], prev_leg=prev_leg)
    parts = [task, _tools_section(tool_specs), _ontology_section()]
    if open_alert:
        parts.append(f"# Application state\n\nThe user has this {ontology.OBJECT_TYPES['flight_alert']['label']} "
                     f"open: {open_alert}. \"This alert\" means this one.")
    return "\n\n".join(parts) + "\n"
