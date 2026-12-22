# Explore the live Harbor Credit graph

Open [Zazuko Graph Explorer](http://127.0.0.1:10444/). The **Named graph** menu reads the graph names from the running v1.6 Fuseki instance. Each view starts with a small set of connected resources. Search **Instances** by identifier, drag a result onto the canvas, then select a node and open **Connections** to follow a relationship. **Layout** rearranges the diagram. **Save diagram** stores a layout in this browser for the selected graph and release.

| Starting point | What to explore |
| --- | --- |
| [Ontology](http://127.0.0.1:10444/) | Search for `CreditFacility`. Harbor's class points to the Financial Industry Business Ontology (FIBO) class through [a subclass assertion](../esi/fibo.ttl). The graph contains the alignment and references to FIBO. |
| [Corporate control](http://127.0.0.1:10444/?graph=urn:hc16:h16corp2:0:11c1905eaa64d6916a53bcae25f3cc9694c240db1d6a14bd88ea66ef7ca47733) | Follow `controlsDirectly` links. Each hash identifies a set of direct relationships in one partition. Several dates can share a set. For an exact date and knowledge cutoff, use the graph IRI from the relevant [scope query](../hc16/graph.py). |
| [Corporate identities](http://127.0.0.1:10444/?graph=urn:hc16:h16corp2:0) | Inspect `resolvedTo`, assertions and validity. Search with the party ID from a control graph. The RDF uses IDs for customers and companies. |
| [Personal identities](http://127.0.0.1:10444/?graph=urn:hc16:h16people2:0) | Open the Person class or search by ID. |
| [Reference data](http://127.0.0.1:10444/?graph=urn:hc16:reference:isic-m49-hc6-2025) | Follow mappings for ratings, industry or geography. |

The canvas displays one named graph at a time. A graph containing only links can have an empty **Classes** panel. Zazuko displays untyped nodes as **Thing**. The analyst service computes indirect control with a SPARQL property path. Those inferred paths are absent from the asserted control graphs.

## Operate the viewer

Use the repository root while the v1.6 stack is running. The wrapper selects the separate `harbor-explorer` project and the same private `r2.env` as the [R2 launcher](harbor-v16.md#run-and-recover), under `~/.local/share/harbor-credit/v16` or an absolute `HC16_HOME`. Run the first command again after an authorized release change. The service restarts with Docker unless explicitly stopped.

```sh
deployment16/explorer/compose up -d --build --wait
deployment16/explorer/compose ps
node deployment16/explorer/verify.mjs
```

The optional verification command needs Node 20 or later. It checks the live catalog, two graph scopes and the read-only request controls. To stop only the viewer, run `deployment16/explorer/compose stop`.

The [Docker build](../deployment16/explorer/Dockerfile) pins [Zazuko Graph Explorer 2.1.0](https://github.com/zazuko/graph-explorer/tree/a748252d29b40e9f4fd41f18a88c0485d236e991). The connection uses Zazuko's SPARQL provider and workspace. A local gateway supplies the graph key and checks the release on each Fuseki response. It accepts single-graph SELECT and CONSTRUCT queries. The key volume mounts read-only. The container user defaults to the existing Mac's graph-key owner and group, adjustable with `GRAPH_UID` and `GRAPH_GID`.

**Keep the viewer on loopback.** Anyone with access to this local port can inspect the synthetic RDF, including identity links, independently of analyst roles. The viewer has no credentials for the five source databases. Fuseki stays on the private Docker network.
