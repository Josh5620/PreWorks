# LLM-Driven Agent Sandbox

**A simulation for assessing how a neighbourhood reacts to urban disruption.**

Simulated residents, each with a survey-grounded profile and a three-layer memory, live on a grid map. Place a disruption (a roadblock, a construction site, a road closure) and watch how sentiment moves across the map, zone by zone, tick by tick. A large language model makes each resident's decisions; the world itself is plain deterministic code.

Final Year Project, Asia Pacific University. Full title: *Development of a Large Language Model (LLM) Driven Agent Sandbox for Assessing Urban Disruption Sentiment*.

> **Status: Stage 1 (foundation) built.** Personas, the survey-grounded population, the map with its three zones, the disruption catalogue, the actions and the memory record types exist and are tested. Nothing runs a simulation yet; see [Roadmap](#roadmap).

## Contents

- [How it works](#how-it-works)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [Project layout](#project-layout)
- [The survey data](#the-survey-data)
- [Development](#development)
- [Roadmap](#roadmap)

## How it works

```
        ┌──────────┐     ┌──────────┐     ┌──────────┐     ┌──────────┐
        │  domain  │ ◄── │   core   │ ◄── │  runner  │ ◄── │   api    │ ◄── frontend
        └──────────┘     └──────────┘     └──────────┘     └──────────┘
         map, zones,      world state,     the one tick     FastAPI        React
         personas,        step function    loop, SQLite,
         disruptions,     (pure,           checkpoint,
         actions          deterministic)   resume
                                               ▲
                                          ┌──────────┐
                                          │providers │  scripted · rule-based · live model · replay
                                          └──────────┘
```

Four design rules hold everywhere:

1. **Layers point one way.** Each layer imports only from the layers to its left.
2. **The core is pure.** No network, database, clock or environment reads; one root seed drives every random draw.
3. **The model is swappable.** Decisions come through one interface, so a run can use a script, a rule set, any OpenRouter model, or a replay of a past run.
4. **Failures are loud.** A bad key or a dead provider ends the run with a typed status, never a silent "did nothing".

## Quick start

Requires **Python 3.11+** and **Node.js 22+**.

```powershell
git clone https://github.com/Josh5620/FYPFinalSubmission.git
cd FYPFinalSubmission
.\scripts\setup.ps1
```

The script creates `.venv`, installs the backend and frontend, and creates `.env` from `.env.example`. Add your API keys to `.env`.

Run the backend and the frontend in two terminals:

```powershell
.\.venv\Scripts\python.exe -m uvicorn sandbox.api.app:app --reload --port 8000
```

```powershell
cd frontend
npm run dev
```

Open <http://localhost:5173>. The page shows the backend's status and whether each key is set.

## Configuration

Settings come from `.env` (git-ignored); a process environment variable of the same name overrides it. An empty value counts as not set. The simulation core never reads the environment.

| Variable | Purpose | Default |
|---|---|---|
| `OPENROUTER_API_KEY` | Key for every non-Google model | none |
| `GEMINI_API_KEY` | Key for the judge model, on Google's own API | none |
| `SIM_MODEL` | Simulation model: any OpenRouter model id | none |
| `JUDGE_MODEL` | Judge model | `google/gemini-3.1-flash-lite` |
| `DATABASE_PATH` | The one SQLite database for all runs | `data/sandbox.db` |

## Project layout

```
src/sandbox/
  domain/       map, zones, personas, disruptions, actions, memory records
  core/         world state and the step function
  providers/    decision providers behind one interface
  runner/       tick loop, persistence, checkpoint and resume
  api/          FastAPI app
  settings.py   the one settings object
tests/          backend tests; each run logs every case to reports/test-cases.json
survey/         respondents.synthetic.csv: made-up respondents used until the real table is cleared
frontend/       React + Vite + TypeScript
scripts/        setup; build_respondents.py and build_synthetic_respondents.py rebuild the tables
```

## The survey data

Populations are copies of survey respondents. Two tables can exist in `survey/`:

- `respondents.synthetic.csv` (committed): 45 made-up respondents with the real table's shape (11 / 13 / 21 across the zones), every trait drawn independently. Tests and runs use it for now. It says nothing about real residents.
- `respondents.csv` (local only, git-ignored): one code per real respondent in a zone (45 of 50). It stays out of the repository until the survey data is cleared for publication. The raw responses are never committed.

To build the real table from the raw export:

```powershell
.\.venv\Scripts\python.exe scripts\build_respondents.py "<path to the survey .csv or .csv.zip>"
```

## Development

| Task | Command |
|---|---|
| Test | `.\.venv\Scripts\python.exe -m pytest` |
| Lint | `.\.venv\Scripts\python.exe -m ruff check .` |
| Format | `.\.venv\Scripts\python.exe -m ruff format .` |
| Frontend type-check and build | `npm run build` (in `frontend/`) |

`requirements.lock` records the exact backend versions last installed and tested. Continuous integration runs lint, tests and the frontend build on every push to `main` and on every pull request.

## Roadmap

| Stage | Builds |
|---|---|
| 1 Foundation **(built)** | Map, zones, persona codec, population sampling, disruption catalogue |
| 2 World | Movement with traffic, disruptions that change the world, sentiment index, database, the tick loop, checkpoint and resume |
| 3 Decisions | Decision gating, three memory layers, prompt builder, model providers, replay log |
| 4 Product surface | Run control API and the interface |
| 5 Evaluation readiness | Batch runner, analysis scripts, fault injection |
| 6 Evaluation | Multi-seed evaluation on a tagged build |

## Author

Joshua Ong, Asia Pacific University of Technology & Innovation.
