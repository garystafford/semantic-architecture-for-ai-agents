# Explore the live Harbor Credit graph

Open [Zazuko Graph Explorer](http://127.0.0.1:10444/). **Entity model** opens the entire published ontology graph. The diagram includes classes, object and datatype properties, type declarations, hierarchy and FIBO mappings. Cards with literal values open expanded. Zoom in to read individual labels. FIBO links point to external terms without importing the full FIBO ontology.

Harbor Credit 2.0 runs a [separate explorer](http://127.0.0.1:10445/). The viewer reads the complete definitions dataset from a dedicated Fuseki endpoint without business graph credentials. Open the [analyst workspace](http://127.0.0.1:8898/) and choose **Relationships** for dated records in the credit extension. Access to business records depends on the analyst’s role.

Use **Instances** to find a particular definition. **Save diagram** stores the layout in this browser for the selected graph and release. **Entity model** returns to the full ontology.

## Operate the viewer

The [launcher](harbor.md#run-and-recover) uses `compose.knowledge-platform.yaml` to start the viewer with Fuseki and FastAPI in the `knowledge-platform` stack. From the repository root, you can operate just the viewer after deployment.

```sh
deployment/harbor compose up -d --wait explorer
deployment/harbor compose ps
node deployment/explorer/verify.mjs
deployment/harbor compose stop explorer
```

The optional verification command needs Node 20 or later. It checks that the catalog contains only ontology definitions and refuses customer graphs and updates. The last command stops only the viewer.

To check the diagram itself, run `node deployment/explorer/verify-diagram.cjs` with Playwright and Chromium available. Set `CHROME_CHANNEL=chrome` to use installed Chrome. The check compares the default canvas with the published statements in a temporary browser session and reloads a saved diagram.

For the separate 2.0 demo set `EXPLORER_PORT=10445` on both verification commands. The [Docker build](../deployment/explorer/Dockerfile) pins Zazuko Graph Explorer. Keep the viewer on loopback.
