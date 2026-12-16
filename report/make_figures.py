"""Figures for the CS 5100 project report. Reads aviation.db (read-only) and writes PNGs."""
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Patch
from matplotlib.lines import Line2D

ROOT = Path(__file__).resolve().parent.parent
import sys
DB = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "aviation.db"
OUT = Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "report" / "figures"
OUT.mkdir(parents=True, exist_ok=True)
db = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)

plt.rcParams.update({"font.size": 11, "axes.spines.top": False, "axes.spines.right": False,
                     "figure.dpi": 150, "savefig.bbox": "tight"})
C = "#3a6ea5"
C2 = "#d98c2b"


def q(sql):
    return db.execute(sql).fetchall()


# Figure 1: alerts by main cause
rows = q("select f.main_cause, count(*) from flight_alert a join flight f on f.flight_id=a.flight_id "
         "group by f.main_cause order by 2 desc")
fig, ax = plt.subplots(figsize=(7, 3.6))
labels = [r[0] for r in rows]
vals = [r[1] for r in rows]
bars = ax.barh(labels[::-1], vals[::-1], color=[C2 if l == "Late aircraft" else C for l in labels[::-1]])
for b, v in zip(bars, vals[::-1]):
    ax.text(b.get_width() + 60, b.get_y() + b.get_height() / 2, f"{v:,} ({v / sum(vals):.0%})", va="center")
ax.set_xlabel("Number of alerts ")
ax.set_xlim(0, max(vals) * 1.25)
ax.legend(handles=[Patch(color=C2, label="Late aircraft (delay carried from the previous flight)"),
                   Patch(color=C, label="Other causes")], loc="lower right", frameon=False, fontsize=9)
ax.set_title("Alerts by main delay cause")
fig.savefig(OUT / "fig1_alert_causes.png")

# Figure 2: distribution of alert delays
delays = [r[0] for r in q("select delay_minutes from flight_alert")]
fig, ax = plt.subplots(figsize=(7, 3.6))
ax.hist(delays, bins=[60, 90, 120, 180, 240, 360, 480, 720, 1440], color=C, edgecolor="white", label="Alerts")
ax.axvline(60, color="grey", ls="--", lw=1, label="Alert threshold (60 min)")
ax.legend(frameon=False)
ax.set_xlabel("Arrival delay of the alerted flight (minutes)")
ax.set_ylabel("Number of alerts")
ax.set_title("Alert delays: most alerts are 1 to 2 hours late")
fig.savefig(OUT / "fig2_delay_hist.png")

# Figure 3: where alerts start (top origin airports)
rows = q("select f.origin, count(*) from flight_alert a join flight f on f.flight_id=a.flight_id "
         "group by f.origin order by 2 desc limit 8")
fig, ax = plt.subplots(figsize=(7, 3.6))
ax.bar([r[0] for r in rows], [r[1] for r in rows], color=C, label="Alerts on flights departing this airport")
ax.legend(frameon=False)
for i, r in enumerate(rows):
    ax.text(i, r[1] + 15, f"{r[1]:,}", ha="center")
ax.set_ylabel("Alerts whose flight departs here")
ax.set_title("Alerts by origin airport (top 8)")
fig.savefig(OUT / "fig3_alerts_by_airport.png")

# Figure 4: previous-leg check for Late aircraft alerts
total, late15, under15 = q("select count(*), sum(case when p.arr_delay>=15 then 1 else 0 end), "
                           "sum(case when p.arr_delay<15 then 1 else 0 end) "
                           "from flight f join flight_alert a on a.flight_id=f.flight_id "
                           "join flight p on p.flight_id=f.prev_flight_id where f.main_cause='Late aircraft'")[0]
unknown = total - late15 - under15          # previous leg has no arrival delay recorded
no_prev = q("select count(*) from flight f join flight_alert a on a.flight_id=f.flight_id "
            "where f.main_cause='Late aircraft' and f.prev_flight_id is null")[0][0]
fig, ax = plt.subplots(figsize=(7, 3.4))
parts = [("Previous leg late (>= 15 min)", late15, C2),
         ("Previous leg < 15 min late", under15, C),
         ("Previous leg has no arrival delay recorded", unknown, "#8fb1d6"),
         ("No previous leg linked", no_prev, "#bbbbbb")]
left = 0
for name, v, col in parts:
    ax.barh([0], [v], left=left, color=col, label=f"{name}: {v:,}")
    left += v
ax.set_yticks([])
ax.set_xlabel("'Late aircraft' alerts")
ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.35), ncol=1, frameon=False)
ax.set_title(f"Late-aircraft alerts: {late15 / total:.0%} follow a late previous leg")
fig.savefig(OUT / "fig4_previous_leg.png")

# Figure 5: airline comparison (alert count and mean delay)
rows = q("select f.airline, count(*), avg(a.delay_minutes) from flight_alert a join flight f "
         "on f.flight_id=a.flight_id group by f.airline order by 2 desc")
fig, ax1 = plt.subplots(figsize=(7.5, 3.8))
names = [r[0] for r in rows]
ax1.bar(names, [r[1] for r in rows], color=C)
ax1.set_ylabel("Number of alerts")
ax2 = ax1.twinx()
ax2.plot(names, [r[2] for r in rows], "o-", color=C2)
ax2.set_ylabel("Mean alert delay (min)", color=C2)
ax2.spines["right"].set_visible(True)
ax1.set_title("Alerts and mean delay by airline")
fig.savefig(OUT / "fig5_airlines.png")

# Figure 6: the ontology (5 object types, 6 links) as a diagram
fig, ax = plt.subplots(figsize=(8.5, 5.2))
ax.set_xlim(0, 10)
ax.set_ylim(0, 6.2)
ax.axis("off")
W, H = 2.3, 0.8
nodes = {
    "Airline": (1.6, 2.9, C), "Flight": (5.0, 2.9, C), "Airport": (8.6, 2.9, C),
    "Aircraft": (5.0, 0.8, C), "Flight alert": (5.0, 5.0, C2),
}
labels = {"Airport": "Airport\n(origin / dest.)"}
for name, (x, y, col) in nodes.items():
    ax.add_patch(FancyBboxPatch((x - W / 2, y - H / 2), W, H, boxstyle="round,pad=0.04", fc=col, ec="none"))
    ax.text(x, y, labels.get(name, name), ha="center", va="center", color="white", fontweight="bold", fontsize=10)

def link(a, b, text, dx=0.0, dy=0.0):
    (ax_, ay), (bx, by) = nodes[a][:2], nodes[b][:2]
    ax.annotate("", xy=(bx, by), xytext=(ax_, ay),
                arrowprops=dict(arrowstyle="->", color="#555", shrinkA=28, shrinkB=28))
    ax.text((ax_ + bx) / 2 + dx, (ay + by) / 2 + dy, text, ha="center", va="center", fontsize=9, color="#222",
            bbox=dict(fc="white", ec="none", pad=1.5))

link("Flight", "Airline", "operated by", dy=0.28)
link("Flight", "Airport", "origin / dest.", dy=0.28)
link("Flight", "Aircraft", "flown by", dx=0.9)
link("Flight alert", "Flight", "about", dx=-0.9)
ax.annotate("", xy=(5.55, 3.4), xytext=(4.45, 3.4),
            arrowprops=dict(arrowstyle="->", color="#555", connectionstyle="arc3,rad=-0.9", shrinkA=0, shrinkB=0))
ax.text(6.35, 4.0, "previous leg\nof same aircraft", ha="center", va="center", fontsize=8, color="#222")
ax.legend(handles=[Patch(color=C, label="Object type"),
                   Patch(color=C2, label="Object type with actions\n(Set priority, Assign, Resolve)"),
                   Line2D([0], [0], color="#555", label="Link type (arrow: from -> to)")],
          loc="upper left", bbox_to_anchor=(0.0, 1.0), frameon=False, fontsize=8.5)
ax.set_title("The aviation ontology: 5 object types, 6 link types")
fig.savefig(OUT / "fig6_ontology.png")

print("figures written to", OUT)
for p in sorted(OUT.glob("*.png")):
    print(" ", p.name)
