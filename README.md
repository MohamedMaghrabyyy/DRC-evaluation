# DRC-evaluation

An evaluation framework that checks LLM explanations and pass/fail predictions against KLayout's DRC engine.

**`rules.drc` is the source of truth.** KLayout runs this file to get the correct answer for every layout, and the LLM is tested on the same rules. No rule or limit is rewritten in Python, and no LLM scores anything.

## Setup

1. Install the [KLayout desktop app](https://www.klayout.de). The Python package alone can't run `.drc` files.
2. Install the Python packages: `python -m pip install -r requirements.txt`
3. Create a `.env` file with the app's location: `KLAYOUT_APP=<path to klayout_app.exe>`
4. Run the tests: `python -m pytest`
