import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Background, ControlButton, Controls, MarkerType, ReactFlow, useReactFlow, useUpdateNodeInternals } from "@xyflow/react";
import {
  Activity, ArrowDown, Moon, Sun, ArrowLeft, ArrowRight, ArrowUp, ChevronRight, CornerDownRight, EyeOff, Info, LayoutGrid, PanelRightClose, PanelRightOpen, Play, RotateCcw,
  Search, ShieldAlert, TriangleAlert, X,
} from "lucide-react";

import TileNode from "./TileNode.jsx";
import { iconFor } from "./icons.js";
import { DEFAULT_DIRECTION, DIRECTIONS, isDirection, layout } from "./layout.js";
import {
  DASHED_RELS, DEFAULT_GROUPS, GROUP_LABEL, GROUP_ORDER, explorePreset, presetFromHash,
} from "./data.js";

const nodeTypes = { tile: TileNode };
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const reduceMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const NO_LIGHT = { nodes: new Map(), edges: new Set() };
const STEP_MS = 700;
// The question banner floats over the top of the canvas, so every fit keeps its top edge clear of it.
const BANNER_CLEARANCE = "84px";
const OVERVIEW_PADDING = { top: BANNER_CLEARANCE, x: "3%", bottom: "4%" };
const FOCUS_PADDING = { top: BANNER_CLEARANCE, x: "10%", bottom: "8%" };
const KIND_ICON = { blast_radius: Activity, root_cause: Search, pci_scope: ShieldAlert };
const TABS = [["ask", "Ask"], ["nodes", "Nodes"], ["answer", "Answer"], ["details", "Details"]];
const PANEL_KEY = "tremlo.panelOpen";
const LAYOUT_KEY = "tremlo.layout";
const THEME_KEY = "tremlo.theme";
const DIRECTION_ICON = { TB: ArrowDown, LR: ArrowRight, BT: ArrowUp, RL: ArrowLeft };

// Remember whether the panel was hidden, per browser. Storage can be unavailable (private windows,
// some file:// setups), so every access is guarded and the default is "open".
function readPanelPref() {
  try { return window.localStorage.getItem(PANEL_KEY) !== "false"; } catch { return true; }
}
function savePanelPref(open) {
  try { window.localStorage.setItem(PANEL_KEY, String(open)); } catch { /* not available: fine */ }
}
// The layout direction, remembered the same way. Default: top to bottom.
function readLayoutPref() {
  try {
    const stored = window.localStorage.getItem(LAYOUT_KEY);
    return isDirection(stored) ? stored : DEFAULT_DIRECTION;
  } catch { return DEFAULT_DIRECTION; }
}
function saveLayoutPref(direction) {
  try { window.localStorage.setItem(LAYOUT_KEY, direction); } catch { /* not available: fine */ }
}
// Light or dark. Until the toggle is used, the page follows the system setting (and keeps following it).
const darkQuery = () => window.matchMedia("(prefers-color-scheme: dark)");
function readThemePref() {
  try {
    const stored = window.localStorage.getItem(THEME_KEY);
    return stored === "light" || stored === "dark" ? stored : null;
  } catch { return null; }
}
function saveThemePref(theme) {
  try { window.localStorage.setItem(THEME_KEY, theme); } catch { /* not available: fine */ }
}

export default function App({ data }) {
  const flow = useReactFlow();
  const updateNodeInternals = useUpdateNodeInternals();
  const nodeById = useMemo(() => new Map(data.nodes.map((n) => [n.data.id, n.data])), [data]);
  const allEdges = useMemo(() => data.edges.map((e) => e.data), [data]);
  const groups = useMemo(() => GROUP_ORDER.filter((g) => data.nodes.some((n) => n.data.group === g)), [data]);

  const [enabled, setEnabled] = useState(() => new Set(DEFAULT_GROUPS));
  const [forced, setForced] = useState(() => new Set()); // nodes an answer needs even if their group is hidden
  const [active, setActive] = useState(null); // the question being shown
  const [light, setLight] = useState(NO_LIGHT); // lit nodes (id -> time lit) and lit edges
  const [dim, setDim] = useState(false);
  const [culprit, setCulprit] = useState(null);
  const [selected, setSelected] = useState(null);
  const [focused, setFocused] = useState(null); // index of the answer shown alone
  const [tab, setTab] = useState("ask");
  const [query, setQuery] = useState("");
  const [panelOpen, setPanelOpen] = useState(readPanelPref);
  const [incidentHidden, setIncidentHidden] = useState(false);
  const [direction, setDirection] = useState(readLayoutPref);
  const [theme, setTheme] = useState(() => readThemePref() || (darkQuery().matches ? "dark" : "light"));
  // The recorded incident (see sample-infra/CONVENTIONS.md): drives the red strip and the FAILING badge.
  const incident = data.meta && data.meta.incident && data.meta.incident.at ? data.meta.incident : null;
  const failingId = incident && incident.node && nodeById.has(incident.node) ? incident.node : null;
  const [fit, setFit] = useState({ ids: null, tick: 0 });
  const [moved, setMoved] = useState({}); // tiles the user dragged: id -> position (kept until re-arranged)
  const token = useRef(0); // cancels an animation in progress
  // Sizes React Flow measured for each tile, and which tile is being dragged. We build fresh node
  // objects on every change, and React Flow hides (then re-measures) any node object that arrives
  // without `measured`: that was the blink while dragging and animating. So hand both back each time.
  const measured = useRef({});
  const dragging = useRef(new Set());

  // --- what is on the canvas --------------------------------------------------------------
  const visibleIds = useMemo(
    () => data.nodes.map((n) => n.data)
      .filter((n) => enabled.has(n.group) || forced.has(n.id) || n.id === selected)
      .map((n) => n.id),
    [data, enabled, forced, selected],
  );
  const visibleKey = visibleIds.join("|");
  const visible = useMemo(() => new Set(visibleIds), [visibleKey]); // eslint-disable-line react-hooks/exhaustive-deps
  const positions = useMemo(() => layout(visibleIds, allEdges, direction), [visibleKey, allEdges, direction]); // eslint-disable-line react-hooks/exhaustive-deps

  const nodes = useMemo(() => visibleIds.map((id) => {
    const litAt = light.nodes.get(id);
    return {
      id, type: "tile", position: moved[id] || positions[id],
      measured: measured.current[id], dragging: dragging.current.has(id),
      data: {
        node: nodeById.get(id), direction, lit: litAt != null, litAt,
        faded: dim && litAt == null, culprit: culprit === id, selected: selected === id, failing: failingId === id,
      },
    };
  }), [visibleIds, positions, moved, nodeById, direction, light, dim, culprit, selected, failingId]);

  // Dragging: React Flow reports each move; remember it so the tile stays where it was dropped,
  // even when questions are asked or groups are shown and hidden.
  const onNodesChange = useCallback((changes) => {
    const updates = {};
    let dragEnded = false;
    for (const change of changes) {
      if (change.type === "dimensions" && change.dimensions) measured.current[change.id] = change.dimensions;
      if (change.type === "position") {
        if (change.dragging) dragging.current.add(change.id);
        else if (dragging.current.delete(change.id)) dragEnded = true;
        if (change.position) updates[change.id] = change.position;
      }
    }
    if (Object.keys(updates).length || dragEnded) setMoved((prev) => ({ ...prev, ...updates }));
  }, []);

  // A new direction lays everything out again: dragged positions no longer fit, so drop them, move the
  // arrow points to the new sides (React Flow must re-measure them) and fit the graph again.
  const chooseDirection = useCallback((next) => {
    setDirection(next);
    saveLayoutPref(next);
    setMoved({});
    setFit((prev) => ({ ids: prev.ids, tick: Date.now() }));
  }, []);
  useEffect(() => { updateNodeInternals(visibleIds); }, [direction]); // eslint-disable-line react-hooks/exhaustive-deps

  // The toggle picks a theme and remembers it; data-theme on <html> switches the colour tokens.
  const toggleTheme = useCallback(() => {
    setTheme((prev) => {
      const next = prev === "dark" ? "light" : "dark";
      saveThemePref(next);
      return next;
    });
  }, []);
  useEffect(() => { document.documentElement.dataset.theme = theme; }, [theme]);
  useEffect(() => {
    // No choice made yet: follow the system if it changes while the page is open.
    const query = darkQuery();
    const follow = (e) => { if (!readThemePref()) setTheme(e.matches ? "dark" : "light"); };
    query.addEventListener("change", follow);
    return () => query.removeEventListener("change", follow);
  }, []);

  const rearrange = useCallback(() => {
    setMoved({});
    setFit((prev) => ({ ids: prev.ids, tick: Date.now() }));
  }, []);

  const edges = useMemo(() => allEdges
    .filter((e) => visible.has(e.source) && visible.has(e.target))
    .map((e) => {
      const lit = light.edges.has(e.id);
      return {
        id: e.id, source: e.source, target: e.target, type: "default",
        animated: lit, zIndex: lit ? 10 : 0,
        label: lit ? e.rel : undefined,
        className: [DASHED_RELS.has(e.rel) ? "is-dashed" : "", lit ? "is-lit" : "", dim && !lit ? "is-faded" : ""].join(" "),
        markerEnd: { type: MarkerType.ArrowClosed, width: 14, height: 14, color: lit ? "var(--accent)" : "var(--edge)" },
      };
    }), [allEdges, visible, light, dim]);

  // Re-fit after the layout changes or a new focus is asked for. React Flow can only fit once it has
  // measured the canvas and the newly shown tiles, and fitView quietly returns false until then,
  // so retry for up to two seconds.
  useEffect(() => {
    let cancelled = false;
    let tries = 0;
    let timer;
    const attempt = async () => {
      if (cancelled) return;
      const ids = fit.ids && fit.ids.filter((id) => visible.has(id));
      const duration = reduceMotion() ? 0 : 450;
      let done;
      if (ids && ids.length) {
        // An answer: always show every node on its path, even if that means zooming out.
        done = await flow.fitView({ nodes: ids.map((id) => ({ id })), padding: FOCUS_PADDING, maxZoom: 1.25, duration });
      } else {
        done = await flow.fitView({ padding: OVERVIEW_PADDING, maxZoom: 1.25, duration }); // the whole graph
      }
      if (!done && tries++ < 20) timer = setTimeout(attempt, 100);
    };
    timer = setTimeout(attempt, 50);
    return () => { cancelled = true; clearTimeout(timer); };
  }, [fit, visibleKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // --- actions -------------------------------------------------------------------------------
  const runPreset = useCallback(async (preset) => {
    const mine = ++token.current;
    const ids = [...new Set([...preset.layers.flatMap((l) => l.nodes), ...preset.answers.flatMap((a) => a.nodes)])];
    setActive(preset); setFocused(null); setForced(new Set(ids)); setLight(NO_LIGHT); setDim(true); setCulprit(null);
    setTab("answer"); setFit({ ids, tick: Date.now() });
    window.history.replaceState(null, "", `#${preset.id}`);
    const still = !reduceMotion();
    if (still) await wait(500); // let the layout and zoom settle first
    for (const layer of preset.layers) {
      if (mine !== token.current) return;
      const now = performance.now();
      setLight((prev) => {
        const lit = new Map(prev.nodes);
        layer.nodes.forEach((id) => lit.set(id, now));
        const litEdges = new Set(prev.edges);
        layer.edges.forEach((id) => litEdges.add(id));
        return { nodes: lit, edges: litEdges };
      });
      if (still) await wait(STEP_MS);
    }
    if (mine === token.current && preset.kind === "root_cause" && preset.answers.length) setCulprit(preset.answers[0].id);
  }, []);

  const reset = useCallback(() => {
    token.current++;
    setActive(null); setFocused(null); setForced(new Set()); setLight(NO_LIGHT); setDim(false); setCulprit(null);
    setSelected(null); setTab("ask"); setMoved({}); setFit({ ids: null, tick: Date.now() });
    window.history.replaceState(null, "", window.location.pathname + window.location.search);
  }, []);

  const showPanel = useCallback((open) => {
    setPanelOpen(open);
    savePanelPref(open);
    setFit((prev) => ({ ids: prev.ids, tick: Date.now() })); // the canvas changed width: re-fit
  }, []);

  const selectNode = useCallback((id, { focus = false } = {}) => {
    setSelected(id); setTab("details");
    setPanelOpen((open) => { if (!open) savePanelPref(true); return true; }); // show the node's details
    if (focus) setFit({ ids: [id], tick: Date.now() });
  }, []);

  function showAnswer(index) {
    token.current++; // stop the animation
    const answer = active.answers[index];
    const now = performance.now();
    setFocused(index); setDim(true);
    setLight({ nodes: new Map(answer.nodes.map((id) => [id, now])), edges: new Set(answer.edges) });
    setCulprit(answer.flag === "culprit" ? answer.id : null);
    setFit({ ids: answer.nodes, tick: Date.now() });
  }

  // "Find the cause" on the incident strip: the root cause of the failing service.
  const causePreset = failingId
    ? data.presets.find((p) => p.id === `why:${failingId}`) || explorePreset(data, "why", failingId)
    : null;
  const causeShown = Boolean(active && causePreset && active.id === causePreset.id);

  function toggleGroup(group) {
    setEnabled((prev) => {
      const next = new Set(prev);
      next.has(group) ? next.delete(group) : next.add(group);
      return next;
    });
  }

  // Deep links (#why:checkout) and a small console API for debugging.
  useEffect(() => {
    const fromHash = () => {
      const hash = decodeURIComponent(window.location.hash.slice(1));
      if (hash.startsWith("node:") && nodeById.has(hash.slice(5))) return selectNode(hash.slice(5), { focus: true });
      const p = presetFromHash(data, window.location.hash);
      if (p) runPreset(p);
    };
    fromHash();
    window.addEventListener("hashchange", fromHash);
    window.tremlo = { data, runPreset, reset, selectNode, flow };
    return () => window.removeEventListener("hashchange", fromHash);
  }, [data, nodeById, runPreset, reset, selectNode, flow]);

  // --- render -----------------------------------------------------------------------------------
  const meta = data.meta || {};
  const nodeTotal = Object.values(meta.node_counts || {}).reduce((a, b) => a + b, 0) || data.nodes.length;
  const edgeTotal = Object.values(meta.edge_counts || {}).reduce((a, b) => a + b, 0) || data.edges.length;

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <Logo />
          <span className="brand-name">Tremlo</span>
          {/* Hidden for now: <span className="brand-sub">See the tremor before you ship</span> */}
        </div>
        <div className="topbar-right">
          <button
            className="icon-btn" onClick={toggleTheme} role="switch" aria-checked={theme === "dark"}
            aria-label="Dark mode" title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
          >
            {theme === "dark" ? <Sun size={16} /> : <Moon size={16} />}
          </button>
        </div>
      </header>

      <div className="subbar">
        <nav className="crumbs" aria-label="Location">
          <strong>{active ? active.title : "Overview"}</strong>
          <span className="tag">{nodeTotal} nodes · {edgeTotal} edges</span>
        </nav>
        <div className="actions">
          <div className="layout-picker" role="radiogroup" aria-label="Layout direction">
            {DIRECTIONS.map((d) => {
              const Icon = DIRECTION_ICON[d.id];
              return (
                <button
                  key={d.id} role="radio" aria-checked={direction === d.id} title={`Layout: ${d.label.toLowerCase()}`}
                  aria-label={d.label} onClick={() => chooseDirection(d.id)}
                >
                  <Icon size={15} />
                </button>
              );
            })}
          </div>
          <button className="btn" onClick={() => active && runPreset(active)} disabled={!active}><Play size={15} />Replay</button>
          <button className="btn" onClick={reset}><RotateCcw size={15} />Reset</button>
          <button
            className="btn btn-icon" onClick={() => showPanel(!panelOpen)}
            aria-expanded={panelOpen} aria-controls="tremlo-panel"
            title={panelOpen ? "Hide the panel" : "Show the panel"} aria-label={panelOpen ? "Hide the panel" : "Show the panel"}
          >
            {panelOpen ? <PanelRightClose size={16} /> : <PanelRightOpen size={16} />}
          </button>
        </div>
      </div>

      {incident && !incidentHidden && (
        <div className="incident-strip" role="status">
          <TriangleAlert size={16} aria-hidden="true" className="incident-icon" />
          <span className="incident-label">Incident</span>
          <span className="incident-text">{incident.summary || "An incident was recorded."}</span>
          <span className="incident-time">since {incident.at.replace("T", " ").replace(":00Z", " UTC")}</span>
          <span className="incident-actions">
            {causePreset && (
              <button className="btn btn-danger" onClick={() => runPreset(causePreset)} disabled={causeShown}>
                {causeShown ? "Showing the likely cause" : "Find the cause"}
              </button>
            )}
            <button className="icon-btn" onClick={() => setIncidentHidden(true)} title="Hide the incident strip" aria-label="Hide the incident strip">
              <X size={16} />
            </button>
          </span>
        </div>
      )}

      <div className={panelOpen ? "main" : "main panel-closed"}>
        <section className="canvas" aria-label="Infrastructure graph">
          <div className="banner">
            <div className="banner-title">{active ? active.question : "Infrastructure graph"}</div>
            <div className="banner-sub">
              {active
                ? "Computed in Relate by the same query as the command line."
                : "Pick a question, click any node, or drag tiles to rearrange."}
            </div>
          </div>
          <div className="flow">
          <ReactFlow
            nodes={nodes} edges={edges} nodeTypes={nodeTypes}
            onNodesChange={onNodesChange}
            onNodeClick={(_, node) => selectNode(node.id)}
            onPaneClick={() => setSelected(null)}
            nodesDraggable nodeDragThreshold={4}
            nodesConnectable={false} edgesFocusable={false}
            minZoom={0.15} maxZoom={2.5} colorMode={theme}
          >
            <Background variant="dots" gap={20} size={1.3} color="var(--grid)" />
            <Controls position="bottom-left" showInteractive={false}>
              <ControlButton
                onClick={rearrange} disabled={!Object.keys(moved).length}
                title="Re-arrange: put dragged tiles back" aria-label="Re-arrange: put dragged tiles back"
              >
                <LayoutGrid size={14} />
              </ControlButton>
            </Controls>
          </ReactFlow>
          </div>
          <Legend />
        </section>

        {panelOpen && (
        <aside className="sidebar" id="tremlo-panel" aria-label="Tremlo panel">
          <div className="sidebar-head">
            <span>Explore</span>
            <button className="icon-btn" onClick={() => showPanel(false)} title="Hide the panel" aria-label="Hide the panel">
              <PanelRightClose size={16} />
            </button>
          </div>
          <div className="tabs" role="tablist">
            {TABS.map(([key, label]) => (
              <button key={key} role="tab" aria-selected={tab === key} className={tab === key ? "tab is-active" : "tab"} onClick={() => setTab(key)}>
                {label}
              </button>
            ))}
          </div>
          <div className="tab-body" role="tabpanel" aria-live="polite">
            {tab === "ask" && <AskTab presets={data.presets} active={active} onRun={runPreset} onBrowse={() => setTab("nodes")} />}
            {tab === "nodes" && (
              <NodesTab
                data={data} groups={groups} enabled={enabled} onToggle={toggleGroup}
                query={query} setQuery={setQuery} selected={selected} onSelect={(id) => selectNode(id, { focus: true })}
              />
            )}
            {tab === "answer" && <AnswerTab active={active} focused={focused} onShow={showAnswer} onAsk={() => setTab("ask")} />}
            {tab === "details" && (
              <DetailsTab
                node={selected ? nodeById.get(selected) : null} data={data} edges={allEdges}
                onAsk={runPreset} onSelect={(id) => selectNode(id, { focus: true })}
              />
            )}
          </div>
        </aside>
        )}
      </div>
    </div>
  );
}

// --- sidebar tabs ---------------------------------------------------------------------------------

function AskTab({ presets, active, onRun, onBrowse }) {
  return (
    <>
      <p className="section-label">Questions</p>
      <ul className="list">
        {presets.map((p) => {
          const Icon = KIND_ICON[p.kind] || Activity;
          return (
            <li key={p.id}>
              <button className={active && active.id === p.id ? "row is-active" : "row"} onClick={() => onRun(p)}>
                <span className="row-icon"><Icon size={18} /></span>
                <span className="row-text">
                  <span className="row-title">{p.title}</span>
                  <span className="row-sub">{p.question}</span>
                </span>
                <ChevronRight className="row-chevron" size={16} />
              </button>
            </li>
          );
        })}
      </ul>
      <p className="hint">
        <Info size={14} /> Any service, data store or resource can be asked about too: click it on the graph, or find it in{" "}
        <button className="link" onClick={onBrowse}>Nodes</button>.
      </p>
    </>
  );
}

function NodesTab({ data, groups, enabled, onToggle, query, setQuery, selected, onSelect }) {
  const q = query.trim().toLowerCase();
  const rank = (g) => GROUP_ORDER.indexOf(g);
  const rows = data.nodes.map((n) => n.data)
    .filter((n) => !q || [n.id, n.name, n.kind, n.description].some((v) => v && v.toLowerCase().includes(q)))
    .sort((a, b) => rank(a.group) - rank(b.group) || a.name.localeCompare(b.name));
  return (
    <>
      <label className="search">
        <Search size={16} aria-hidden="true" />
        <input type="search" placeholder="Search by name" value={query} onChange={(e) => setQuery(e.target.value)} aria-label="Search nodes by name" />
      </label>
      <div className="chips" aria-label="Show on the graph">
        {groups.map((g) => (
          <button key={g} className={`chip g-${g}`} aria-pressed={enabled.has(g)} onClick={() => onToggle(g)}>
            <i aria-hidden="true" />{GROUP_LABEL[g]} {data.nodes.filter((n) => n.data.group === g).length}
          </button>
        ))}
      </div>
      <ul className="list">
        {rows.map((n) => {
          const Icon = iconFor(n);
          return (
            <li key={n.id}>
              <button className={selected === n.id ? "row is-active" : "row"} onClick={() => onSelect(n.id)}>
                <span className={`row-icon g-${n.group}`}><Icon size={18} /></span>
                <span className="row-text">
                  <span className="row-title">{n.name}</span>
                  <span className="row-sub mono">{n.kind} · {n.source}</span>
                </span>
                {!enabled.has(n.group) ? <EyeOff className="row-chevron" size={15} aria-label="hidden on the graph" /> : <ChevronRight className="row-chevron" size={16} />}
              </button>
            </li>
          );
        })}
        {!rows.length && <li className="empty">No node matches “{query}”.</li>}
      </ul>
    </>
  );
}

function AnswerTab({ active, focused, onShow, onAsk }) {
  if (!active) {
    return (
      <div className="empty-state">
        <p>No question yet.</p>
        <button className="btn btn-primary" onClick={onAsk}>Pick a question</button>
      </div>
    );
  }
  const params = Object.keys(active.params || {}).length ? `\n\n-- parameters: ${JSON.stringify(active.params)}` : "";
  return (
    <>
      <p className="section-label">{active.title}</p>
      <p className="question">{active.question}</p>
      {active.answers.length ? (
        <ul className="list answers">
          {active.answers.map((a, i) => (
            <li key={a.id + i}>
              <button className={focused === i ? "answer is-active" : "answer"} onClick={() => onShow(i)}>
                <span className="answer-title">
                  {a.title}
                  {a.flag ? <span className={`pill pill-${a.flag}`}>{a.flag.toUpperCase()}</span> : null}
                </span>
                <span className="answer-detail">{a.detail}</span>
                <span className="path">{a.path || "(starting point)"}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="empty">{active.empty || "Nothing found."}</p>
      )}
      {active.answers.length ? <p className="hint"><CornerDownRight size={14} /> Click an answer to show just its path.</p> : null}
      <details className="cypher" open>
        <summary>Cypher used</summary>
        <pre>{active.cypher + params}</pre>
      </details>
    </>
  );
}

function DetailsTab({ node, data, edges, onAsk, onSelect }) {
  if (!node) return <div className="empty-state"><p>Click a node on the graph, or pick one in Nodes.</p></div>;
  const Icon = iconFor(node);
  const out = edges.filter((e) => e.source === node.id);
  const inc = edges.filter((e) => e.target === node.id);
  const rows = [["kind", node.kind], ["source", node.source], node.classification ? ["classification", node.classification] : null,
    ...Object.entries(node.props || {})].filter((r) => r && r[1] != null && r[1] !== "");
  const questions = [["blast", "Check tremor"], ["why", "Why is this failing?"]]
    .map(([kind, label]) => [explorePreset(data, kind, node.id), label]).filter(([p]) => p);
  return (
    <div className="details">
      <div className="details-head">
        <span className={`row-icon big g-${node.group}`}><Icon size={22} /></span>
        <div>
          <div className="badge">{node.group}</div>
          <h3>{node.name}</h3>
        </div>
      </div>
      {node.description ? <p className="muted">{node.description}</p> : null}
      {questions.length ? (
        <div className="question-buttons">
          {questions.map(([p, label], i) => (
            <button key={p.id} className={i === 0 ? "btn btn-primary" : "btn"} onClick={() => onAsk(p)}>{label}</button>
          ))}
        </div>
      ) : (
        <p className="hint"><Info size={14} /> Questions are available for services, data stores and resources.</p>
      )}
      <p className="section-label">Properties</p>
      <table className="props">
        <tbody>{rows.map(([k, v]) => <tr key={k}><td>{k}</td><td>{String(v)}</td></tr>)}</tbody>
      </table>
      <Connections title="Depends on / uses" edges={out} pick={(e) => e.target} arrow="→" onSelect={onSelect} />
      <Connections title="Used by" edges={inc} pick={(e) => e.source} arrow="←" onSelect={onSelect} />
    </div>
  );
}

function Connections({ title, edges, pick, arrow, onSelect }) {
  if (!edges.length) return null;
  return (
    <details className="connections" open={edges.length <= 8}>
      <summary>{title} ({edges.length})</summary>
      <ul>
        {edges.map((e) => (
          <li key={e.id} className="mono">
            {e.rel} {arrow} <button className="link" onClick={() => onSelect(pick(e))}>{pick(e)}</button>
          </li>
        ))}
      </ul>
    </details>
  );
}

function Legend() {
  return (
    <div className="legend" aria-hidden="true">
      <span><i className="lg-line" /> depends on / reads / writes</span>
      <span><i className="lg-dash" /> changes, deploys</span>
      <span><i className="lg-lit" /> the tremor</span>
      <span><span className="pill pill-pci">PCI</span> card data</span>
    </div>
  );
}

function Logo() {
  return (
    <svg width="22" height="22" viewBox="0 0 32 32" aria-hidden="true">
      <g fill="none" stroke="var(--accent)" strokeWidth="2.8">
        <circle cx="16" cy="16" r="4" fill="var(--accent)" />
        <circle cx="16" cy="16" r="9" opacity=".7" />
        <circle cx="16" cy="16" r="14" opacity=".4" />
      </g>
    </svg>
  );
}
