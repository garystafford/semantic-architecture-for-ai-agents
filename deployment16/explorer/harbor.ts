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
const schema = "https://example.org/esi/finance#";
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
    return `PREFIX f: <${schema}>
    CONSTRUCT { ?s ?p ?o } WHERE {
      { ?s ?p ?o . VALUES ?p { rdfs:domain rdfs:range }
        VALUES ?s { f:hasInstrument f:hasRiskLimit f:securedBy } }
      UNION
      { ?s ?p ?o . VALUES ?p { rdfs:subClassOf } FILTER(STRSTARTS(STR(?o), "${schema}")) }
    }`;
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

async function start(container: HTMLDivElement) {
  const response = await fetch("/graphs");
  if (!response.ok) throw Error("Graph catalog unavailable");
  const { graphs, release } = await response.json();
  const requested =
    new URLSearchParams(location.search).get("graph") || ontology;
  if (!graphs.includes(requested))
    throw Error("The requested graph is not in this release");
  // Put the small reference and personal graphs before the corporate partitions.
  const collator = new Intl.Collator("en", { numeric: true });
  const sorted: string[] = graphs.sort(
    (a: string, b: string) =>
      Number(a.startsWith("urn:hc16:h16corp")) -
        Number(b.startsWith("urn:hc16:h16corp")) || collator.compare(a, b)
  );
  select.replaceChildren();
  for (const g of [ontology, ...sorted.filter((x) => x !== ontology)]) {
    const label = g
      .slice("urn:hc16:".length)
      .replace(
        /:([a-f0-9]{64})$/,
        (_, hash) => " · control " + hash.slice(0, 12)
      );
    const option = new Option(label, g);
    option.title = g;
    select.add(option);
  }
  select.value = requested;
  select.title = requested;
  select.disabled = false;
  select.onchange = () => {
    location.assign("/?graph=" + encodeURIComponent(select.value));
  };
  state.title = "Graph release " + release;
  state.textContent = "Apache Jena Fuseki · Read only";
  document.title = "Zazuko Graph Explorer · " + select.selectedOptions[0].text;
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
