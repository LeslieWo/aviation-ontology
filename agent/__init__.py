"""An LLM agent that explains flight-delay alerts by calling the ontology as tools.

    tools.py   the tools, generated from ontology.py; actions go through actions.py
    prompt.py  the system prompt, generated from ontology.py
    llm.py     the one place that talks to a model (Claude, or a scripted fake for tests)
    run.py     the tool-calling loop
    eval.py    the evaluation on January 2015 data
"""
