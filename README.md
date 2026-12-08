# PreWorks

**See how a neighbourhood will react to roadworks before they start.**

PreWorks is a town simulation. Place a disruption on the map (a roadblock, a construction site, a road closure) and watch how its residents react, day by day. Each resident is built from a real survey answer and remembers what happened to them. An AI model decides what each resident does and says, and the town itself runs on ordinary, repeatable code.

Final Year Project, Asia Pacific University: *Development of a Large Language Model (LLM) Driven Agent Sandbox for Assessing Urban Disruption Sentiment*.

## Contents

1. [What you can do with it](#what-you-can-do-with-it)
2. [Set it up (first time)](#set-it-up-first-time)
3. [Run it](#run-it)
4. [Update after a `git pull`](#update-after-a-git-pull)
5. [Settings](#settings)
6. [Troubleshooting](#troubleshooting)
7. [Running from the command line](#running-from-the-command-line)
8. [How it works](#how-it-works)
9. [For developers](#for-developers)

## What you can do with it

| Screen | What it does |
|---|---|
| **Runs** | Lists every simulation you have run, with a preview of the town at its worst moment |
| **New Run** | Pick a street plan, place disruptions, choose who decides (the free distance rule or an AI model) and start |
| **Viewer** | Play a run back on a 3D map. Homes turn orange to red as residents get more upset. Click a home to read what that resident said |
| **Run report** | The headline numbers, the streets hit hardest and, optionally, an AI-written summary. Prints or saves as PDF |
| **Compare** | Put two runs side by side and see which plan upset the town less |

## Set it up (first time)

### 1. Install the tools

| Tool | Version | Get it |
|---|---|---|
| Git | any | <https://git-scm.com/downloads> |
| Python | **3.11 or newer** | <https://www.python.org/downloads/> (tick "Add python.exe to PATH") |
| Node.js | **22 or newer** | <https://nodejs.org/> |

Check them in a new PowerShell window:

```powershell
python --version
node --version
```

### 2. Get the code

```powershell
git clone https://github.com/Josh5620/PreWorks.git
cd PreWorks
```

### 3. Run the setup script

```powershell
.\scripts\setup.ps1
```

This does everything in one go:

- creates a Python environment in `.venv` and installs the backend into it
- installs the frontend packages
- creates your `.env` settings file from `.env.example`

It takes a few minutes the first time. You should see `Setup complete.` at the end.

> If Windows says running scripts is disabled, run this once and try again:
>
> ```powershell
> Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
> ```

### 4. Add your AI key (optional)

You can skip this. Runs with the **Distance rule (no AI)** are free and need no key.

For AI runs, open `.env` in any text editor and fill in your [OpenRouter](https://openrouter.ai/keys) key:

```ini
OPENROUTER_API_KEY=sk-or-...
```

`.env` is never committed, so your key stays on your machine.

## Run it

PreWorks has two parts that run side by side: the **backend** (the simulation) and the **frontend** (the screens). Open two PowerShell windows in the `PreWorks` folder.

**Window 1: backend**

```powershell
.\.venv\Scripts\python.exe -m uvicorn sandbox.api.app:app --port 8000
```

Wait for `Application startup complete.`

**Window 2: frontend**

```powershell
cd frontend
npm run dev
```

Then open **<http://localhost:5173>** in your browser.

To stop, press `Ctrl+C` in each window.

### Your first run

1. Go to **New Run**.
2. Place a roadblock on a road.
3. Choose **Distance rule (no AI)**. It is free and finishes in seconds.
4. Start the run, then open it in the **Viewer** and press play.

An **AI model** run costs about 10-20 US cents and takes 5-8 minutes. Each run stops itself if it reaches the spend cap in `.env` (2 US dollars by default).

## Update after a `git pull`

```powershell
git pull
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev]"
cd frontend
npm ci
```

Then start it again as in [Run it](#run-it). Your `.env` and your past runs in `data/` are kept.

## Settings

Settings live in `.env`. A system environment variable with the same name overrides it, and an empty value counts as not set.

| Setting | What it does | Default |
|---|---|---|
| `OPENROUTER_API_KEY` | Your OpenRouter key, needed for AI runs | empty |
| `SIM_MODEL` | Which AI model runs the residents (any OpenRouter model id) | `deepseek/deepseek-v4.1-flash` |
| `RESPONDENTS` | `synthetic` uses the made-up residents that ship with the code; `real` uses `survey/respondents.csv` if you have it | `synthetic` |
| `SPEND_CAP_USD` | A run stops itself once it has spent this much | `2.0` |
| `TICK_PAUSE_S` | Pause between steps of a no-AI run, so you can watch it. `0` runs at full speed | `0.15` |
| `DATABASE_PATH` | Where all runs are saved | `data/sandbox.db` |
| `OPENROUTER_CONCURRENCY` | AI calls sent at once | `8` |
| `CONNECT_TIMEOUT_S` / `READ_TIMEOUT_S` | Time limits for each AI call, in seconds | `10` / `30` |
| `CALL_LOG_DIR` | Where each AI call is logged | `data/calls` |

### About the residents

The repository ships with `survey/respondents.synthetic.csv`: 45 made-up residents shaped like the real survey. They say nothing about real people. The real survey table (`survey/respondents.csv`) stays local and is never committed. To build it from the raw survey export:

```powershell
.\.venv\Scripts\python.exe scripts\build_respondents.py "<path to the survey .csv or .csv.zip>"
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `python` is not recognised, or is older than 3.11 | Install Python 3.11+ and tick "Add to PATH". If you have several versions, make the environment yourself first with `py -3.11 -m venv .venv`, then run `.\scripts\setup.ps1` |
| The page loads but shows no runs or an error | The backend is not running. Start it in Window 1 and check it says `Application startup complete.` |
| `address already in use` on port 8000 or 5173 | PreWorks is already running in another window. Close it, or stop the other program using that port |
| An AI run fails straight away | Check `OPENROUTER_API_KEY` in `.env`, and that your OpenRouter account has credit. Restart the backend after editing `.env` |
| `npm ci` fails | Delete `frontend/node_modules` and run `npm ci` again |

## Running from the command line

You can also run simulations without the screens:

```powershell
# Free: the distance rule, no AI
.\.venv\Scripts\python.exe -m sandbox.runner run --scenario stage3 --decider rule

# Paid: an AI model decides (needs OPENROUTER_API_KEY), capped at 1 US dollar
.\.venv\Scripts\python.exe -m sandbox.runner run --scenario stage3-dev --seed 101 --decider live --spend-cap 1

# Replay a past run from its log, with no AI calls
.\.venv\Scripts\python.exe -m sandbox.runner replay RUN_ID
```

The pinned scenarios are described in `docs/research/stage3-scenario.md`. A run exits with code 2, and is flagged invalid, when more than 2% of its decisions were lost.

## How it works

```
        ┌──────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐
        │  domain  │ ◄── │   core   │ ◄── │  runner  │ ◄── │   api    │ ◄── frontend
        └──────────┘     └──────────┘     └──────────┘     └──────────┘
         map,             world state,     the tick loop,   FastAPI         React
         residents,       one step of      SQLite,
         disruptions,     the town         checkpoint,
         actions          (repeatable)     resume
                                               ▲
                                          ┌──────────┐
                                          │providers │  scripted · rule-based · AI model · replay
                                          └──────────┘
```

Four rules hold everywhere:

1. **Layers point one way.** Each layer only uses the layers to its left.
2. **The town is repeatable.** The core never touches the network, the database or the clock, and one seed drives every random choice, so the same seed gives the same town.
3. **The AI model is swappable.** Decisions come through one interface: a script, a rule set, any OpenRouter model, or a replay of a past run.
4. **Failures are loud.** A bad key or a dead provider ends the run with a clear status, never a silent "did nothing".

### Project layout

```
src/sandbox/
  domain/       map, residents, disruptions, actions, memory records
  core/         world state, one step of the town, prompts, residents' minds
  providers/    who decides: rule-based, scripted, OpenRouter, replay
  runner/       the tick loop, saving, checkpoint and resume, scenarios
  api/          FastAPI backend
  settings.py   reads .env
frontend/       React + Vite + TypeScript screens
survey/         the made-up resident table (the real one stays local)
scripts/        setup and the resident-table builders
tests/          backend tests
docs/           research write-ups and screenshots
```

## For developers

| Task | Command |
|---|---|
| Run the tests | `.\.venv\Scripts\python.exe -m pytest` |
| Lint | `.\.venv\Scripts\python.exe -m ruff check .` |
| Format | `.\.venv\Scripts\python.exe -m ruff format .` |
| Type-check and build the frontend | `npm run build` (in `frontend/`) |
| Browser walkthrough | `npm run e2e` (in `frontend/`): walks every screen in Edge with free scripted residents and a throwaway database, and saves screenshots to `docs/screens/` |

`requirements.lock` pins the exact backend versions that were last tested. Continuous integration runs lint, tests and the frontend build on every push to `main` and every pull request.

## Author

Joshua Ong, Asia Pacific University of Technology & Innovation.
