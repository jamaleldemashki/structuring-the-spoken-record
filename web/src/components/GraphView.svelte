<script lang="ts">
  import ViewControls from "./ViewControls.svelte";
  import cytoscape from "cytoscape";
  import { DURATION, reducedMotion } from "../lib/motion.ts";
  import { onDestroy, untrack } from "svelte";
  import { app, DETAIL_SIZE } from "../lib/state.svelte.ts";
  import { buildGraph, type GraphSpec } from "../lib/graph.ts";
  import { screenDiameter, seed, type GraphSettings as Forces, type SimLink, type SimNode } from "../lib/forces.ts";
  import { chooseLabels } from "../lib/labels.ts";
  import type { LayoutReply, LayoutRequest } from "../lib/layout.worker.ts";
  import { cssToken, typeStyle } from "../lib/entityStyle.ts";
  import { livedActive } from "../lib/filters.ts";
  import { episodeMarks, itemPositions, selectionLength, selectionPositions } from "../lib/episodes.ts";
  import { zoomGlide } from "../lib/zoom.ts";
  import { startLight, type MapLight } from "../lib/mapLight.ts";
  import BackToResults from "./BackToResults.svelte";
  import ConnectBox from "./ConnectBox.svelte";
  import LegendRow from "./LegendRow.svelte";
  import ActiveFilters from "./ActiveFilters.svelte";
  import SelectionBar from "./SelectionBar.svelte";
  import PublicationAxis from "./PublicationAxis.svelte";
  import Search from "./Search.svelte";
  import { mapPlaces } from "../lib/sky.svelte.ts";

  let container: HTMLDivElement;
  // Glow under the topics and flowing light over the relations (mapLight.ts).
  let glowLayer: HTMLCanvasElement;
  let lightLayer: HTMLCanvasElement;
  let lights = $state.raw<MapLight | null>(null);
  let cy: cytoscape.Core | null = null;
  let nodesKey = "";
  let edgesKey = "";
  // The force simulation runs in a worker. run numbers the layouts, so late positions of an
  // earlier graph are ignored; order is the node order the worker sends positions in.
  let worker: Worker | null = null;
  let run = 0;
  let order: string[] = [];
  let latest: Float32Array | null = null;
  let frame = 0;
  /** In an exploration: the share of the map's room for hubs. */
  const EXPLORATION_HUB = 0.5;
  /** Every change of what the map shows (a filter, a type, a level, a slider, an exploration growing,
   *  other links) spreads the picture again at full strength (alpha 1), so busy items never stay
   *  crowded next to each other. It starts from where the items are, so the change is seen as one
   *  movement, and the view fits the picture when it has come to rest. (Before 2026-12-05 placed items
   *  only moved on gently, 0.3 to 0.5, and a filter left the rest scattered at their old places.) */
  const RESPREAD_HEAT = 1;
  let fitOnRest = false, fitWhenShown = false;
  /** The items of the last layout in each mode, to tell a change that left items out. */
  const laidOut: Record<"full" | "focused", Set<string>> = { full: new Set(), focused: new Set() };
  let fitWhenSettled = false;
  let arranging = $state(false);
  /** The drawing shows where the last layout came to rest (what the sky may glide to). */
  let placesFinal = true, restPending = false;
  let drawn = new Map<string, cytoscape.NodeSingular>();
  // Episodes stand on a line through the middle, taking turns a little above and below it so
  // their labels stay clear of each other. Pixels on screen. How many there are decides the numbers.
  let marks = episodeMarks(0, 1);
  const UNNAMED_OPACITY = 0.7;
  /** A portrait is only drawn on a node at least this wide on screen. Smaller, it would be a blur. */
  const PORTRAIT_SIZE = 24;
  /** Free room between the line of episodes and the items. */
  const LINE_ROOM = 30;
  /** Free room around a node when the layout ends: names can be read in an exploration, so more there. */
  const NODE_ROOM = { full: 2.5, focused: 12 };
  /** The details panel usually opens, so the whole map is laid out for the width that leaves. */
  const PANEL_WIDTH = 390;
  /** How much of an item's place along the line comes from even spreading, the rest from its date. */
  const EVEN_SHARE = 0.92;
  const ROOM_MARGIN = { full: 1.3, focused: 2.4 };
  // A number from an item's id. It keeps an item on the same side whatever else is in view.
  function spot(id: string) {
    let h = 2166136261;
    for (let i = 0; i < id.length; i++) h = Math.imul(h ^ id.charCodeAt(i), 16777619);
    return h >>> 0;
  }
  const sideOf = (id: string) => (spot(id) % 2 ? -1 : 1);
  /** Room kept at the left and right end of the axis, and above and below, in pixels. */
  const AXIS_MARGIN = 36, HEIGHT_MARGIN = 24;
  /** How far out a graph without the line of episodes can be zoomed. */
  const MIN_ZOOM = 0.05;
  /** Height of the time axis under the graph, in pixels. */
  const AXIS_HEIGHT = 34;
  // Above this many links, panning and zooming move a snapshot of the graph instead of redrawing it.
  const LARGE = 800;
  // Last drawn positions per mode, so filtering moves nodes instead of scrambling them.
  const positions = { full: new Map<string, { x: number; y: number }>(), focused: new Map<string, { x: number; y: number }>() };
  // The zoom each mode's picture was first laid out for.
  const placedAt: { full: number | null; focused: number | null } = { full: null, focused: null };
  let stage: HTMLDivElement;
  // The legend shares the scope's row when it can: it is tried in shorter steps until it stands on the
  // scope's line, and wraps with its full words only when even the shortest does not fit.
  let chrome = $state<HTMLDivElement>();
  function fitLegend() {
    const scope = chrome?.querySelector<HTMLElement>(".scope"), legend = chrome?.querySelector<HTMLElement>(".legend");
    if (!chrome || !scope || !legend) return;
    delete chrome.dataset.tight;
    if (getComputedStyle(chrome).display === "contents") { legend.dataset.compact = "0"; return; }
    // The last step also narrows the field for adding a topic and shortens Find a connection to Connect.
    for (let level = 0; level <= 4; level++) {
      legend.dataset.compact = String(Math.min(level, 3));
      if (level === 4) chrome.dataset.tight = "";
      if (Math.abs(legend.offsetTop - scope.offsetTop) < 4) return;
    }
    delete chrome.dataset.tight;
    legend.dataset.compact = "0";
  }
  // Fitting measures the layout, so it waits for the frame: many changes at once (a selection
  // rewrites the toolbar) are measured once, after the writes, instead of forcing a layout each.
  let legendFrame = 0;
  const fitLegendSoon = () => { legendFrame ||= requestAnimationFrame(() => { legendFrame = 0; fitLegend(); }); };
  $effect(() => {
    if (!chrome) return;
    const watch = new ResizeObserver(fitLegendSoon);
    watch.observe(chrome);
    const changes = new MutationObserver(fitLegendSoon);
    changes.observe(chrome, { childList: true, subtree: true, characterData: true });
    fitLegend();
    return () => { watch.disconnect(); changes.disconnect(); cancelAnimationFrame(legendFrame); legendFrame = 0; };
  });
  let glide: ReturnType<typeof zoomGlide> | null = null;
  // The exploration whose positions are stored, so a new one starts from a clean layout.
  let laidOutRoot: string | null = null;
  let fitTimer = 0;
  // The right-click menu of a node.
  let menu = $state<{ id: string; x: number; y: number } | null>(null);

  // The current pan and zoom, for the time axis, and whether the axis is in use.
  let viewport = $state({ zoom: 1, pan: 0, width: 0 });
  let viewportFrame = 0;
  // The positions stored above were made with or without the axis.
  let laidOutWith: string | null = null;
  // One switch, the Episodes filter: the axis only means something with the episodes on it.
  const timeOn = $derived(app.filters!.episodes && !app.path && !!app.publication);
  const only = $derived(app.filters!.only);
  // With only some episodes, each stands with its items around it and the axis does not place them.
  const onlyLength = $derived(selectionLength(new Set(app.links.map((l) => l.source)).size));
  // The length of the line of episodes in graph units.
  const lineLength = $derived(only ? onlyLength : app.publication ? app.publication.right - app.publication.left : 0);
  // The view follows the size of the screen until the user moves it. The fit button brings that back.
  let followScreen = true;
  // Zooming out past full width: the axis stays across the whole screen and the graph spreads
  // with it. Cytoscape can only zoom evenly, so the drawn x positions are multiplied by this
  // number while the zoom goes down. Nodes get smaller and more of the height comes into view.
  // Everything stored and sent to the worker stays without it.
  let stretch = 1;
  let laidOutMode: "full" | "focused" | null = null;
  const layoutKey = $derived(`${timeOn}|${only ? [...only].sort().join() : ""}|${app.detail}`);
  const selectedEpisode = $derived(app.selection?.kind === "episode" ? app.selection.id : null);

  const onlyTime = $derived.by(() => {
    if (!only || !app.idx) return null;
    const scale = selectionPositions(app.ds!.episodes.filter((e) => only.has(e.id)), onlyLength);
    return { scale, items: itemPositions(app.links, app.idx, scale) };
  });

  // What was selected is drawn, even if the map's choice of topics would leave it out.
  const alwaysDrawn = $derived(app.visibleFocus ? [...app.livedIds, app.visibleFocus] : app.livedIds);
  const spec = $derived<GraphSpec>(app.idx
    ? buildGraph(app.mapEdges, app.idx, app.vp, { mode: app.mode, focus: selectedEpisode ?? app.visibleFocus, path: app.path,
        scene: app.scene, always: alwaysDrawn,
        // A lifespan window selects people, so the map keeps its own choice of items then.
        episodes: { links: app.mode === "focused" ? app.links : app.mapMentions, show: app.filters!.episodes, everyItem: !livedActive(app.filters!) },
        time: !timeOn ? null : only ? onlyTime : { scale: app.publication!, items: app.itemTimes } })
    : { nodes: [], edges: [] });
  // Height in the 3D view is when people lived, so publication dates and episodes stay out of it.
  const spec3D = $derived<GraphSpec>(app.ui.threeD && app.idx
    ? buildGraph(app.mapEdges, app.idx, app.vp, { mode: app.mode, focus: app.visibleFocus, path: app.path, scene: app.scene, always: alwaysDrawn })
    : { nodes: [], edges: [] });
  const exploring = $derived(app.mode === "focused" && !app.path && app.steps.length > 0);
  const root = $derived(app.steps[0]?.id ?? null);


  // The zoom the sizes are worked out for. It follows the real zoom in small steps. On a map of a
  // few hundred items restyling costs about as much as drawing one frame, so the sizes follow the
  // zoom while it moves, in fine steps, and nodes and names keep their size on screen the whole
  // way, as in the first prototype. A larger map is restyled once the zoom has come to rest:
  // meanwhile everything scales with the view, which is the cheapest thing to draw.
  // Links are many more and thin, so while moving they are restyled only in coarse steps.
  const FINE_STEP = Math.log(1.1), COARSE_STEP = Math.log(1.15), RESTYLE_WHILE_MOVING = 400;
  const followsZoom = () => !!cy && cy.nodes().length <= RESTYLE_WHILE_MOVING;
  let styleZoom = 1;
  // The zoom the links were last restyled for; while the zoom moves they lag behind the nodes.
  let linkZoom = 1;
  const z = () => styleZoom;
  const sizeOnScreen = (n: cytoscape.NodeSingular) => n.data("episode")
    ? marks.size * app.graph.nodeSize : screenDiameter(n.data("passages"), app.graph.nodeSize, n.data("lead"), z());
  const labelFont = (n: cytoscape.NodeSingular) => (n.data("episode") ? 10.5 : 10.5 + Math.min(2.5, Math.sqrt(n.data("passages")) / 3));

  // A new size makes cytoscape draw a node and its name again instead of reusing the picture it
  // keeps of them, which costs far more than restyling (measured: a zoom step that resized all 210
  // nodes of a map at once took 70 to 120 ms, against 20 ms without). So a new size is handed out a
  // few elements per frame, those in view first, and the zoom never waits for it.
  function applyZoomToSizes() {
    if (!cy) return;
    const next = Math.exp(Math.round(Math.log(cy.zoom()) / FINE_STEP) * FINE_STEP);
    if (moving) {
      if (next === styleZoom) return;
      styleZoom = next;
      // Only the nodes, unless the links have fallen a coarse step behind. Names are chosen again
      // when the view rests (labelsSoon); while moving they keep their size.
      const links = Math.abs(Math.log(next / linkZoom)) >= COARSE_STEP;
      if (links) linkZoom = next;
      restyle(links);
      return;
    }
    // At rest the same steps, so a zoom that has settled needs no second pass over everything.
    if (next === styleZoom && next === linkZoom) { if (!restyling) writeLabels(); return; }
    const links = next !== linkZoom;
    styleZoom = linkZoom = next;
    restyle(links, writeLabels);
  }

  /** Elements restyled per frame. Edges are drawn without a cached picture and cost less. */
  const RESTYLE_PER_FRAME = 24, EDGES_PER_NODE = 6;
  type Restyled = cytoscape.NodeSingular | cytoscape.EdgeSingular;
  let restyleQueue: Restyled[] = [];
  let restyleFrame = 0, restyling = false, restyled: (() => void) | null = null;
  /** Restyles the nodes (and the links), those in view first, a few per frame, then calls `done`. */
  function restyle(links: boolean, done?: () => void) {
    if (!cy) return;
    const box = cy.extent();
    const seen = (n: cytoscape.NodeSingular) => { const p = n.position(); return p.x >= box.x1 && p.x <= box.x2 && p.y >= box.y1 && p.y <= box.y2; };
    const nodes = cy.nodes().toArray() as cytoscape.NodeSingular[];
    // A restyle under way that already includes the links keeps them.
    const withLinks = links || (restyling && restyleQueue.some((e) => e.isEdge()));
    restyleQueue = [...nodes.filter(seen), ...nodes.filter((n) => !seen(n)), ...(withLinks ? cy.edges().toArray() : [])];
    restyling = true;
    if (done) restyled = done;
    restyleFrame ||= requestAnimationFrame(restyleStep);
  }
  function restyleStep() {
    restyleFrame = 0;
    if (!cy) return;
    const batch: Restyled[] = [];
    let cost = 0;
    while (restyleQueue.length && cost < RESTYLE_PER_FRAME) {
      const e = restyleQueue.shift()!;
      if (e.removed()) continue;
      batch.push(e);
      cost += e.isEdge() ? 1 / EDGES_PER_NODE : 1;
    }
    // cytoscape takes an array of elements here; its types only name element definitions.
    if (batch.length) (cy.collection(batch as unknown as cytoscape.CollectionArgument) as unknown as { updateStyle(): void }).updateStyle();
    if (restyleQueue.length) { restyleFrame = requestAnimationFrame(restyleStep); return; }
    restyling = false;
    const done = restyled;
    restyled = null;
    done?.();
  }
  let moving = false;
  let sizeTimer = 0;
  function sizesSoon() {
    clearTimeout(sizeTimer);
    sizeTimer = window.setTimeout(applyZoomToSizes, 110);
  }

  /** Writes the names that fit, the most important first. Runs when the view has come to rest. */
  let labelTimer = 0;
  function labelsSoon() {
    clearTimeout(labelTimer);
    labelTimer = window.setTimeout(writeLabels, 90);
  }
  function writeLabels() {
    if (!cy) return;
    const list = cy.nodes().map((n) => {
      const p = n.renderedPosition();
      // Episodes come first as long as their names can all be written. A long run keeps them for zooming in.
      const important = n.hasClass("focus") ? 1e9 : n.hasClass("near") ? 1e6 : n.data("episode") && marks.rows <= 2 && marks.size >= 16 ? 1e5 : 0;
      return { id: n.id(), x: p.x, y: p.y, r: n.renderedWidth() / 2, text: n.data("label") as string, font: labelFont(n),
        priority: important + n.data("passages") * (n.data("lead") ? 1.35 : 1) };
    });
    const axis = untrack(() => timeOn) ? AXIS_HEIGHT : 0;
    const chosen = chooseLabels(list, cy.width(), cy.height() - axis);
    cy.batch(() => { for (const n of cy!.nodes()) { const on = chosen.has(n.id()); if (n.hasClass("named") !== on) n.toggleClass("named", on); } });
  }

  // How many links are lit now. The more there are, the lighter each is drawn (see edge.near).
  let litCount = 1;
  function light(edges: cytoscape.EdgeCollection) {
    litCount = Math.max(1, edges.length);
    edges.addClass("near");
  }

  function stylesheet(): cytoscape.StylesheetJson {
    // Reading a CSS variable is slow, so each colour is read once per restyle, not once per node.
    const colours = new Map<string, string>();
    const t = (name: string) => colours.get(name) ?? (colours.set(name, cssToken(name)), colours.get(name)!);
    const g = app.graph;
    const font = "IBM Plex Sans, system-ui, sans-serif";
    return [
      { selector: "node", style: {
        "background-color": (n: cytoscape.NodeSingular) => t(typeStyle(n.data("type")).token),
        shape: (n: cytoscape.NodeSingular) => typeStyle(n.data("type")).shape,
        // Sizes are given in graph units, which the zoom scales. Dividing by the zoom makes them
        // sizes on screen. The zoom used here follows the view when it rests, see applyZoomToSizes.
        width: (n: cytoscape.NodeSingular) => sizeOnScreen(n) / z(),
        height: (n: cytoscape.NodeSingular) => sizeOnScreen(n) / z(),
        label: "", color: t("ink"), "font-family": font,
        "font-size": (n: cytoscape.NodeSingular) => labelFont(n) / z(),
        "min-zoomed-font-size": 0,
        "text-valign": "bottom", "text-margin-y": () => 2 / z(), "text-wrap": "ellipsis", "text-max-width": () => `${150 / z()}px`,
        // A halo in the colour of the ground keeps a name readable over the links, without a box.
        "text-outline-color": t("bg"), "text-outline-width": () => 2.5 / z(), "text-outline-opacity": 0.9, "font-weight": 500,
        "border-width": () => 1 / z(), "border-color": t("bg"),
        // A name fades in when it is written, instead of appearing at once.
        "text-opacity": 0, "transition-property": "text-opacity, opacity", "transition-duration": reducedMotion() ? 0 : 0.25 } },
      // The fifth type on: a ring in place of a filled circle.
      { selector: "node[?ring]", style: { "background-color": t("bg"), "border-width": () => 2 / z(), "border-color": t("neutral-2") } },
      // A portrait fills the node, if the node is large enough to show it. The ring keeps the type colour.
      ...(g.portraits ? [{ selector: "node[image]", style: {
        "background-image": "data(image)", "background-fit": "cover" as const, "background-clip": "node" as const,
        "background-image-crossorigin": "anonymous" as const, "background-image-opacity": (n: cytoscape.NodeSingular) => (sizeOnScreen(n) >= PORTRAIT_SIZE ? 1 : 0),
        "border-width": () => 2 / z(), "border-color": (n: cytoscape.NodeSingular) => t(typeStyle(n.data("type")).token) } }] : []),
      { selector: "node[?episode]", style: { "font-weight": 600 } },
      // Which names are written is decided by writeLabels. The selected and the pointed-at item always are.
      // Named items stand in front. The others recede, so a full map has a foreground to read.
      { selector: "node", style: { opacity: UNNAMED_OPACITY } },
      { selector: "node[?episode]", style: { opacity: 1, "z-index": 6 } },
      { selector: "node.named, node.focus, node.pointed", style: { label: "data(label)", "text-opacity": 1, opacity: 1, "z-index": 5 } },
      { selector: "node.focus", style: { "border-width": () => 3 / z(), "border-color": t("ink"), "font-weight": 600 } },
      { selector: "edge", style: {
        "curve-style": "bezier", width: (e: cytoscape.EdgeSingular) => Math.max(0.35, e.data("width") * g.linkThickness * Math.min(1, Math.sqrt(z()))) / z(),
        "line-color": t("edge-co"), "line-style": "solid",
        label: "", "font-family": font, "font-size": () => 10.5 / z(), color: t("ink-2"), "text-rotation": "autorotate",
        "text-background-color": t("surface"), "text-background-opacity": 0.95, "text-background-padding": () => `${2 / z()}px`,
        "text-background-shape": "roundrectangle" } },
      // Straight "haystack" lines are the cheapest edges to draw, and co-discussion has no direction.
      { selector: "edge.co", style: { "curve-style": "haystack", "haystack-radius": 0, "line-opacity": 0.7 } },
      // Links to episodes stay in the background, they are many and mostly say "named here".
      { selector: "edge.mention", style: { "curve-style": "haystack", "haystack-radius": 0, "line-style": "solid", "line-color": t("edge-episode") } },
      { selector: "edge.relation", style: { "line-style": "solid", "line-color": t("edge-relation"),
        "target-arrow-color": t("edge-relation"), "target-arrow-shape": g.arrows ? "triangle" : "none" } },
      { selector: "edge.relation.unverified", style: { "line-style": "dashed" } },
      { selector: "edge.lab, edge.hover, edge:selected", style: { label: "data(label)" } },
      // The links of what is selected or pointed at are lit, not thickened: a hub can have hundreds,
      // and thick lines would merge into a dark fan. Each stays thin (at most 1.2 px) and turns ink, as
      // strongly as the number of lit links allows: a few read clearly, hundreds as a light spray, so
      // the neighbours (in front, with their names) carry the emphasis. Named relations stay about twice
      // as visible as "discussed together", and among those the stronger pairs read first.
      { selector: "edge.near", style: { "z-index": 9, "line-color": t("ink"), "target-arrow-color": t("ink"),
        width: (e: cytoscape.EdgeSingular) => Math.max(0.6, Math.min(1.2, e.data("width") * g.linkThickness * 0.75)) / z(),
        "line-opacity": (e: cytoscape.EdgeSingular) => {
          const crowd = Math.min(1, 6 / Math.sqrt(litCount));
          return e.hasClass("relation") ? Math.max(0.3, 0.85 * crowd) : Math.max(0.1, (0.2 + 0.25 * Math.min(1, e.data("width") / 1.6)) * crowd);
        } } },
      // Only the one link under the pointer grows and says what it is.
      { selector: "edge.hover", style: { "z-index": 11, "line-color": t("ink"), "target-arrow-color": t("ink"), "line-opacity": 1,
        width: (e: cytoscape.EdgeSingular) => Math.max(1.6, 1.6 * e.data("width") * g.linkThickness) / z() } },
      { selector: "edge:selected", style: { width: () => 3 / z(), "line-color": t("ink"), "target-arrow-color": t("ink") } },
      { selector: "node.hover, node.near, node.pointed", style: { "z-index": 10, opacity: 1 } },
      { selector: ".dim", style: { opacity: 0.15 } },
    ];
  }

  function elements(s: GraphSpec): cytoscape.ElementDefinition[] {
    return [
      ...s.nodes.map((n) => ({ group: "nodes" as const, data: { id: n.id, label: n.label, type: n.type, passages: n.passages, lead: n.lead, ...(n.episode ? { episode: true } : {}), ...(n.image ? { image: n.image } : {}), ...(typeStyle(n.type).ring ? { ring: true } : {}) },
        classes: n.focus ? "focus" : "" })),
      ...s.edges.map((e) => ({ group: "edges" as const, data: { id: e.id, source: e.source, target: e.target, label: e.label, width: e.width },
        classes: [e.kind === "relation" ? "relation" : e.kind === "mentioned_in" ? "mention" : "co", e.kind === "relation" && !e.verified ? "unverified" : "", e.showLabel ? "lab" : ""].join(" ") })),
    ];
  }

  /**
   * Brings the drawing to these elements in place: what left is removed, what is new is added, what
   * stays keeps its element, with its data changed only where it differs. Cytoscape then reuses the
   * pictures it keeps of the elements that stayed; removing and adding everything cost 77 ms on a
   * map of 411 nodes against 19 ms for adding a dozen. A link keeps its ends under its id.
   */
  function syncElements(s: GraphSpec) {
    if (!cy) return;
    const defs = elements(s);
    const wanted = new Set(defs.map((d) => d.data.id!));
    cy.batch(() => {
      cy!.elements().filter((e) => !wanted.has(e.id())).remove();
      const fresh: cytoscape.ElementDefinition[] = [];
      for (const d of defs) {
        const el = cy!.getElementById(d.data.id!);
        if (el.empty()) { fresh.push(d); continue; }
        const now = el.data(), changed: Record<string, unknown> = {};
        for (const [k, v] of Object.entries(d.data)) if (now[k] !== v) changed[k] = v;
        for (const k of Object.keys(now)) if (!(k in d.data)) el.removeData(k);
        if (Object.keys(changed).length) el.data(changed);
        // The classes the data gives; those the view adds (names, dimming) are set again after.
        if (d.group === "nodes") el.toggleClass("focus", String(d.classes ?? "") === "focus");
        else el.toggleClass("lab", String(d.classes ?? "").split(" ").includes("lab"));
      }
      cy!.add(fresh);
    });
  }

  function post(message: LayoutRequest) {
    worker?.postMessage(message);
  }

  /** Copies the newest positions onto the drawing once per frame, leaving a dragged node alone. */
  function draw() {
    frame = 0;
    if (!cy || !latest) return;
    labelsSoon();
    const xy = latest, store = positions[app.mode];
    latest = null;
    cy.batch(() => {
      order.forEach((id, i) => {
        const p = { x: xy[2 * i], y: xy[2 * i + 1] };
        const el = drawn.get(id);
        if (el && !el.grabbed()) el.position({ x: p.x * stretch, y: p.y });
        store.set(id, p);
      });
    });
    // Hidden, it fits now (the home page's sky glides to this camera) and once more when shown,
    // when the map has its real size and panels.
    if (fitWhenSettled) { fitWhenSettled = false; arranging = false; placesFinal = true; if (!untrack(() => shown)) fitWhenShown = true; if (followScreen) fitView(); sizesSoon(); }
    if (restPending) {
      restPending = false; placesFinal = true;
      // Hidden (the change was made on another page), the view fits when the map is shown again.
      if (fitOnRest) { fitOnRest = false; if (!untrack(() => shown)) fitWhenShown = true; else if (followScreen && !app.ui.threeD) fitView(true); }
    }
  }

  function receive(ev: MessageEvent<LayoutReply>) {
    if (ev.data.run !== run) return;
    latest = ev.data.xy;
    if (ev.data.settled) fitWhenSettled = true;
    if (ev.data.ended) restPending = true;
    if (untrack(() => shown)) frame ||= requestAnimationFrame(draw);
    // Hidden, a layout that came to rest is drawn once at idle, so the map is shown as it rests.
    else if (ev.data.settled || ev.data.ended) settleHidden();
  }
  // A map made while another page is open takes its settled places and camera once, when the
  // browser is idle. The home page's sky then glides to the places the map really opens with, and
  // the map, shown, starts exactly there (before, it kept its first places and moved on showing).
  let hiddenIdle = 0;
  const whenIdle = (f: () => void) => (window.requestIdleCallback ? window.requestIdleCallback(f, { timeout: 1500 }) : window.setTimeout(f, 200));
  const cancelIdle = (h: number) => (window.cancelIdleCallback ? window.cancelIdleCallback(h) : clearTimeout(h));
  function settleHidden() {
    cancelIdle(hiddenIdle);
    hiddenIdle = whenIdle(() => { hiddenIdle = 0; if (!untrack(() => shown) && latest) draw(); });
  }
  // The map stays made while another page is open (App.svelte). Hidden, it draws nothing: the
  // worker's positions are kept, and the newest are drawn once when the map is shown again.
  const shown = $derived(app.view === "explore");

  // Bursts of light (mapLight.ts). Entering the map lights every named relation for a moment;
  // selecting a topic or an episode lights its own links, replacing the burst before; letting go
  // ends it. Each selection is a new object, so choosing the same topic again lights it again.
  // Coming in with something selected lights that, the more telling of the two.
  let wasShown = false;
  $effect(() => {
    const on = shown, sel = app.selection, lit = lights;
    const id = sel?.kind === "entity" || sel?.kind === "episode" ? sel.id : null;
    if (!lit) return;
    untrack(() => {
      const entered = on && !wasShown;
      wasShown = on;
      if (!on) lit.calm();
      else if (id) lit.flash(id);
      else if (entered) lit.flash(null);
      else lit.calm();
    });
  });
  // The layers pause in 3D, while the layout settles and away from the map, and run again after.
  $effect(() => { void [app.ui.threeD, arranging, shown, app.focus]; untrack(() => lights?.wake()); });
  $effect(() => { if (shown && latest) frame ||= requestAnimationFrame(draw); });
  // The filter panel takes the left of the map: when it has slid open or closed (the pills glide
  // with it), a view that follows the picture glides into the free part again. The details panel
  // moves nothing: the picture is laid out for it (plannedZoom).
  $effect(() => {
    const el = chrome;
    if (!el) return;
    const done = (ev: TransitionEvent) => {
      if (ev.target !== el || ev.propertyName !== "left") return;
      if (followScreen && untrack(() => shown && !app.ui.threeD && !timeOn)) fitView(true);
    };
    el.addEventListener("transitionend", done);
    return () => el.removeEventListener("transitionend", done);
  });
  // Cytoscape keeps the size it last measured, and a map shown again may have another: it measures
  // again, and its resize event fits the view to the whole picture (create, "resize").
  $effect(() => { if (shown && fitWhenShown) { fitWhenShown = false; requestAnimationFrame(() => { if (!untrack(() => app.ui.threeD)) cy?.resize(); }); } });

  function stopForces() {
    run++;
    post({ type: "stop" });
  }

  // Room for hubs (forces.ts) on the whole map, and at half strength in an exploration, where the
  // full push cost up to a fifth of the names (ARCHITECTURE.md, "Layout"). Longer links around busy
  // items (hubRoom) only on the whole map: in an exploration they added crossings (layout-eval, HUBS=1).
  const forceSettings = (): Forces => ({ ...$state.snapshot(app.graph), aspect: cy && cy.height() ? cy.width() / cy.height() : 1,
    hubCharge: (app.graph.hubCharge ?? 0) * (app.mode === "full" ? 1 : EXPLORATION_HUB),
    hubRoom: app.mode === "full" ? app.graph.hubRoom ?? 0 : 0 });

  /**
   * The zoom the picture will be seen at, as the room nodes need depends on it: their size is
   * fixed on screen, so at a low zoom they take up more of the graph. With the line of episodes it
   * is known. Without it, it is estimated from how long a line these items would need.
   */
  function plannedZoom(s: GraphSpec, mode: "full" | "focused"): number {
    const width = cy!.width();
    // Laid out for the details panel being open, so that opening it moves nothing.
    const usable = untrack(() => app.ui.panelOpen) || width < 2 * PANEL_WIDTH ? width : width - PANEL_WIDTH;
    const length = untrack(() => timeOn) ? untrack(() => lineLength) : 215 * Math.sqrt(Math.max(1, s.nodes.length));
    laidOutForZoom = (usable - 2 * AXIS_MARGIN) / length;
    return mode === "focused" && !untrack(() => timeOn) ? Math.min(1, laidOutForZoom) : laidOutForZoom;
  }

  /** The room a node must have for itself, in graph units, when seen at this zoom. */
  function roomFor(n: GraphSpec["nodes"][number], g: Forces, mode: "full" | "focused", zoom: number) {
    const size = n.episode ? marks.size * g.nodeSize : screenDiameter(n.passages, g.nodeSize, n.lead, zoom);
    return (size / 2 + NODE_ROOM[mode] * (g.gap / 12)) / zoom;
  }

  const simLinks = (s: GraphSpec, time: boolean): SimLink[] =>
    s.edges.map((e) => ({ id: e.id, source: e.source, target: e.target, weak: time && e.kind === "mentioned_in" }));

  /** Lays out the current elements with the force simulation (full and focused modes). */
  function startForces(s: GraphSpec) {
    worker ??= Object.assign(new Worker(new URL("../lib/layout.worker.ts", import.meta.url), { type: "module" }), { onmessage: receive });
    run++;
    const g = untrack(forceSettings);
    const mode = untrack(() => app.mode), first = untrack(() => root);
    // Each mode has its own length of the line, so a change of mode needs a new fit.
    if (mode !== laidOutMode) { laidOutMode = mode; followScreen = true; stretch = 1; }
    const time = untrack(() => timeOn), hub = untrack(() => !!only);
    const layout = untrack(() => layoutKey);
    if (laidOutWith !== layout) { positions.full.clear(); positions.focused.clear(); laidOutWith = layout; followScreen = true; stretch = 1; }
    const planned = plannedZoom(s, mode);
    const nodes: SimNode[] = s.nodes.map((n) => { const r = roomFor(n, g, mode, planned); return { id: n.id, r, keep: r, tx: n.tx }; });
    // A change that leaves items out (a filter, a type, a lower level) is laid out afresh: the rest,
    // kept at their old places, stood spread over room meant for many more, far apart, with the old
    // crowding still in them, and spreading from there did not undo it (tried 2026-12-05). Only
    // added items (an exploration growing, a selection) keep the picture and spread it again.
    // Not on the line of episodes, where every item has its place by date anyway.
    const ids = new Set(nodes.map((n) => n.id));
    if (!time && [...laidOut[mode]].some((id) => !ids.has(id))) { positions[mode].clear(); followScreen = true; stretch = 1; }
    laidOut[mode] = ids;
    const links = simLinks(s, time);
    let fresh: boolean;
    if (mode === "focused") {
      if (first !== laidOutRoot) { positions.focused.clear(); laidOutRoot = first; followScreen = true; stretch = 1; }
      const known = new Set(nodes.filter((n) => positions.focused.has(n.id)).map((n) => n.id));
      fresh = seed(nodes, links, positions.focused, g.linkDistance) === 1;
      // In an exploration, items already placed move on from where they are (RESPREAD_HEAT), so a
      // growing picture keeps its busy items apart; pinned, they had piled up in the middle
      // (ARCHITECTURE.md, "Layout"). On the line of episodes they stay put.
      for (const n of nodes) {
        if (known.has(n.id) && time) { n.fx = n.x; n.fy = n.y; }
        else if (fresh && !time && n.id === first) { n.x = n.fx = 0; n.y = n.fy = 0; }
      }
      clearTimeout(fitTimer);
      // With the axis the view stays where it is: it already shows the whole line.
      // Not if the user has moved the view meanwhile: their camera wins (takeCamera).
      fitOnRest = !fresh && !time;
    } else {
      fresh = seed(nodes, links, positions.full) > 0.5;
      fitOnRest = !fresh && !time;
      // Selecting something can add a few topics to the map. Those already there stay put.
      if (!fresh && time) for (const n of nodes) if (positions.full.has(n.id)) { n.fx = n.x; n.fy = n.y; }
    }
    if (time) placeAlongTheLine(s, nodes, mode, g);
    if (time && followScreen) fitView();
    // New elements are added at the origin. They wait at their starting place, not in one pile,
    // until the worker's first answer.
    cy!.batch(() => { for (const n of nodes) drawn.get(n.id)?.position({ x: n.x! * stretch, y: n.y! }); });
    order = nodes.map((n) => n.id);
    // A fresh layout is worked out before anything is shown, so nodes don't fly in from a spiral.
    // A large graph is also settled first: redrawing thousands of links on every step is slow.
    // On the line of episodes it is always settled first: new items appear at their place at once,
    // and there is no moment in which they lie on top of others.
    const settleFirst = fresh || time || reducedMotion() || links.length > LARGE;
    arranging = (fresh || links.length > LARGE) && settleFirst && nodes.length > 150;
    placesFinal = false;
    if (settleFirst) fitOnRest = false;
    post({ type: "start", run, nodes, links, settings: g, settle: settleFirst, heat: RESPREAD_HEAT });
  }

  /**
   * The picture when the episodes are on: they stand on a line through the middle, from one end of
   * the screen to the other, with items of all types above and below. The view zooms so the
   * line fills the width, so the height available in graph units follows from that.
   */
  function placeAlongTheLine(s: GraphSpec, nodes: SimNode[], mode: "full" | "focused", g: Forces) {
    const length = untrack(() => lineLength), alone = untrack(() => !!only);
    // The room around the line is worked out once per layout. Opening the details makes the graph
    // narrower, and items added after that must not push the others to new places.
    const store = positions[mode];
    const zoom = store.size && placedAt[mode] ? placedAt[mode]! : (placedAt[mode] = (cy!.width() - 2 * AXIS_MARGIN) / length);
    const half = Math.max(240, (cy!.height() - AXIS_HEIGHT - 2 * HEIGHT_MARGIN) / zoom / 2);
    const byId = new Map(s.nodes.map((n) => [n.id, n]));
    const episodes = nodes.filter((n) => byId.get(n.id)!.episode).sort((a, b) => (a.tx ?? 0) - (b.tx ?? 0));
    const fewer = Math.min(zoom, untrack(() => laidOutForZoom));
    const before = marks.size;
    marks = episodeMarks(episodes.length, length * fewer, g.nodeSize);
    if (marks.size !== before) cy!.style().update();
    const band = (marks.rows - 1) * marks.rowGap;
    const room = (LINE_ROOM + band / 2 + marks.size) / zoom;
    episodes.forEach((n, i) => {
      if (n.tx !== undefined) n.x = n.fx = n.tx;
      // First row to last row in turn, around the middle. The first of two is the lower one.
      const row = marks.rows === 2 ? (i % 2 ? -0.5 : 0.5) : i % marks.rows - (marks.rows - 1) / 2;
      n.y = n.fy = alone && episodes.length === 1 ? 0 : (row * marks.rowGap) / zoom;
      n.r = n.keep = roomFor(byId.get(n.id)!, g, mode, fewer);
    });
    const items = nodes.filter((n) => !byId.get(n.id)!.episode);
    // If the items need more room than the screen has, the picture gets higher and can be panned.
    // The width stays: that is what the time axis is fitted to.
    // Circles fill an area only so far, hence the margin.
    const high = Math.max(half, (items.reduce((sum, n) => sum + (2 * n.keep!) ** 2, 0) * ROOM_MARGIN[mode]) / (2 * length) + room);
    for (const side of [-1, 1]) {
      const here = items.filter((n) => sideOf(n.id) === side)
        .sort((a, b) => (a.tx ?? 0) - (b.tx ?? 0) || spot(a.id) - spot(b.id));
      here.forEach((n, i) => {
        // Items are spread evenly over the width, in order of when they are discussed, with their
        // date still counting for part of it. Most averages fall in the middle of the run, so by
        // date alone they would all gather there. Heights follow the golden ratio, which fills
        // the height evenly without any pattern of rows.
        const even = -length / 2 + ((i + 0.5) / here.length) * length;
        n.tx = n.tx === undefined || alone ? even : EVEN_SHARE * even + (1 - EVEN_SHARE) * n.tx;
        n.ty = side * (room + ((i * 0.618034) % 1) * (high - room));
        n.box = [-length / 2, length / 2, side < 0 ? -high : room, side < 0 ? -room : high];
        if (!store.has(n.id)) { n.x = n.tx; n.y = n.ty; }
      });
    }
  }

  /** The zoom at which the line of episodes fills the width, if there is a line. */
  function lineZoom(): number | null {
    return cy && timeOn && lineLength > 0 ? (cy.width() - 2 * AXIS_MARGIN) / lineLength : null;
  }
  const atFullWidth = () => { const z = untrack(lineZoom); return z !== null && cy!.zoom() <= z * 1.001; };

  /** How far the view can zoom out: to full width, and further only if the graph is taller than
   * the screen, until all of it fits. Going further would show nothing new. */
  function zoomFloor(): number {
    const fit = lineZoom();
    if (fit === null || !cy) return MIN_ZOOM;
    const box = cy.nodes().boundingBox({ includeLabels: false });
    const room = cy.height() - AXIS_HEIGHT;
    return box.h * fit <= room ? fit : Math.min(fit, (room / box.h) * 0.95);
  }

  /** Where the view can pan to sideways at this zoom, so that the line always spans the screen. */
  function keepLineOnScreen(zoom: number, x: number): number {
    const w = cy!.width(), half = (untrack(() => lineLength) * zoom * stretch) / 2;
    return Math.min(AXIS_MARGIN + half, Math.max(w - AXIS_MARGIN - half, x));
  }

  /** Below full width the x positions spread by exactly as much as the zoom went down. */
  function setStretch(next: number) {
    if (next === stretch) return;
    const ratio = next / stretch;
    stretch = next;
    cy!.batch(() => { for (const el of drawn.values()) el.position("x", el.position("x") * ratio); });
  }

  /** One step of zooming, around a point on the screen. */
  function zoomTo(level: number, at: { x: number; y: number }) {
    if (!cy) return;
    const fit = untrack(lineZoom);
    if (fit === null) { cy.zoom({ level, renderedPosition: at }); return; }
    const old = cy.zoom(), pan = cy.pan();
    let y = at.y - ((at.y - pan.y) / old) * level;
    const x = at.x - ((at.x - pan.x) / old) * level;
    setStretch(level < fit ? fit / level : 1);
    if (level <= fit) {
      // At or below full width the graph is kept in view: centred on the line while its height
      // fits on the screen, and inside its height when it does not.
      const box = cy.nodes().boundingBox({ includeLabels: false });
      const room = cy.height() - AXIS_HEIGHT, high = box.h * level;
      y = high <= room ? room / 2 - ((box.y1 + box.y2) / 2) * level : Math.min(HEIGHT_MARGIN - box.y1 * level, Math.max(room - HEIGHT_MARGIN - box.y2 * level, y));
      followScreen = true;
    }
    cy.viewport({ zoom: level, pan: { x: level < fit ? cy.width() / 2 : keepLineOnScreen(level, x), y } });
  }

  /**
   * The camera that shows the whole picture in the free part of the map: below the row of pills and
   * between the side panels, which lie over the map on the full-window page. A plain fit used the
   * whole window, so items at the top stood under the pills. Never closer than FIT_MAX_ZOOM.
   */
  function freeFit(padding: number): { zoom: number; pan: { x: number; y: number } } | null {
    if (!cy || cy.elements().empty()) return null;
    const w = cy.width(), h = cy.height(), box = container.getBoundingClientRect();
    let top = 0, left = 0, right = 0;
    // Only where the pills float over the map (not on a phone, where they stand above it).
    const c = chrome?.getBoundingClientRect();
    if (c && c.width > 0 && getComputedStyle(chrome!).position === "absolute") {
      top = Math.max(0, c.bottom - box.top);
      left = Math.max(0, c.left - box.left - 12);
      right = Math.max(0, box.right - c.right - 12);
    }
    const bb = cy.elements().boundingBox();
    const fw = Math.max(1, w - left - right - 2 * padding), fh = Math.max(1, h - top - 2 * padding);
    const zoom = Math.max(cy.minZoom(), Math.min(FIT_MAX_ZOOM, fw / Math.max(1, bb.w), fh / Math.max(1, bb.h)));
    const mid = { x: bb.x1 + bb.w / 2, y: bb.y1 + bb.h / 2 };
    return { zoom, pan: { x: left + (w - left - right) / 2 - zoom * mid.x, y: top + (h - top) / 2 - zoom * mid.y } };
  }

  /** The whole line of episodes across the width with the line itself in the middle, or everything. */
  function fitView(animate = false) {
    if (!cy) return;
    const length = untrack(() => lineLength), line = untrack(() => timeOn) && length > 0;
    if (!line) {
      setStretch(1);
      // Asked for by the fit button, the view glides there, on the curve the rest of the app uses.
      const view = freeFit(40);
      if (!view) return;
      if (animate && !reducedMotion()) { glide?.stop(); cy.stop(true).animate(view, { duration: DURATION.slow, easing: "ease-out-cubic" }); }
      else cy.viewport(view);
      return;
    }
    // A view zoomed out past full width stays as far out when the screen changes.
    const zoom = (cy.width() - 2 * AXIS_MARGIN) / length / stretch;
    const pan = { x: cy.width() / 2, y: (cy.height() - AXIS_HEIGHT) / 2 };
    if (animate && !reducedMotion()) { glide?.stop(); cy.stop(true).animate({ zoom, pan }, { duration: DURATION.slow, easing: "ease-out-cubic" }); }
    else cy.viewport({ zoom, pan });
    // Sizes depend on the zoom. A view set before the graph is first drawn must not keep the first ones.
    sizesSoon();
  }

  /** On a narrower screen than the layout was made for, nodes that now touch move apart. */
  let roomTimer = 0;
  let laidOutForZoom = Infinity;
  function makeRoom() {
    const zoom = untrack(lineZoom);
    if (zoom === null || zoom >= laidOutForZoom * 0.99) return;
    laidOutForZoom = zoom;
    const g = untrack(forceSettings), mode = untrack(() => app.mode);
    post({ type: "room", run, keep: Object.fromEntries(untrack(() => spec).nodes.map((n) => [n.id, roomFor(n, g, mode, zoom)])) });
  }

  /** Brings the selected item's neighbourhood forward, so one item can be looked at in a full map. */
  // Pointing at a topic in the details lights it and its links on the map, as hovering it would.
  $effect(() => {
    const id = app.pointed;
    if (!cy) return;
    const el = id ? cy.getElementById(id) : null;
    if (!el?.length) { untrack(showSelection); return; }
    cy.batch(() => {
      const near = el.closedNeighborhood();
      cy!.elements().removeClass("dim near hover pointed");
      cy!.elements().not(near).addClass("dim");
      near.nodes().addClass("hover");
      el.addClass("pointed");
      light(el.connectedEdges());
    });
  });

  function showSelection() {
    if (!cy) return;
    const sel = untrack(() => app.selection);
    const id = sel?.kind === "entity" ? sel.id : sel?.kind === "episode" ? sel.id : null;
    const el = id ? cy.getElementById(id) : null;
    cy.batch(() => {
      cy!.elements().removeClass("dim near hover pointed");
      // Two topics together: the two, what is linked to both, and those links stand out.
      if (sel?.kind === "pair") {
        const [a, b] = [cy!.getElementById(sel.a), cy!.getElementById(sel.b)];
        if (!a.length || !b.length) return;
        const common = a.neighborhood("node").intersection(b.neighborhood("node")).filter((n) => !n.data("episode"));
        const nodes = common.union(a).union(b);
        const edges = nodes.edgesWith(nodes).intersection(a.connectedEdges().union(b.connectedEdges()));
        cy!.elements().not(nodes.union(edges)).addClass("dim");
        nodes.addClass("near");
        light(edges);
        return;
      }
      if (!el?.length) return;
      const around = el.closedNeighborhood();
      cy!.elements().not(around).addClass("dim");
      around.nodes().addClass("near");
      light(el.connectedEdges());
    });
    labelsSoon();
  }

  /** A connection reads left to right in one row, so the link labels stay level and clear of the nodes. */
  function pathLayout() {
    stopForces();
    const step = new Map(app.path!.nodes.map((id, i) => [id, { x: i * 280, y: 0 }]));
    cy!.layout({ name: "preset", positions: (n: cytoscape.NodeSingular) => step.get(n.id()) ?? { x: 0, y: 0 }, fit: true, padding: 80 } as cytoscape.LayoutOptions).run();
    capZoom();
    if (cy!.zoom() > 1.3) cy!.zoom({ level: 1.3, renderedPosition: { x: cy!.width() / 2, y: cy!.height() / 2 } });
    // The chain is placed at once: its places are final (mapPlaces).
    latest = null;
    placesFinal = true;
  }

  // Fitting a handful of items would blow them up to fill the screen. Past this zoom the
  // view stays centred instead.
  const FIT_MAX_ZOOM = 1.3;
  function capZoom() {
    if (cy && cy.zoom() > FIT_MAX_ZOOM) cy.zoom({ level: FIT_MAX_ZOOM, renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  }

  /** The clicked item glides to the middle of the free part of the map, beside the details. The
   *  zoom stays, so what was around it stays in sight. */
  function glideTo(node: cytoscape.NodeSingular) {
    if (!cy || reducedMotion() || app.path) return;
    const room = container.closest(".immersive") && window.innerWidth > 760 ? 392 : 0;
    const p = node.renderedPosition();
    cy.stop(true).animate({ panBy: { x: (cy.width() - room) / 2 - p.x, y: cy.height() / 2 + 30 - p.y } }, { duration: 650, easing: "ease-in-out-cubic" });
  }

  /**
   * The user takes the camera: a gesture stops any camera movement the app started (gliding to a
   * selected node, fitting the picture) and any fit still waiting, so the view never fights the hand.
   */
  function takeCamera() {
    if (!cy) return;
    clearTimeout(fitTimer);
    cy.stop(true, false);
  }

  function create(): cytoscape.Core {
    const core = cytoscape({ container, style: stylesheet(), minZoom: MIN_ZOOM / 20, maxZoom: 4 });
    glide = zoomGlide(() => core.zoom(), zoomTo, () => [untrack(zoomFloor), core.maxZoom()], reducedMotion);
    viewport = { zoom: core.zoom(), pan: core.pan().x, width: core.width() };
    // Hover dims everything else, done in one batch so the graph is restyled once.
    core.on("tap", "node", (ev) => {
      menu = null;
      if (ev.target.data("episode")) app.selectEpisode(ev.target.id());
      else app.selectEntity(ev.target.id());
      glideTo(ev.target);
    });
    core.on("viewport resize", () => {
      viewportFrame ||= requestAnimationFrame(() => {
        viewportFrame = 0;
        viewport = { zoom: core.zoom() * stretch, pan: core.pan().x, width: core.width() };
      });
      if (followsZoom()) { moving = true; applyZoomToSizes(); moving = false; }
      sizesSoon();
      labelsSoon();
    });
    core.on("tap", (ev) => {
      if (ev.target !== core) return;
      menu = null;
      // A click on empty space lets go of what is selected. A connection stays until it is cleared.
      if (!app.path || app.selection?.kind !== "path") app.closePanel();
    });
    // A press on the empty canvas starts a drag of the view.
    core.on("tapstart", (ev) => { if (ev.target === core) { glide?.stop(); takeCamera(); } });
    core.on("dragpan pinchzoom", () => {
      // The line never leaves the screen's width, so at full width only up and down can move.
      if (untrack(lineZoom) === null) { followScreen = false; return; }
      core.pan({ x: keepLineOnScreen(core.zoom(), core.pan().x), y: core.pan().y });
      if (!atFullWidth()) followScreen = false;
    });
    core.on("resize", () => {
      if (followScreen) fitView();
      clearTimeout(roomTimer);
      roomTimer = window.setTimeout(makeRoom, 200);
    });
    core.on("dbltap", "node", (ev) => app.moreOf(ev.target.id()));
    core.on("cxttap", "node", (ev) => {
      const p = ev.target.renderedPosition();
      menu = { id: ev.target.id(), x: p.x, y: p.y };
    });
    core.on("tap", "edge", (ev) => {
      const edge = app.allLinks.find((e) => e.id === ev.target.id());
      if (edge) return app.selectEdge(edge);
      const link = app.links.find((l) => l.id === ev.target.id());
      if (link) app.selectMention(link);
    });
    core.on("mouseover", "edge", (ev) => ev.target.addClass("hover"));
    core.on("mouseout", "edge", (ev) => ev.target.removeClass("hover"));
    core.on("mouseover", "node", (ev) => glide?.active() ? undefined : core.batch(() => {
      const near = ev.target.closedNeighborhood();
      core.elements().removeClass("dim");
      core.elements().not(near).addClass("dim");
      near.nodes().addClass("hover");
      ev.target.addClass("pointed");
      light(ev.target.connectedEdges());
    }));
    core.on("mouseout", "node", () => glide?.active() ? undefined : showSelection());
    // Dragging pins a node and the rest of the graph follows, like in Obsidian.
    // Only a real drag sets things moving. A plain click to select an item must leave the graph still.
    let dragging = false;
    core.on("grab", "node", () => { dragging = false; });
    core.on("drag", "node", (ev) => {
      if (app.path) return;
      const p = ev.target.position();
      post({ type: "pin", run, id: ev.target.id(), x: p.x / stretch, y: p.y, heat: !dragging && !reducedMotion() });
      dragging = true;
    });
    core.on("free", "node", (ev) => {
      if (app.path || !dragging) return;
      // In an exploration a dragged item stays where it was put.
      post({ type: "release", run, id: ev.target.id(), keep: app.mode === "focused" });
    });
    return core;
  }

  // Only rebuild when the set of drawn elements changes. Otherwise just restyle, so the
  // layout stays put while clicking around.
  $effect(() => {
    const s = spec;
    if (!container) return;
    if (!cy) {
      cy = create();
      lights = startLight(cy, glowLayer, lightLayer, () => untrack(() => app.focus), () => untrack(() => app.ui.threeD || arranging || !shown));
    }
    const nodes = `${app.mode}|${app.path ? "path" : ""}|${layoutKey}|${s.nodes.map((n) => n.id).join()}`;
    const edges = s.edges.map((e) => e.id).join();
    // Only the links of one item changed: nothing else moves or is rebuilt.
    if (nodes === nodesKey && edges !== edgesKey && !untrack(() => app.path)) {
      edgesKey = edges;
      const wanted = new Set(s.edges.map((e) => e.id));
      cy.batch(() => {
        cy!.edges().filter((e) => !wanted.has(e.id())).remove();
        const have = new Set(cy!.edges().map((e) => e.id()));
        cy!.add(elements({ nodes: [], edges: s.edges.filter((e) => !have.has(e.id)) }));
      });
      const t = untrack(() => timeOn);
      placesFinal = false;
      const settleLinks = t || reducedMotion() || s.edges.length > LARGE;
      fitOnRest = !settleLinks && !t;
      post({ type: "links", run, links: simLinks(s, t), settings: untrack(forceSettings), settle: settleLinks, heat: RESPREAD_HEAT });
      untrack(showSelection);
      return;
    }
    if (nodes !== nodesKey || edges !== edgesKey) {
      nodesKey = nodes;
      edgesKey = edges;
      syncElements(s);
      drawn = new Map(cy.nodes().map((n) => [n.id(), n]));
      // Internal renderer flag: cytoscape reads it on every frame, so it can follow the graph size.
      (cy as unknown as { renderer(): { textureOnViewport: boolean } }).renderer().textureOnViewport = s.edges.length > LARGE;
      if (untrack(() => app.path)) pathLayout();
      else startForces(s);
      // Episodes mark the time axis, so they stay at their date.
      if (untrack(() => timeOn)) cy.nodes("[?episode]").ungrabify();
      untrack(showSelection);
      return;
    }
    cy.batch(() => {
      for (const n of s.nodes) cy!.getElementById(n.id).toggleClass("focus", n.focus);
      for (const e of s.edges) cy!.getElementById(e.id).toggleClass("lab", e.showLabel);
    });
    void app.selection;
    untrack(showSelection);
    const focused = app.focus ? cy.getElementById(app.focus) : null;
    // Bring a selected item into view only when it is off screen.
    const box = focused?.renderedBoundingBox();
    if (focused?.length && box && (box.x2 < 0 || box.y2 < 0 || box.x1 > cy.width() || box.y1 > cy.height()))
      cy.animate({ center: { eles: focused } }, { duration: 300 });
  });

  // Force sliders work live: the running simulation gets the new forces and heats up again. Not
  // on the first run, when nothing has changed: that would set a finished layout moving again.
  let forcesSeen = false;
  $effect(() => {
    void [app.graph.center, app.graph.repel, app.graph.linkForce, app.graph.linkDistance, app.graph.gap, app.graph.nodeSize, app.graph.hubCharge];
    if (!forcesSeen) { forcesSeen = true; return; }
    untrack(() => {
      const g = forceSettings();
      if (app.path) return;
      const radii = Object.fromEntries(spec.nodes.map((n) => [n.id, roomFor(n, g, app.mode, plannedZoom(spec, app.mode))]));
      post({ type: "forces", run, settings: g, radii, settle: reducedMotion() });
    });
  });

  // Display settings and theme changes only restyle.
  $effect(() => {
    void $state.snapshot(app.graph);
    cy?.style(stylesheet());
  });

  // The wheel is handled here and not by Cytoscape, so a mouse and a trackpad zoom alike (zoom.ts).
  // Listening one level above the canvas and before it means Cytoscape never gets these events.
  $effect(() => {
    const onWheel = (ev: WheelEvent) => {
      if (!cy || !container.contains(ev.target as Node)) return;
      ev.preventDefault();
      ev.stopPropagation();
      takeCamera();
      followScreen = false;
      const box = container.getBoundingClientRect();
      glide?.wheel(ev, { x: ev.clientX - box.left, y: ev.clientY - box.top });
    };
    stage.addEventListener("wheel", onWheel, { capture: true, passive: false });
    return () => { stage.removeEventListener("wheel", onWheel, { capture: true }); glide?.stop(); };
  });

  // Follow theme changes made by the OS or the in-app toggle, and size changes of the canvas.
  $effect(() => {
    const restyle = () => cy?.style(stylesheet());
    const media = matchMedia("(prefers-color-scheme: dark)");
    media.addEventListener("change", restyle);
    const observer = new MutationObserver(restyle);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const resize = new ResizeObserver(() => cy?.resize());
    resize.observe(container);
    return () => { media.removeEventListener("change", restyle); observer.disconnect(); resize.disconnect(); };
  });

  // The home page's sky asks where the topics stand, so they can glide there (lib/sky.svelte.ts).
  // Only a settled map has places to offer; while it is still arranging, the sky comes forward as a
  // whole instead of gliding to places that are about to change.
  mapPlaces.get = () => {
    if (!cy || app.ui.threeD || !container || !placesFinal || latest) return null;
    const box = container.getBoundingClientRect(), out = new Map<string, { x: number; y: number; r: number }>();
    cy.nodes().forEach((n) => { if (n.visible()) { const p = n.renderedPosition(); out.set(n.id(), { x: box.left + p.x, y: box.top + p.y, r: sizeOnScreen(n) / 2 }); } });
    return out;
  };
  // And which links it draws now, so the passage (Genesis.svelte) shows the picture it lands on: an
  // exploration, a connection, a period, not always the whole map.
  // The same choice as buildGraph (graph.ts): a chain's own links, an exploration's, or the map's.
  mapPlaces.links = () => untrack(() => {
    const ids = new Set(spec.nodes.map((n) => n.id));
    const chosen = app.path ? app.path.edges : exploring && app.scene ? app.scene.edges : app.mapEdges;
    return chosen.filter((e) => ids.has(e.source) && ids.has(e.target));
  });
  onDestroy(() => { mapPlaces.get = null; mapPlaces.links = null; });
  onDestroy(() => { clearTimeout(sizeTimer); clearTimeout(labelTimer); clearTimeout(roomTimer); worker?.terminate(); cancelAnimationFrame(frame); cancelAnimationFrame(viewportFrame); clearTimeout(fitTimer); cancelIdle(hiddenIdle); lights?.stop(); lights = null; cy?.destroy(); });

  /** Closes the node menu, then runs its action on the item it was opened for. */
  function fromMenu(action: (id: string) => void) {
    const id = menu!.id;
    menu = null;
    action(id);
  }

  const label = (id: string) => app.idx!.entity.get(id)?.label ?? app.idx!.episode.get(id)?.code ?? id;
  const pairLabel = (a: string, b: string) => `${label(a)} and ${label(b)}`;
  const isEpisode = (id: string) => app.idx!.episode.has(id);
  // The steps that change what is in the picture. A slider is undone with Undo but needs no place in the line.
  const trail = $derived(app.steps.filter((s) => s.kind !== "share"));
  const STEP_WORDS = { start: "", share: "", add: "added", hide: "hid", together: "shared by" } as const;
  const onlyCodes = $derived(only ? [...only].map((id) => app.idx!.episode.get(id)?.code ?? id).sort() : []);
  const DETAILS = [["main", `Most discussed`, DETAIL_SIZE.main], ["more", "More", DETAIL_SIZE.more], ["all", "All", null]] as const;
  // The map only has a choice to make when there are more topics than the smallest picture holds.
  const canChoose = $derived(!only && !livedActive(app.filters!) && app.topicCount > DETAIL_SIZE.main);

  const zoomBy = (factor: number) => {
    if (!cy) return;
    const level = Math.max(zoomFloor(), Math.min(cy.maxZoom(), cy.zoom() * factor));
    if (level > (lineZoom() ?? Infinity) * 1.001 || lineZoom() === null) followScreen = false;
    // The buttons glide like the wheel, so a click is a movement and not a jump.
    if (glide) glide.by(factor, { x: cy.width() / 2, y: cy.height() / 2 });
    else zoomTo(level, { x: cy.width() / 2, y: cy.height() / 2 });
  };
</script>

<div class="canvas card">
  <!-- The map's controls flow as pills from the top left: what is being looked at (with the way to a
       connection), the legend, and the selection. They wrap instead of stacking in fixed rows, and
       keep clear of the filters at the left and the details at the right. -->
  <div class="chrome" bind:this={chrome}>
  <div class="toolbar">
      <nav class="scope" aria-label="What the map shows">
        <BackToResults />
        {#if app.path || app.selection?.kind === "nopath"}
          <b>Connection</b>
          {#if app.path}<span class="crumbs"><span>{label(app.path.nodes[0])}</span><span>{label(app.path.nodes.at(-1)!)}</span></span>{/if}
          <button class="btn ghost" onclick={() => app.clearConnection()}>Clear</button>
        {:else if exploring}
          <button class="linkish crumb" onclick={() => app.wholeMap()} title="See the whole map. This exploration is kept.">Whole map</button>
          <ol class="crumbs">
            {#each trail as step, i (i)}
              {#if step.kind === "together"}
                <!-- The way back to the pair's list and slider after looking at something else. -->
                <li class:last={i === trail.length - 1}>{STEP_WORDS.together} <button class="linkish pairlink" onclick={() => app.selectPair(step.a, step.b)}>{pairLabel(step.a, step.b)}</button></li>
              {:else}
                <li class:last={i === trail.length - 1}>{STEP_WORDS[step.kind]}{STEP_WORDS[step.kind] ? " " : ""}<b>{label(step.id)}</b></li>
              {/if}
            {/each}
          </ol>
          <button class="btn ghost" disabled={app.steps.length < 2} onclick={() => app.back()} title="Undo the last step">Undo</button>
          <span class="add"><Search compact placeholder="Add a topic to this" onpick={(e) => app.addToScene(e.id)} /></span>
        {:else if only}
          <b>Only {onlyCodes.slice(0, 3).join(", ")}{onlyCodes.length > 3 ? ` and ${onlyCodes.length - 3} more` : ""}</b>
          <button class="btn ghost" onclick={() => app.showAllEpisodes()}>Show all episodes</button>
        {:else}
          <b>Whole map</b>
          {#if canChoose}
            <span class="seg" role="group" aria-label="How many topics to draw">
              {#each DETAILS as [id, name, size] (id)}
                <button aria-pressed={app.detail === id} title={size ? `The ${size} topics with most passages` : `All ${app.topicCount} topics`} onclick={() => (app.detail = id)}>{name}</button>
              {/each}
            </span>
          {/if}
          {#if app.steps.length}<button class="linkish" onclick={() => app.resumeExploration()}>Back to {label(app.steps[0].id)}</button>{/if}
        {/if}
        <span class="connect">
          <button class="btn ghost" aria-expanded={app.ui.connectOpen} title="Find a connection" onclick={() => (app.ui.connectOpen = !app.ui.connectOpen)}>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 15l6-6M7 11l-2 2a4 4 0 0 0 6 6l2-2M17 13l2-2a4 4 0 0 0-6-6l-2 2" /></svg><span class="long">Find a connection</span><span class="short">Connect</span>
          </button>
          {#if app.ui.connectOpen}<ConnectBox />{/if}
        </span>
      </nav>
    </div>
  {#if !app.path}<LegendRow spec={app.ui.threeD ? spec3D : spec} />{/if}
  <ActiveFilters pill />
  <SelectionBar />
  </div>
  <div class="stage" bind:this={stage}>
    <canvas class="light" bind:this={glowLayer} aria-hidden="true"></canvas>
    <canvas class="light over" bind:this={lightLayer} aria-hidden="true"></canvas>
    <div class="cy" class:arranging class:away={app.ui.threeD} bind:this={container} role="img" aria-label="Graph of {spec.nodes.length} topics and {spec.edges.length} connections"></div>
    {#if app.ui.threeD}
      {#await import("./Graph3D.svelte")}
        <p class="empty center">Loading the 3D view…</p>
      {:then three}
        <three.default spec={spec3D} />
      {:catch}
        <p class="empty center">The 3D view could not be started. It needs a browser with WebGL.</p>
      {/await}
    {/if}
    {#if arranging}
      <p class="empty center">Arranging {spec.nodes.length} topics…</p>
    {/if}
    {#if !spec.nodes.length}
      <div class="center nothing">
        <p class="empty">Nothing to draw with the current filters.</p>
        <button class="btn ghost" onclick={() => app.resetFilters()}>Reset the filters</button>
      </div>
    {/if}

    {#if timeOn && !app.ui.threeD}
      <PublicationAxis scale={app.publication!} {...viewport} />
    {/if}

    <!-- Full view gives the graph more room, not fewer ways to work with it: everything stays. -->

    {#if menu && !app.ui.threeD}
      <div class="menu card" role="menu" style:left="{menu.x}px" style:top="{menu.y}px">
        <strong>{label(menu.id)}</strong>
        {#if isEpisode(menu.id)}
          <button role="menuitem" onclick={() => fromMenu((id) => app.showOnly([id]))}>Show only this episode</button>
          <button role="menuitem" onclick={() => fromMenu((id) => app.pickEpisode(id))}>{app.picked.has(menu.id) ? "Remove from your choice" : "Pick to compare"}</button>
          <button role="menuitem" onclick={() => fromMenu((id) => app.readEpisode(id))}>Read the transcript</button>
          {#if only}<button role="menuitem" onclick={() => fromMenu(() => app.showAllEpisodes())}>Show all episodes</button>{/if}
        {:else}
          <button role="menuitem" onclick={() => fromMenu((id) => app.moreOf(id))}>Show more connections</button>
          {#if exploring && menu.id !== root}<button role="menuitem" onclick={() => fromMenu((id) => app.hide(id))}>Hide</button>{/if}
          <button role="menuitem" onclick={() => fromMenu((id) => app.openEntity(id))}>{exploring || app.path ? "Start a new exploration here" : "Explore from here"}</button>
          <button role="menuitem" onclick={() => fromMenu((id) => { app.connectFrom = id; app.ui.connectOpen = true; })}>Find a connection</button>
        {/if}
      </div>
    {/if}

    <!-- How the map is viewed, in the column every picture has at the bottom left (ViewControls). -->
    <ViewControls raised={timeOn && !app.ui.threeD} zoom={app.ui.threeD ? undefined : { zoomIn: () => zoomBy(1.25), zoomOut: () => zoomBy(0.8), home: () => { followScreen = true; setStretch(1); fitView(true); }, homeLabel: "Fit the graph to the screen" }}>
      <button class="dim" aria-pressed={!app.ui.threeD} onclick={() => (app.ui.threeD = false)} title="The flat graph">2D</button>
      <button class="dim" aria-pressed={app.ui.threeD} onclick={() => (app.ui.threeD = true)} disabled={!app.hasLifespans}
        title={app.hasLifespans ? `A space-time cube: height is when the ${typeStyle(app.idx!.site.lifespan_type!).plural} lived, the network spreads out sideways` : "This archive has no lifespans to show in 3D"}>3D</button>
    </ViewControls>
  </div>
</div>

<style>
  .canvas { display: flex; flex-direction: column; min-width: 0; min-height: 0; height: 100%; container-type: inline-size; }
  /* Full-window map (App.svelte): no frame, and the controls float over the picture as glass pills. */
  @media (min-width: 761px) {
    :global(.immersive) .canvas { position: relative; border: 0; border-radius: 0; background: none; }
    :global(.immersive) .stage { border-radius: 0; }
    /* The pills flow from the top left and wrap; they keep clear of both side panels and glide with them. */
    :global(.immersive) .chrome { position: absolute; z-index: 6; top: var(--chrome-top); left: calc(12px + var(--filter-room, 0px)); right: calc(12px + var(--panel-room, 0px));
      display: flex; flex-wrap: wrap; align-items: flex-start; gap: 8px; pointer-events: none;
      transition: left var(--slow) var(--ease), right var(--slow) var(--ease); }
    :global(.immersive) .toolbar { display: contents; }
    :global(.immersive) .chrome > :global(*), :global(.immersive) .toolbar > * { pointer-events: auto; }
    :global(.immersive) .toolbar > *, :global(.immersive) .chrome > :global(.legend), :global(.immersive) .chrome > :global(.active) { flex: 0 1 auto; min-width: 0; max-width: 100%; min-height: 40px; border: 1px solid var(--line); border-radius: 14px;
      background: var(--glass); backdrop-filter: blur(14px) saturate(1.2); -webkit-backdrop-filter: blur(14px) saturate(1.2); box-shadow: var(--shadow-s); }
    /* The scope comes first and lies above the rest, so the connection box it opens covers the legend. */
    :global(.immersive) .toolbar > * { position: relative; z-index: 2; padding: 4px 6px 4px 12px; animation: rise 0.5s var(--ease) 80ms both; }
    :global(.immersive) .chrome > :global(.legend) { padding: 4px 8px; animation: rise 0.5s var(--ease) 160ms both; }
    :global(.immersive) .chrome > :global(.legend .gap) { flex: none; width: 14px; }
    :global(.immersive) .chrome > :global(.active) { display: flex; align-items: center; padding: 4px 6px 4px 12px; animation: rise 0.5s var(--ease) 200ms both; }
    :global(.immersive) .chrome > :global(.pop) { position: relative; top: auto; left: auto; border-radius: 14px; }
    :global(.immersive) .toolbar :global(.seg) { background: none; padding: 0; gap: 2px; }
    :global(.immersive) .toolbar :global(.seg button) { border-radius: 10px; padding: 6px 10px; }
    :global(.immersive) .toolbar :global(.seg button[aria-pressed="true"]) { background: color-mix(in srgb, var(--ink) 9%, transparent); box-shadow: none; }
    :global(.immersive) .toolbar :global(.btn.ghost) { border-color: transparent; background: none; border-radius: 10px; }
    :global(.immersive) .toolbar :global(.btn.ghost:hover), :global(.immersive) .toolbar :global(.seg button:hover) { background: color-mix(in srgb, var(--ink) 7%, transparent); }
    :global(.immersive) .scope { flex-wrap: nowrap; }
    :global(.immersive) .scope .crumbs { flex: none; flex-wrap: nowrap; white-space: nowrap; }
    :global(.immersive) .scope .add { flex: 0 1 200px; min-width: 120px; }
    :global(.immersive) .chrome:global([data-tight]) .scope .add { flex: 0 0 130px; min-width: 0; }
    :global(.immersive) .chrome:global([data-tight]) .connect .long { display: none; }
    :global(.immersive) .chrome:global([data-tight]) .connect .short { display: inline; }
  }
  .toolbar { display: flex; flex-wrap: wrap; gap: 6px 14px; align-items: center; padding: 6px 8px 6px 12px; border-bottom: 1px solid var(--line); }
  .scope { flex: 1 1 320px; min-width: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 4px 10px; font-size: 13px; }
  /* The way to a connection ends the scope, behind a thin line; its box opens under it. */
  .connect { position: relative; display: inline-flex; align-items: center; padding-left: 8px; border-left: 1px solid var(--line); }
  .connect .short { display: none; }
  .connect :global(.box) { top: calc(100% + 10px); left: 0; right: auto; max-width: calc(100vw - 32px); }
  .scope > b { font-weight: 600; font-size: 14px; }
  .crumb { flex: none; font-size: 13px; }
  .crumbs { display: flex; flex-wrap: wrap; gap: 4px; margin: 0; padding: 0; list-style: none; min-width: 0; color: var(--ink-3); }
  .crumbs > * + *::before { content: "›"; margin-right: 4px; color: var(--ink-3); }
  .crumbs li b { font-weight: 500; color: var(--ink-2); }
  .crumbs li.last b { color: var(--ink); font-weight: 600; }
  .pairlink { font-size: 13px; font-weight: 600; color: var(--ink); }
  .add { flex: 0 1 230px; min-width: 140px; display: flex; }
  /* On a phone the controls sit above the map in the page's flow. */
  .chrome { display: contents; }
  @media (max-width: 760px) { .toolbar { padding: 4px 6px 4px 10px; } .scope { flex-basis: 100%; } .connect { border-left: 0; padding-left: 0; } }
  .menu { position: absolute; z-index: 8; display: flex; flex-direction: column; padding: 6px; min-width: 210px; box-shadow: var(--shadow);
    transform: translate(12px, 12px); }
  .menu strong { font-size: 12.5px; padding: 4px 8px 6px; color: var(--ink-3); font-weight: 600; }
  .menu button { border: 0; background: none; text-align: left; padding: 7px 8px; border-radius: 6px; cursor: pointer; color: inherit; font: inherit; font-size: 13px; }
  .menu button:hover { background: var(--surface-2); }
  /* The map lies on the same ground as the home page (--bg, as the 3D view), so the passage between
     them changes no colour and the map reads as the sky behind the home page, come closer. */
  .stage { position: relative; flex: 1; min-height: 0; border-radius: 0 0 var(--radius) var(--radius); background: var(--bg); }
  .light { position: absolute; inset: 0; width: 100%; height: 100%; z-index: 0; pointer-events: none; }
  .light.over { z-index: 2; }
  /* A new picture settles in: it fades in and grows slightly into place. */
  .cy { position: absolute; inset: 0; z-index: 1; transition: opacity 0.6s var(--ease), transform 0.9s var(--ease); }
  .cy.arranging { opacity: 0; transform: scale(0.97); }
  /* Kept alive under the 3D view, so switching back is instant and keeps the 2D layout. */
  .cy.away { visibility: hidden; }
  .center { position: absolute; inset: 0; z-index: 2; display: grid; place-items: center; text-align: center; padding: 24px; pointer-events: none; }
  .nothing { place-content: center; gap: 10px; }
  .nothing button { pointer-events: auto; }
  .nothing p { margin: 0; }
</style>
