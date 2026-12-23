# Explore the live Harbor Credit graph

Open [Zazuko Graph Explorer](http://127.0.0.1:10444/). **Entity model** opens the entire published ontology graph. The diagram includes classes, object and datatype properties, type declarations, hierarchy and FIBO mappings. Cards with literal values open expanded. Zoom in to read individual labels. FIBO links point to external terms without importing the full FIBO ontology.

Choose **Browse named graphs** to inspect the data behind the model. Pick a population, a partition and either **Identities** or a **Control snapshot**. Choose **Open graph**. For classifications, pick **Reference data** and an edition. **Entity model** returns to the ontology. Direct links still open the selected graph.

A partition groups customer records for processing. Each snapshot holds the direct control links for one distinct combination of effective and recorded dates within a partition. Multiple dates can share a snapshot. The short hash identifies the set of links. Combining snapshots could show relationships that never held at the same time. Use the [analyst workspace](harbor.md) for an as-of question. All named graphs share one Fuseki store.

Identity, control and reference data views start with a sample of connected resources. Search **Instances** by identifier, drag a result onto the canvas, then select a node and open **Connections** to follow a relationship. **Layout** rearranges the diagram. **Save diagram** stores a layout in this browser for the selected graph and release. A saved link restores that layout. Click **Entity model** to return to the full ontology.

The demo has a single corporate identity graph covering all 125 groups. Select **Corporate identities** below to explore those links.

| Starting point | What to explore |
| --- | --- |
| [Ontology](http://127.0.0.1:10444/) | Search for `CreditFacility`. Harbor's class points to the Financial Industry Business Ontology (FIBO) class through [a subclass assertion](../esi/fibo.ttl). The graph contains the alignment and references to FIBO. |
| [Corporate control](http://127.0.0.1:10444/?graph=urn:hc16:h16corpdemo:0:11c1905eaa64d6916a53bcae25f3cc9694c240db1d6a14bd88ea66ef7ca47733) | Follow `controlsDirectly` links. Each hash identifies a set of direct relationships in one partition. Several dates can share a set. For an exact date and knowledge cutoff, use the graph IRI from the relevant [scope query](../hc16/graph.py). |
| [Corporate identities](http://127.0.0.1:10444/?graph=urn:hc16:h16corpdemo:0) | Inspect `resolvedTo`, assertions and validity. Search with the party ID from a control graph. The RDF uses IDs for customers and companies. |
| [Personal identities](http://127.0.0.1:10444/?graph=urn:hc16:h16peopledemo:0) | Open the Person class or search by ID. |
| [Reference data](http://127.0.0.1:10444/?graph=urn:hc16:reference:isic-m49-hc6-2025) | Follow mappings for ratings, industry or geography. |

The canvas displays one named graph at a time. A graph containing only links can have an empty **Classes** panel. Zazuko displays untyped nodes as **Thing**. The analyst service computes indirect control with a SPARQL property path. Those inferred paths are absent from the asserted control graphs.

## Operate the viewer

The [launcher](harbor.md#run-and-recover) uses `compose.knowledge-platform.yaml` to start the viewer with Fuseki and FastAPI in the `knowledge-platform` stack. From the repository root, you can operate just the viewer after deployment.

```sh
deployment/harbor compose up -d --wait explorer
deployment/harbor compose ps
node deployment/explorer/verify.mjs
deployment/harbor compose stop explorer
```

The optional verification command needs Node 20 or later. It checks the live catalog, two graph scopes and the read-only request controls. The final command stops only the viewer. The example links above use the demo graph names. For a different publication, choose a graph under **Browse named graphs**.

To check the diagram itself, run `node deployment/explorer/verify-diagram.cjs` with Playwright and Chromium available. Set `CHROME_CHANNEL=chrome` to use installed Chrome. The check compares the default canvas with the published statements in a temporary browser session and reloads a saved diagram.

The [Docker build](../deployment/explorer/Dockerfile) pins [Zazuko Graph Explorer 2.1.0](https://github.com/zazuko/graph-explorer/tree/a748252d29b40e9f4fd41f18a88c0485d236e991). The connection uses Zazuko's SPARQL provider and workspace. A local gateway supplies the graph key and checks the release on each Fuseki response. It accepts single-graph SELECT and CONSTRUCT queries. Compose mounts only the graph key as a read-only file secret. The viewer runs with the key owner’s non-root numeric user ID and all Linux capabilities dropped.

**Keep the viewer on loopback.** Anyone with access to this local port can inspect the synthetic RDF, including identity links, independently of analyst roles. The viewer has no credentials for the five source databases. Fuseki stays on the private Docker network.
