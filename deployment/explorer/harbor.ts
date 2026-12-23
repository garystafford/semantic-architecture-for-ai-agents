// Connection settings for Zazuko's endpoint example. Workspace and graph layout are upstream.
import { createElement } from "react";
import { createRoot } from "react-dom/client";
import {
  Workspace,
  SparqlDataProvider,
  SparqlQueryMethod,
  SparqlGraphBuilder,
  OWLRDFSSettings,
  getContentFittingBox,
  applyLayout,
  removeOverlaps,
} from "../src/graph-explorer/index";
import {
  onPageLoad,
  tryLoadLayoutFromLocalStorage,
  saveLayoutToLocalStorage,
} from "./common";

const select = document.getElementById("named") as HTMLSelectElement;
const state = document.getElementById("state")!;
const ontology = "urn:hc16:ontology";
const control = "<https://example.org/esi/finance#controlsDirectly>";
const nameOf = (variable: string) => `CONCAT(
  IF(STRSTARTS(STR(${variable}), "https://spec.edmcouncil.org/fibo/"), "FIBO · ",
    IF(STR(${variable}) = "urn:hc16:securedBy", "hc16 · ", "")),
  REPLACE(REPLACE(STR(${variable}), "^urn:hc16:", ""), "^.*[/#]", ""))`;
const isControl = (name: string) => /:[a-f0-9]{64}$/.test(name);

// Most company resources have opaque URNs and no rdfs:label. Preserve the actual IRIs.
const settings = {
  ...OWLRDFSSettings,
  classTreeQuery: `SELECT ?class (COUNT(DISTINCT ?i) AS ?instcount) WHERE {
    ?i a ?class . FILTER(isIRI(?class))
  } GROUP BY ?class`,
  filterTypePattern: "?inst a ?class",
  linkTypesPattern: "?s ?link ?o FILTER(isIRI(?o))",
  fullTextSearch: {
    prefix: "",
    elementFirst: false,
    queryPattern: "",
    queryPatternPerWord:
      '{ { ?inst ?searchP ?searchO } UNION { ?searchS ?searchP ?inst } } FILTER(isIRI(?inst) && CONTAINS(LCASE(STR(?inst)),LCASE("${word}")))',
  },
  filterElementInfoPattern: `OPTIONAL { ?inst a ?t }
    BIND(COALESCE(?t, owl:Thing) AS ?class)
    BIND(${nameOf("?inst")} AS ?label)`,
  elementInfoQuery: `CONSTRUCT { ?inst a ?class ; rdfs:label ?label . ?inst ?propType ?propValue }
    WHERE {
      VALUES (?inst) {\${ids}}
      OPTIONAL { ?inst a ?class }
      BIND(${nameOf("?inst")} AS ?label)
      OPTIONAL { ?inst ?propType ?propValue FILTER(isLiteral(?propValue)) }
    }`,
};

function initialQuery(name: string) {
  // These return only triples present in the selected named graph.
  if (name === ontology)
    return `CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o }`;
  if (isControl(name))
    return `
    CONSTRUCT { ?s ${control} ?o } WHERE {
      { SELECT ?root WHERE { ?root ${control} ?child
          FILTER NOT EXISTS { ?parent ${control} ?root }
        } GROUP BY ?root ORDER BY DESC(COUNT(?child)) ?root LIMIT 1 }
      ?root ${control}* ?s . ?s ${control} ?o
    } ORDER BY DESC(?s = ?root) ?s ?o LIMIT 12`;
  if (name.startsWith("urn:hc16:reference:"))
    return `
    CONSTRUCT { ?s ?p ?o } WHERE { ?s ?p ?o } ORDER BY ?s LIMIT 8`;
  return `CONSTRUCT { ?s <urn:hc16:resolvedTo> ?o } WHERE {
    { SELECT ?o WHERE { ?s <urn:hc16:resolvedTo> ?o }
      GROUP BY ?o ORDER BY DESC(COUNT(?s)) ?o LIMIT 1 }
    ?s <urn:hc16:resolvedTo> ?o
  } ORDER BY ?s LIMIT 8`;
}

// Keep the shared ontology in front. Never union control snapshots across dates.
function setupPicker(graphs: string[], requested: string) {
  const browse = document.getElementById("browse") as HTMLButtonElement;
  const picker = document.getElementById("picker") as HTMLFormElement;
  const family = document.getElementById("family") as HTMLSelectElement;
  const partition = document.getElementById("partition") as HTMLSelectElement;
  const collator = new Intl.Collator("en", { numeric: true });
  const items = graphs.filter(g => g !== ontology).sort(collator.compare).map(g => {
    const name = g.slice("urn:hc16:".length);
    const match = /^(h16[a-z0-9]+):(\d+)(?::([a-f0-9]{64}))?$/.exec(name);
    if (!match) return { g, group: "Reference data", part: "", label: name.replace(/^reference:/, "") };
    const [, group, part, hash] = match;
    const label = hash ? "Control snapshot · " + hash.slice(0, 12) : "Identities";
    return { g, group, part, label };
  });
  if (!items.length) {
    browse.hidden = true;
    return;
  }
  const current = items.find(item => item.g === requested);
  for (const group of new Set(items.map(item => item.group)))
    family.add(new Option(group, group));
  function showGraphs() {
    select.replaceChildren();
    for (const item of items) {
      if (item.group !== family.value || item.part !== partition.value) continue;
      const option = new Option(item.label, item.g);
      option.title = item.g;
      select.add(option);
    }
  }
  function showPartitions() {
    partition.replaceChildren();
    const parts = items.filter(item => item.group === family.value).map(item => item.part);
    for (const part of new Set(parts)) partition.add(new Option("Partition " + part, part));
    partition.hidden = !parts[0];
    showGraphs();
  }
  function expand(open: boolean) {
    picker.hidden = !open;
    browse.setAttribute("aria-expanded", String(open));
    browse.textContent = open ? "Hide named graphs" : "Browse named graphs";
  }
  family.onchange = showPartitions;
  partition.onchange = showGraphs;
  browse.onclick = () => expand(picker.hidden);
  browse.disabled = false;
  if (current) family.value = current.group;
  showPartitions();
  if (current) {
    partition.value = current.part;
    showGraphs();
    select.value = current.g;
    expand(true);
  }
}

async function start(container: HTMLDivElement) {
  const response = await fetch("/graphs");
  if (!response.ok) throw Error("Graph catalog unavailable");
  const { graphs, release } = await response.json();
  const requested =
    new URLSearchParams(location.search).get("graph") || ontology;
  if (!graphs.includes(requested))
    throw Error("The requested graph is not in this release");
  setupPicker(graphs, requested);
  state.title = "Graph release " + release;
  state.textContent = "Apache Jena Fuseki · Read only";
  document.title = "Zazuko Graph Explorer · " +
    (requested === ontology ? "Entity model" : requested.slice(9));
  const dataProvider = new SparqlDataProvider(
    {
      endpointUrl: "/sparql?graph=" + encodeURIComponent(requested),
      queryMethod: SparqlQueryMethod.POST,
    },
    settings
  );
  const binding = release + "/" + requested;
  const diagram =
    location.hash &&
    localStorage.getItem("scope:" + location.hash.slice(1)) === binding
      ? tryLoadLayoutFromLocalStorage()
      : undefined;
  async function connect(workspace: Workspace) {
    const model = workspace.getModel();
    if (diagram) {
      await model.importLayout({ diagram, validateLinks: true, dataProvider });
    } else {
      const builder = new SparqlGraphBuilder(dataProvider);
      const loading = builder.getGraphFromConstruct(initialQuery(requested));
      workspace.showWaitIndicatorWhile(loading);
      const graph = await loading;
      if (requested === ontology) {
        // Zazuko draws IRI objects as links and puts literals inside their cards.
        for (const card of graph.diagram.layoutData.elements) {
          const data = graph.preloadedElements[card.iri];
          card.isExpanded = !!data && Object.keys(data.properties).length > 0;
        }
      }
      await model.importLayout({ ...graph, dataProvider });
    }
    // Let Zazuko measure the node cards before computing the layout and fitting it
    // below the floating toolbar. Preserve positions in saved diagrams.
    await document.fonts.ready;
    await new Promise<void>((done) =>
      requestAnimationFrame(() => requestAnimationFrame(() => done()))
    );
    workspace.getDiagram().performSyncUpdate();
    if (!diagram) workspace.forceLayout();
    if (!diagram && requested === ontology && model.elements.length) {
      // Fit the full graph to the canvas even when the force layout is tall.
      const box = getContentFittingBox(model.elements, model.links);
      const aspect = container.clientWidth / container.clientHeight;
      const transpose = (box.width < box.height) === (aspect > 1);
      if (transpose) {
        for (const el of model.elements) {
          const { x, y } = el.position;
          el.setPosition({ x: y, y: x });
        }
        applyLayout(model, removeOverlaps({ model, padding: { x: 50, y: 50 } }));
      }
    }
    workspace.getDiagram().performSyncUpdate();
    if (model.elements.length) {
      const { x, y, width, height } = getContentFittingBox(
        model.elements,
        model.links
      );
      workspace.zoomToFitRect({
        x: x - width * 0.06,
        y: y - height * 0.14,
        width: width * 1.12,
        height: height * 1.2,
      });
    }
  }
  createRoot(container).render(
    createElement(Workspace, {
      zoomOptions: requested === ontology ? { min: 0.02 } : undefined,
      collapseNavigator: requested === ontology,
      ref: (ws: Workspace | null) => {
        if (ws) connect(ws).catch(unavailable);
      },
      onSaveDiagram: (ws: Workspace) => {
        const key = saveLayoutToLocalStorage(ws.getModel().exportLayout());
        localStorage.setItem("scope:" + key, binding);
        window.location.hash = key;
      },
    })
  );
}
function unavailable(e: Error) {
  state.textContent = "Cannot load the selected Fuseki graph";
  console.error(e);
}
onPageLoad((container) => {
  start(container).catch(unavailable);
});
