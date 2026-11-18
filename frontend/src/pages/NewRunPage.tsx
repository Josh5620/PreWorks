import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  ApiError,
  KIND_LABELS,
  createRun,
  fetchMap,
  fetchModels,
  fetchRun,
  plainError,
  runLabel,
  type CityMap,
  type DisruptionKind,
  type ModelList,
  type Place,
} from "../api";
import { go } from "../router";
import { useHealth } from "../lib/health";
import { placeAtTile, placesById, straightRun, xyOf } from "../lib/geometry";
import { Icon, SignIcon } from "../ui/Icons";
import {
  ChoiceCards,
  ErrText,
  Field,
  Note,
  Segmented,
  Stepper,
  Switch,
} from "../ui/kit";
import { useToast } from "../ui/toast";
import EditorMap from "../newrun/EditorMap";
import DisruptionItem, { SIGN } from "../newrun/DisruptionItem";
import {
  MAP_SIZES,
  NEW_DISRUPTION,
  autoName,
  blankDraft,
  deciderOf,
  draftFromRun,
  problems,
  stepsDone,
  ticksOf,
  toRequest,
  type Draft,
  type DraftDisruption,
} from "../newrun/draft";
import { closureFrom, spotProblem } from "../newrun/rules";
import { tilesOf } from "../lib/town";
import "../styles/newrun.css";

type Tool = "select" | DisruptionKind;
const TOOLS: { value: Tool; label: string }[] = [
  { value: "select", label: "Select" },
  { value: "roadblock", label: "Roadblock" },
  { value: "road_closure", label: "Road closure" },
  { value: "construction", label: "Construction" },
];

/** A backend refusal, kept next to the field it is about. */
interface ServerError {
  field: "who" | "dis" | "general";
  text: string;
}

function Badge({ n, done }: { n: number; done: boolean }) {
  return (
    <span className="badge" aria-hidden="true">
      {done ? <Icon name="check" small /> : n}
    </span>
  );
}

/** New run: the map editor on the stage and the settings panel on the right. */
export default function NewRunPage({ from }: { from: string | null }) {
  const say = useToast();
  const { down } = useHealth();
  const [models, setModels] = useState<ModelList | null>(null);
  const [draft, setDraft] = useState<Draft | null>(
    from ? null : blankDraft(null),
  );
  const [fromName, setFromName] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [map, setMap] = useState<CityMap | null>(null);
  const [tool, setTool] = useState<Tool>("select");
  const [pending, setPending] = useState<number | null>(null);
  const [moving, setMoving] = useState<number | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [refusal, setRefusal] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [server, setServer] = useState<ServerError | null>(null);
  const nextKey = useRef(1);

  // The models (and the default spend limit), and the run to copy settings from.
  useEffect(() => {
    let gone = false;
    fetchModels()
      .then((m) => !gone && setModels(m))
      .catch(() => {});
    if (from)
      fetchRun(from)
        .then((r) => {
          if (gone) return;
          const d = draftFromRun(r, null);
          nextKey.current = d.disruptions.length + 1;
          setDraft(d);
          setFromName(runLabel(r));
        })
        .catch((e: Error) => {
          if (gone) return;
          setLoadError(plainError(e.message));
          setDraft(blankDraft(null));
        });
    return () => {
      gone = true;
    };
  }, [from]);
  useEffect(() => {
    if (models && draft && !draft.limit)
      setDraft({
        ...draft,
        limit: `$${models.spend_cap_usd.toFixed(2)}`,
        model: draft.model || models.default_model,
        // a fresh run defaults to the AI when a key is set; a copied run keeps its own choice
        who: !from && models.live_key_set ? "ai" : draft.who,
      });
  }, [models, draft]);

  const mapSeed = draft?.mapSeed;
  const size = draft?.size;
  useEffect(() => {
    if (mapSeed === undefined || !size) return;
    let gone = false;
    fetchMap(mapSeed, MAP_SIZES[size].w, MAP_SIZES[size].h)
      .then((m) => !gone && setMap(m))
      .catch((e: Error) => !gone && setLoadError(plainError(e.message)));
    return () => {
      gone = true;
    };
  }, [mapSeed, size]);

  const places = useMemo(
    () => (map ? placesById(map) : new Map<number, Place>()),
    [map],
  );
  const byTile = useMemo(
    () => (map ? placeAtTile(map) : new Map<number, Place>()),
    [map],
  );
  const list = useMemo(() => draft?.disruptions ?? [], [draft]);

  const update = useCallback((patch: Partial<Draft>) => {
    setDraft((d) => (d ? { ...d, ...patch } : d));
    setServer(null);
  }, []);
  const setList = (next: DraftDisruption[]) => update({ disruptions: next });

  // ---- placing on the map ----
  const kindNow: DisruptionKind | null =
    moving !== null
      ? (list[moving]?.kind ?? null)
      : tool === "select"
        ? null
        : tool;
  const why = useCallback(
    (tile: number): string | null => {
      if (!map || !kindNow) return null;
      if (kindNow === "road_closure" && pending !== null) {
        const r = closureFrom(map, pending, tile, list, places, moving);
        return "why" in r ? r.why : null;
      }
      return spotProblem(map, kindNow, tile, list, places, byTile, moving);
    },
    [map, kindNow, pending, list, places, byTile, moving],
  );
  const preview = useCallback(
    (tile: number) => {
      if (!map || pending === null) return null;
      const r = closureFrom(map, pending, tile, list, places, moving);
      if ("tiles" in r) return { tiles: r.tiles, ok: true };
      const [ax, ay] = xyOf(map, pending);
      const [bx, by] = xyOf(map, tile);
      const line =
        ax === bx || ay === by ? straightRun(map, pending, tile) : null;
      return { tiles: line ?? [pending], ok: false };
    },
    [map, pending, list, places, moving],
  );

  const add = (kind: DisruptionKind, tile: number, tiles: number[]) => {
    const d: DraftDisruption = {
      key: nextKey.current++,
      kind,
      ...NEW_DISRUPTION,
      tiles: kind === "construction" ? [] : tiles,
      place_id:
        kind === "construction" ? (byTile.get(tile)?.place_id ?? null) : null,
    };
    setList([...list, d]);
    setSelected(list.length);
    say(
      `${KIND_LABELS[kind]} ${list.length + 1} placed. Set its strength and timing on the right.`,
    );
  };
  const act = (tile: number) => {
    if (!map || !draft) return;
    setRefusal(null);
    if (moving !== null) {
      const d = list[moving];
      let patch: Partial<DraftDisruption>;
      if (d.kind === "road_closure") {
        if (pending === null) {
          const w = spotProblem(
            map,
            "road_closure",
            tile,
            list,
            places,
            byTile,
            moving,
          );
          if (w) return setRefusal(w);
          return setPending(tile);
        }
        const r = closureFrom(map, pending, tile, list, places, moving);
        if ("why" in r) return setRefusal(r.why);
        patch = { tiles: r.tiles };
      } else {
        const w = spotProblem(map, d.kind, tile, list, places, byTile, moving);
        if (w) return setRefusal(w);
        patch =
          d.kind === "construction"
            ? { place_id: byTile.get(tile)?.place_id ?? null }
            : { tiles: [tile] };
      }
      setList(list.map((x, i) => (i === moving ? { ...x, ...patch } : x)));
      setSelected(moving);
      setMoving(null);
      setPending(null);
      setTool("select");
      return say(`${KIND_LABELS[d.kind]} ${moving + 1} moved.`);
    }
    if (tool === "select") {
      const i = list.findIndex((d) => tilesOf(d, places).includes(tile));
      setSelected(i >= 0 ? i : null);
      if (i >= 0)
        document
          .querySelector(`[data-dis="${list[i].key}"]`)
          ?.scrollIntoView({ block: "nearest" });
      return;
    }
    if (tool === "road_closure") {
      if (pending === null) {
        const w = spotProblem(
          map,
          "road_closure",
          tile,
          list,
          places,
          byTile,
          null,
        );
        if (w) return setRefusal(w);
        return setPending(tile);
      }
      const r = closureFrom(map, pending, tile, list, places, null);
      if ("why" in r) return setRefusal(r.why);
      setPending(null);
      return add("road_closure", tile, r.tiles);
    }
    const w = spotProblem(map, tool, tile, list, places, byTile, null);
    if (w) return setRefusal(w);
    add(tool, tile, [tile]);
  };
  const pickTool = (t: Tool) => {
    setTool(t);
    setPending(null);
    setMoving(null);
    setRefusal(null);
    if (t !== "select") setSelected(null);
  };

  // Esc backs out of a half-drawn closure or a move, then out of the tool.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape" || e.defaultPrevented) return;
      if (pending !== null || moving !== null) {
        setPending(null);
        setMoving(null);
        setRefusal("Cancelled.");
      } else if (tool !== "select") pickTool("select");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const hint = (() => {
    if (moving !== null && list[moving]) {
      const d = list[moving];
      const step =
        d.kind === "road_closure"
          ? pending === null
            ? "Click where it should start."
            : "Now click where it ends."
          : "Click its new spot.";
      return {
        lead: `Moving ${KIND_LABELS[d.kind].toLowerCase()} ${moving + 1}.`,
        text: `${step} Esc to cancel.`,
      };
    }
    if (tool === "select")
      return {
        lead: "Pick a sign above",
        text: "to place it, or click a sign on the map to edit it.",
      };
    if (tool === "roadblock")
      return { lead: "Roadblock:", text: "click one road tile." };
    if (tool === "construction")
      return {
        lead: "Construction:",
        text: "click a building. It closes it and slows the roads around it.",
      };
    return pending === null
      ? { lead: "Road closure:", text: "click where it starts on a road." }
      : {
          lead: "Road closure:",
          text: "now click where it ends, on the same straight road. Esc to cancel.",
        };
  })();

  // ---- layout: fit the map under the tool row ----
  const topRef = useRef<HTMLDivElement>(null);
  const [insets, setInsets] = useState({
    top: 80,
    right: 16,
    bottom: 16,
    left: 16,
  });
  useLayoutEffect(() => {
    const read = () =>
      setInsets({
        top: (topRef.current?.offsetHeight ?? 52) + 28,
        right: 16,
        bottom: 16,
        left: 16,
      });
    read();
    const ro = new ResizeObserver(read);
    if (topRef.current) ro.observe(topRef.current);
    return () => ro.disconnect();
  }, [draft === null]);

  // ---- run ----
  const bad = draft ? problems(draft) : {};
  const decider = draft ? deciderOf(draft) : "none";
  const noKey = models !== null && !models.live_key_set;
  const run = async () => {
    if (!draft) return;
    const keys = Object.keys(bad);
    if (keys.length) {
      const first = keys[0];
      say(
        `Fix the marked ${first.startsWith("dis-") ? "disruption" : "field"} before running.`,
      );
      if (first.startsWith("dis-")) {
        const i = list.findIndex((d) => `dis-${d.key}` === first);
        setSelected(i);
        requestAnimationFrame(() =>
          document.getElementById(`${first}-len`)?.focus(),
        );
      } else document.getElementById(`f-${first}`)?.focus();
      return;
    }
    setBusy(true);
    try {
      const created = await createRun(toRequest(draft));
      go({ name: "run", id: created.run_id });
    } catch (e) {
      const msg = (e as Error).message;
      const text =
        (e instanceof ApiError && e.status === 422
          ? "The simulator refused these settings: "
          : "") + plainError(msg);
      const field: ServerError["field"] = msg.startsWith("auth:")
        ? "who"
        : msg.startsWith("placement:")
          ? "dis"
          : "general";
      setServer({ field, text });
      say(
        field === "general"
          ? text
          : "The simulator refused these settings. See the marked part.",
      );
      setBusy(false);
    }
  };

  if (!draft)
    return (
      <div className="stage newrun" aria-busy="true">
        <p className="sr" role="status">
          Loading the settings…
        </p>
      </div>
    );

  const done = [...stepsDone(draft, bad, noKey)];
  const count = (k: Place["kind"]) =>
    map?.places.filter((p) => p.kind === k).length ?? 0;
  const townLine = map
    ? `The same town for every run: ${map.width} × ${map.height} tiles, ${count("home")} homes, ${count("work")} workplaces, ${count("shop")} shops, ${count("park")} parks.`
    : "Loading the town…";
  const ai = decider === "live";
  const ticks = ticksOf(draft);
  const summary = [
    decider === "none" ? "Distance rule" : ai ? "AI model" : "Test decider",
    `${list.length} disruption${list.length === 1 ? "" : "s"}`,
    `${draft.days || "?"} days`,
    `${draft.agents || "?"} residents`,
    ...(draft.traffic ? [`${draft.traffic} traffic only`] : []),
    ...(ai ? [`up to ${draft.limit || "?"}`] : []),
  ].join(" · ");

  return (
    <div className="stage newrun">
      <aside className="side" aria-labelledby="nr-title">
        <header>
          <h1 id="nr-title">New run</h1>
          <p className="sub">
            {fromName
              ? `Settings copied from “${fromName}”. Change anything, then press Run.`
              : "Set up the town and its disruptions, then press Run."}
          </p>
        </header>
        {down && (
          <div className="offbar">
            <Note warn>
              <b>Can’t reach the simulator.</b> Start the backend (see the
              README), then try again. Your set-up stays here.
            </Note>
          </div>
        )}
        {loadError && (
          <div className="offbar">
            <Note warn>
              <b>Something didn’t load.</b> {loadError}
            </Note>
          </div>
        )}
        <div className="scroll">
          <ol className="steps">
            <li className="step" data-done={String(done[0])}>
              <h2 id="h-dis">
                <Badge n={1} done={done[0]} />
                Disruptions{" "}
                {list.length > 0 && <span>{list.length} placed</span>}
              </h2>
              {server?.field === "dis" && (
                <Note warn>
                  <b>The simulator refused a disruption.</b> {server.text}
                </Note>
              )}
              {list.length === 0 ? (
                <p className="emptydis">
                  None yet. Pick Roadblock, Road closure or Construction above
                  the map and click a spot. A run with none is a useful baseline
                  to compare against.
                </p>
              ) : (
                <div className="dislist">
                  {list.map((d, i) => (
                    <DisruptionItem
                      key={d.key}
                      d={d}
                      no={i + 1}
                      open={selected === i}
                      problem={bad[`dis-${d.key}`]}
                      ticks={ticks}
                      onToggle={() => setSelected(selected === i ? null : i)}
                      onChange={(patch) =>
                        setList(
                          list.map((x, k) =>
                            k === i ? { ...x, ...patch } : x,
                          ),
                        )
                      }
                      onMove={() => {
                        setMoving(i);
                        setPending(null);
                        setRefusal(null);
                        setTool(d.kind);
                        document
                          .querySelector<HTMLCanvasElement>(
                            ".newrun .mapcanvas",
                          )
                          ?.focus();
                      }}
                      onRemove={() => {
                        const removed = d;
                        setList(list.filter((_, k) => k !== i));
                        setSelected(null);
                        say(`${KIND_LABELS[d.kind]} removed.`, {
                          label: "Undo",
                          run: () =>
                            setDraft((cur) => {
                              if (!cur) return cur;
                              const next = [...cur.disruptions];
                              next.splice(i, 0, removed);
                              return { ...cur, disruptions: next };
                            }),
                        });
                      }}
                    />
                  ))}
                </div>
              )}
            </li>

            <li className="step" data-done={String(done[1])}>
              <h2 id="h-who">
                <Badge n={2} done={done[1]} />
                Who decides
              </h2>
              <ChoiceCards
                labelledBy="h-who"
                value={draft.who}
                onChange={(v) => update({ who: v })}
                options={[
                  {
                    value: "rule",
                    title: "Distance rule (no AI)",
                    text: "Residents get upset by how close they live or work to a disruption.",
                    cost: "Instant · free",
                  },
                  {
                    value: "ai",
                    title: "AI model",
                    text: "An AI picks each resident’s reaction and says why, in their own words.",
                    cost: "About 5 to 8 minutes · about 10 to 20 cents",
                    disabled: noKey,
                    extra: noKey ? (
                      <span className="d why">
                        <b>Off: no AI key is set on the backend.</b> Add one to
                        the backend’s settings file and restart it.
                      </span>
                    ) : undefined,
                  },
                ]}
              />
              {server?.field === "who" && (
                <p className="err" role="alert">
                  <Icon name="alert" small />
                  <span>{server.text}</span>
                </p>
              )}
              {draft.who === "ai" && (
                <div className="row2">
                  <Field label="Model" htmlFor="nr-model">
                    {/* any OpenRouter id (provider/name) can be typed; the list only suggests known ones */}
                    <input
                      id="nr-model"
                      className="select"
                      list="nr-model-list"
                      value={draft.model}
                      placeholder="provider/model-name"
                      spellCheck={false}
                      onChange={(e) => update({ model: e.target.value.trim() })}
                    />
                    <datalist id="nr-model-list">
                      {(models?.models ?? []).map((m) => (
                        <option key={m} value={m} />
                      ))}
                    </datalist>
                  </Field>
                  <Field
                    label="Stop if it costs more than"
                    htmlFor="f-limit"
                    hint="The run stops itself at this amount."
                    error={bad.limit && <ErrText {...bad.limit} />}
                  >
                    <Stepper
                      id="f-limit"
                      value={draft.limit}
                      step={0.5}
                      min={0.5}
                      max={50}
                      format={(n) => `$${n.toFixed(2)}`}
                      describedBy="f-limit-msg"
                      labelLess="Lower the limit"
                      labelMore="Raise the limit"
                      onChange={(v) => update({ limit: v })}
                    />
                  </Field>
                </div>
              )}
            </li>

            <li className="step" data-done={String(done[2])}>
              <h2 id="h-town">
                <Badge n={3} done={done[2]} />
                Town
              </h2>
              <div className="row2">
                <Field
                  label="Residents"
                  htmlFor="f-agents"
                  hint={
                    draft.traffic
                      ? `1 to 100, plus ${draft.traffic} traffic-only (no AI)`
                      : "1 to 100"
                  }
                  error={bad.agents ? <ErrText {...bad.agents} /> : undefined}
                >
                  <Stepper
                    id="f-agents"
                    value={draft.agents}
                    min={1}
                    max={100}
                    describedBy="f-agents-msg"
                    labelLess="Fewer residents"
                    labelMore="More residents"
                    onChange={(v) => update({ agents: v })}
                  />
                </Field>
                <Field
                  label="Length in days"
                  htmlFor="f-days"
                  hint={`${ticks} quarter-days`}
                  error={bad.days && <ErrText {...bad.days} />}
                >
                  <Stepper
                    id="f-days"
                    value={draft.days}
                    min={1}
                    max={120}
                    describedBy="f-days-msg"
                    labelLess="Shorter"
                    labelMore="Longer"
                    onChange={(v) => update({ days: v })}
                  />
                </Field>
              </div>
              <div className="row2">
                <Field
                  label="Residents seed"
                  htmlFor="f-seed"
                  hint="Picks who lives in town and where they live and work. A new number gives new people."
                  error={bad.seed && <ErrText {...bad.seed} />}
                >
                  <Stepper
                    id="f-seed"
                    value={draft.seed}
                    min={0}
                    describedBy="f-seed-msg"
                    labelLess="Previous seed"
                    labelMore="Next seed"
                    onChange={(v) => update({ seed: v })}
                  />
                </Field>
              </div>
              <p className="townline">{townLine}</p>
            </li>

            <li className="step" data-done={String(busy)}>
              <h2 id="h-run">
                <Badge n={4} done={busy} />
                Run
              </h2>
              <Field
                label={
                  <>
                    Name <span className="tiny">(optional)</span>
                  </>
                }
                htmlFor="nr-name"
                hint="Left empty, the run is named after what’s in it."
              >
                <input
                  id="nr-name"
                  className="input"
                  autoComplete="off"
                  maxLength={80}
                  value={draft.name}
                  placeholder={autoName(draft)}
                  onChange={(e) => update({ name: e.target.value })}
                />
              </Field>

              <details className="more">
                <summary>
                  Developer options{" "}
                  <small>for testing the app, not for studies</small>
                </summary>
                <div className="devopts">
                  <fieldset>
                    <legend id="h-test">Test decider</legend>
                    <ChoiceCards
                      labelledBy="h-test"
                      value={draft.test}
                      onChange={(v) => update({ test: v })}
                      options={[
                        {
                          value: "none",
                          title: "None",
                          text: "Use the choice above.",
                        },
                        {
                          value: "scripted",
                          title: "Scripted replies",
                          text: "Fixed test replies, no AI, no cost. Marked “test reply” in the viewer.",
                        },
                        {
                          value: "rule",
                          title: "Rule decider",
                          text: "A fixed rule picks each reaction. No AI, no cost.",
                        },
                      ]}
                    />
                  </fieldset>
                  <fieldset disabled={decider === "none"}>
                    <legend>Who decides each quarter-day</legend>
                    <Segmented
                      label="Who decides each quarter-day"
                      value={draft.activation}
                      onChange={(v) => update({ activation: v })}
                      options={[
                        {
                          value: "gated",
                          label: "Only residents with a reason",
                          disabled: decider === "none",
                        },
                        {
                          value: "full",
                          label: "Everyone, every time",
                          disabled: decider === "none",
                        },
                      ]}
                    />
                  </fieldset>
                  <Switch
                    on={draft.memory}
                    disabled={decider === "none"}
                    onChange={(v) => update({ memory: v })}
                    label="Residents remember what happened"
                    help={
                      decider === "none"
                        ? "Only for runs where residents decide."
                        : "Turn off to test without memory."
                    }
                  />
                  <Switch
                    on={decider === "none" ? draft.distanceRule : true}
                    disabled={decider !== "none"}
                    onChange={(v) => update({ distanceRule: v })}
                    label="Use the distance rule"
                    help={
                      decider === "none"
                        ? "Turn off for a control run where distance upsets no one."
                        : "Always on when residents decide."
                    }
                  />
                </div>
              </details>
              {server?.field === "general" && (
                <Note warn>
                  <b>The run didn’t start.</b> {server.text}
                </Note>
              )}
            </li>
          </ol>
        </div>
        <footer>
          <div className="summary mono">{summary}</div>
          <button
            type="button"
            className={busy ? "btn primary busy" : "btn primary"}
            disabled={busy || down}
            onClick={() => void run()}
          >
            {busy ? "Starting the run…" : "Run"}
          </button>
        </footer>
      </aside>
      <div className="mapcell">
        {map && (
          <EditorMap
            map={map}
            list={list}
            placing={kindNow !== null}
            pending={pending}
            selected={selected}
            insets={insets}
            why={why}
            preview={preview}
            onAct={act}
            onCursor={(t) => setRefusal(kindNow ? why(t) : null)}
            label="Town map. Pick a sign, then click a spot, or use the arrow keys and Enter."
            describedBy="nr-hint"
          />
        )}

        <div className="toprow" ref={topRef}>
          <section className="sign white tools" aria-label="Place on the map">
            <span className="lab">Place</span>
            <div className="toolseg" role="group" aria-label="Tool">
              {TOOLS.map((t) => (
                <button
                  key={t.value}
                  type="button"
                  aria-pressed={tool === t.value && moving === null}
                  onClick={() => pickTool(t.value)}
                >
                  {t.value === "select" ? (
                    <Icon name="pointer" />
                  ) : (
                    <SignIcon name={SIGN[t.value]} />
                  )}
                  {t.label}
                </button>
              ))}
            </div>
          </section>
          <p
            id="nr-hint"
            className={
              refusal && refusal !== "Cancelled." ? "hintsign bad" : "hintsign"
            }
            aria-live="polite"
          >
            {refusal && refusal !== "Cancelled." ? (
              refusal
            ) : (
              <>
                {refusal && "Cancelled. "}
                <b>{hint.lead}</b> {hint.text}
              </>
            )}
          </p>
        </div>
      </div>
    </div>
  );
}
