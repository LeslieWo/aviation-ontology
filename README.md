# Aviation Ontology

A small project for learning Palantir Foundry style ontologies. The domain is flight delays, the same
example Foundry's official documentation and tutorials use, so every concept here has a counterpart
in the official material.

The Python part is about 700 lines, plus three web pages (a table view, a toy sandbox and a design game).
It uses only the Python standard library. There is nothing to install, except the Anthropic SDK if
you want the LLM agent (`agent/`) to call a real model.

## What problem it solves

When a flight arrives more than an hour late, an **alert** is raised. Someone has to look at the alert,
judge how urgent it is, hand it to somebody, and finally write down how it was handled.
That is the whole business.

## What is in the ontology

| Concept | What it is in this project |
|---|---|
| Object types (5) | Flight, Airline, Airport, Aircraft, Flight alert |
| Link types (6) | Flight -> origin airport, Flight -> destination airport, Flight -> airline, Flight -> aircraft, Alert -> flight, Flight -> previous leg of the same aircraft |
| Action types (3) | Set priority, Assign, Resolve |

Airlines, airports and flights come from real Kaggle data. Aircraft and alerts have no ready-made table
in the raw data. They are derived from flights: an aircraft is every tail number that appears on a flight,
and an alert is every flight whose arrival delay is 60 minutes or more.

## How to run it

```sh
make demo     # get it running first with the 10 bundled fake flights
make test     # run the tests
make serve    # open http://127.0.0.1:8920 (table view), http://127.0.0.1:8920/map (toy sandbox)
```

To switch to real data, put the three Kaggle CSVs into `data/raw/` as described in `data/raw/README.md`, then

```sh
make load                                   # first week of January 2015 by default
make load START=2015-03-01 END=2015-03-31   # other dates
```

## Read the code in this order

1. `ontology.py`  The ontology itself. The 5 objects, 6 links and 3 actions are all defined in this one file.
2. `load.py`      How the raw CSVs become objects. The table layout is generated from `ontology.py`; it is not written down a second time.
3. `actions.py`   How an action differs from editing the database directly: rules first, then a trail.
4. `app.py`       The UI backend. It does not know that "a flight connects to an airport"; it only walks the links in `ontology.py`.
5. `web/index.html` The UI (table view). `web/map.html` is the toy sandbox, another way of looking at the same data.

## An exercise worth doing by hand

With the `make demo` data, open the alert "Delayed 120 min" in the UI. Its main cause reads "Late aircraft",
which means the plane arrived late from its previous flight.
Then walk the links: alert -> Flight -> Operating aircraft -> Flights flown by this aircraft.
You will see that the same aircraft's first leg that morning was already 95 minutes late because of weather,
and the two legs after it were dragged late by it.

In ordinary tables that chain of clicks takes three join queries. In an ontology it is just three steps
along the links, and nothing in the UI code was written for this particular path.

### Walk it again with real data

After `make load` (first week of January 2015: about 110,000 flights, 4203 aircraft, 12615 alerts),
find "Delayed 477 min, F91277 PHL→MCO 2015-01-07" in the inbox and take the same three steps.
You will see that the aircraft with tail number N928FR flew five legs on January 7, every one of them
more than 5 hours late from the first leg of the morning, dragging all the way to this evening flight.

There is also a shorter route: a flight carries its own link, "Previous leg of the same aircraft".
Click it on F91277 and one step takes you to the flight that held it up; click it four times and you
rewind all the way to the first leg of the morning.
This link was added later. Only `ontology.py` gained a property and a link, and `load.py` works out
the value. Not one line of `app.py` or the UI changed, and it simply appeared.

How "previous leg" is worked out: same aircraft, the flight right before this one by scheduled departure.
Cancelled flights do not count, and if the previous flight landed somewhere other than where this one
departs, the two are not linked (data is missing in between, and forcing a link would be wrong).
Of the 109911 flights this week, 101342 link to a previous leg.

Real data is not as tidy as the fake data. A few things to know:

- This week 6617 alerts have "Late aircraft" as the main cause, more than half of all alerts. For roughly
  nine in ten of them, the same aircraft's previous leg that day really was 15 minutes late or more. For the
  remaining one in ten you cannot see it; a common reason is that the airline swapped aircraft at the last
  minute: the tail number in the data is the plane that actually flew, and the one being waited for may
  have been a different plane.
- An aircraft's flights are sorted by **scheduled** departure. For a flight that ran more than ten hours
  late, the real departure order differs from the order in the list.
- The main delay cause exists only for flights that arrived 15 minutes late or more. For all other
  flights the property is empty (that is how the raw data is).
- The inbox lists only the 200 alerts with the longest delays, and one link lists at most 200 objects
  (a big airport has several thousand flights in a week; only the first 200 are shown and the heading
  gives the total).

One more thing to try: without assigning anyone, click "Resolve" straight away. The rule rejects the
action, the data does not change, and nothing is added to the log.

## Toy sandbox

After `make serve`, open http://127.0.0.1:8920/map . A map of the United States is the table top, and a
day of flights flies across it at their actual times.

| What is on the table | What the ontology calls it |
|---|---|
| Terminals, little planes, routes, liveries, lamps on top | Objects (airport, aircraft, flight, airline, alert) |
| The "labels underneath" on the card when you open a toy | Properties |
| The "skills" on the card; using one pulls a string to another toy | Links |
| The "toolbox" on an alert's card | Actions |
| The "lock" on a tool, which bounces the tool back when the rule is not met | Action rules |

The lamp colour follows the alert status: red is Open, orange is In progress, green is Resolved.
The red ring and number next to an airport show how many planes with an alert have reached their
scheduled departure time and still have not left.

The sandbox reads the same API as the table view. It also learns "what connects to what" only from the
link list in `ontology.py`; the only things hard-coded in the page are drawing matters (which property is
the latitude and longitude, which is the departure time).

To draw this map the ontology gained a few properties. No object, link or action was added:

- Airports gained latitude and longitude, taken straight from `airports.csv`. Three airports (ECP, PBG, UST)
  have no coordinates in the raw data and are not drawn in the sandbox. Guam and American Samoa have the
  wrong sign on their coordinates in the raw data, so the sandbox puts them directly into the "Pacific" inset.
- Airports gained a time difference. Every time in the raw data is local time and there is no time zone
  column, so `load.py` works the difference out from each flight's scheduled departure, scheduled arrival
  and scheduled flying time.
- Flights gained a scheduled arrival time.

If port 8920 is taken, pick another one: `PORT=8921 python3 app.py`.

## Design game

Open http://127.0.0.1:8920/design . The sandbox shows a finished ontology running; this game goes the
other way: starting from a one-sentence business description, you design the ontology yourself. There are
five levels, and every step you get right adds a piece to the blueprint on the right.

1. Find the objects: sort the things in the business into objects, properties and not yet.
2. Pick the keys: whichever property you pick, the real data is checked on the spot for repeats.
3. Pull the links: which end holds the string, and which property it hangs on.
4. Add the locks: decide whether each operation should be allowed or blocked. A few questions can be
   tried on the real data (a blocked operation changes no data).
5. Your call: three trade-offs with no single right answer, all of them decisions actually made in this project.

The correct answers for the first four levels are not written in the game page; they are read from
`ontology.py`. Only the question wording, the wrong options and the explanations are written by hand.

## Agent

`agent/` is an LLM agent that explains delay alerts by calling the ontology as tools, the way
Palantir's AIP chatbots do (see `report/team_plan.md`).

- `agent/tools.py` generates the tools from `ontology.py`: `get_object`, `follow_link`, `list_links`,
  and one tool per action. The action tools call `actions.py` and nothing else, so the rules and the
  action log apply to the agent exactly as to a click in the UI; the log records the actor as `agent`.
  A `search_wiki` tool appears only when the `wiki/` package exists.
- `agent/prompt.py` generates the system prompt: the task, then the tools, then the ontology, then
  the alert the user has open.
- `agent/run.py` is the loop. It stops after 10 tool calls, and it counts an ID as a citation only
  if a tool returned it and the answer mentions it.
- `agent/llm.py` is the only file that talks to a model. Tests use its scripted fake, so `make test`
  needs no network and no key.

To ask the real model (Claude, through Anthropic's SDK; this is the one part of the project that
needs an install):

```sh
pip install anthropic
export ANTHROPIC_API_KEY=...        # never write the key into a file in this repository
python3 -m agent.run "What caused this alert?" --alert A-2015-01-01_AA210_ORD_1000
```

The evaluation uses all of January 2015 (`make month` builds `data/month/aviation_2015-01.db` from
`data/raw/`). `python3 -m agent.eval build` picks the questions with SQL and writes
`agent/eval_questions.json`; `make eval` asks the agent every question on a copy of that database and
writes `report/results/agent_eval.json` and `agent_eval.md`.

## How it differs from Foundry

This is a scaled-down teaching version. A few things are left out on purpose:

- No permissions. In Foundry, who can see which object and who can run which action all have to be configured.
- No data pipeline. Here one script reads the CSVs and is done; in Foundry the pipeline is layered,
  scheduled and traceable.
- The data is historical, from 2015. Alerts are derived afterwards by a rule, not raised in real time.
- For the whole of October 2015 (about 486,000 flights) the raw data writes airports as numeric IDs
  instead of three-letter codes. Those flights are skipped and counted, so
  `make load START=2015-10-01 END=2015-10-31` loads 0 flights. In the other 11 months no flight is
  skipped for this reason.

`data/fixture/` holds hand-written fake data, only for getting things running and for testing.

## Ask AI on the alert page

Each alert page has an "Ask AI" box. It sends the question and the open alert to the agent in `agent/`, which
looks things up by calling the ontology as tools and searching the wiki in `wiki/`, then shows the answer, the
objects it checked (click to open them) and every step it took. Actions the agent runs go through the same rules
and audit log as the buttons.

The box uses `AGENT_PROVIDER` if it is set (see `agent/llm.py`). Otherwise it uses the logged-in Claude Code CLI
(`claude`), which needs no API key; each question costs a few cents of that account's usage.

```sh
make month                                              # January 2015, needs the Kaggle CSVs
AVIATION_DB=data/month/aviation_2015-01.db make serve   # then open an alert and ask
```
