# Demo quick start

## 1. Get the latest (each PC)

```
git pull
cd frontend
npm install
cd ..
```

First time on a PC only: run `scripts\setup.ps1` (makes `.venv`). Your `.env` must have `RESPONDENTS=real` and the OpenRouter key.

## 2. Start (two terminals, in this folder)

Terminal 1 (backend):
```
.venv\Scripts\python.exe -m uvicorn sandbox.api.app:app --port 8000
```

Terminal 2 (screens):
```
cd frontend
npm run dev
```

Open **http://localhost:5173**. Stop with Ctrl+C in each terminal.

## 3. What to show (about 5 minutes)

1. **Runs** (first screen): the list on the left, the preview on the right (town at its worst moment, index line, most upset quote). "Show older runs" reveals the old grid-town runs.
2. **Viewer**: open a run. It opens on the worst moment. Point at the big grid: homes outlined orange to red by how upset the people living there are, the blue line where people lose time, named streets, the roadblock sign. Click a home to pin that resident's words. Pick a resident for their story (upset over 30 days, their reactions). Press play.
3. **Run report**: in a finished run, press "Run report". Facts (index, residents upset, time lost, most impacted streets on a small map, each disruption). On an AI run, "Write the analysis" makes one AI call (about 1-2 cents) and adds a headline, a summary of what residents thought, suggestions and a feasibility rating per disruption. "Print or save as PDF" works.
4. **New Run**: the numbered checklist. Place a roadblock on a road cell. Choose "Distance rule (no AI)" for a free run that finishes in seconds; "AI model" costs about 10-20 cents and takes 5-8 minutes.
5. **Compare**: tick 2 runs on the Runs page and press Compare: the verdict first, then the chart and both towns.

Tip: an AI run on the new town has not been recorded yet. For residents' real words on screen, open an older AI run ("Show older runs"), or start one AI run before the demo.

## 4. UAT files (in the vault, `FYProject/07-Documentation/uat/`)

- `uat-tester-pack.pdf` / `.docx`: consent page, 8 tasks, the form (printable).
- `uat-tasks-and-questions.html`: the tasks and questions as one page (open in a browser).
- `uat-tester-pack-preview.html`: the pack as a web page.
- `uat-plan.md`, `uat-task-script.md`, `uat-form.md`, `uat-emails.md`: the plan, script, form and invitation emails.
