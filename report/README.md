# Report materials

- `final_report/final_report.pdf`: the final report (5 pages including references).
- `final_report/final_report.html`: source of the PDF.
- `figures_2015-01/`: figures for January 2015, used in the report.
- `figures/`: the same figures for the first week of January 2015.
- `make_figures.py`: draws the figures from a database.
- `proposal.md`, `progress_report.md`, `reading_notes.md`: planning documents and paper notes.

## Reproduce the results

The ontology code uses only the Python standard library. The figures need matplotlib.

```sh
# 1. Put the Kaggle 2015 CSVs in data/raw/ (see data/raw/README.md)
python3 load.py --start 2015-01-01 --end 2015-01-31 --db data/month/aviation_2015-01.db

# 2. Draw the figures
pip install matplotlib
python3 report/make_figures.py data/month/aviation_2015-01.db report/figures_2015-01

# 3. Tests (bundled fixture data, no download needed)
make test
```

The numbers in the report's results table come from SQL queries on `data/month/aviation_2015-01.db`.
