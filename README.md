# Feasibility Desk

An AI-enabled techno-economic feasibility tool for industrial projects in Oman (CHPE5412 Plant and Process
Design, Sultan Qaboos University). Pick a product and a site, set the plant size and margin, and read the
levelised cost, break-even price, NPV, IRR and a competitive / not competitive verdict. Tabs 01 to 05 give the
cost breakdown, profit and tax, sensitivity and scenarios, and a downloadable PDF report.

No account, no password and no internet key are needed. The tool runs on your own computer.

## Run it (3 steps)

You need Python 3.9 or newer ([python.org](https://www.python.org/downloads/), tick "Add Python to PATH" on Windows).

1. Download this repository (green **Code** button, then **Download ZIP**) and unzip it. Or: `git clone https://github.com/mohammedalsaidi141-hub/feasibility-desk-oman.git`.
2. Start it:
   - **Windows:** double-click `run.bat`
   - **Mac:** double-click `run.command` (first time: right-click, Open)
   - **Any system, in a terminal opened in this folder:**
     ```
     python -m venv .venv
     .venv/bin/pip install -r app/requirements.txt        (Windows: .venv\Scripts\pip install -r app\requirements.txt)
     .venv/bin/python app/server.py                       (Windows: .venv\Scripts\python app\server.py)
     ```
3. Open **http://127.0.0.1:8000** in a browser.

The first calculation for a new product or site can take up to about 30 seconds (hourly solar and wind model);
repeat calculations are instant. Close the terminal window to stop the tool.

## How to use it

1. Tab 01 *Your plant*: choose the product (green ammonia, green hydrogen, methanol, urea, or Custom for any chemical) and a site on the map or in the list.
2. Set the plant size and the profit margin. Every number updates.
3. Read the answer panel: levelised cost, break-even price (MSP), selling price and the verdict against the market price.
4. Open tabs 02 Cost, 03 Profit, 04 What if and 05 Report for the detail, and click Download for the PDF report.

## The AI assistant

The **Ask AI** button works out of the box with built-in rule-based answers. To use a language model instead, set an
OpenAI key before starting: `ANSUH_LLM=on` and `OPENAI_API_KEY=<your key>` (environment variables). The model only
explains results and never calculates; every number it writes is checked against the engine output.

## Tests

`pip install pytest httpx` then `python -m pytest -q` (no network needed).

## Layout

`engine.py`, `factored.py`, `finance.py`, `economics.py`, `feasibility.py`: calculation engines. `app/`: web server and
interface. `assumptions.json`, `locations.json`, `products.json`, `sites.json`: the data, each value with its source,
check date and status. `data/`: NASA POWER and Global Wind Atlas data. `ENGINE-README-history.md`, `ENGINE.md`,
`CHANGES-v09.md`: development notes.

Results are preliminary screening estimates (Class 5, typically 30 to 50 % accuracy), not an investment decision.

Licence: MIT.
