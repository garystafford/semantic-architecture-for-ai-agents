# Explore the live Harbor Credit graph

Open [Zazuko Graph Explorer](http://127.0.0.1:11445/). **Entity model** opens the entire published ontology graph. The diagram includes classes, object and datatype properties, type declarations, hierarchy and FIBO mappings. Cards with literal values open expanded. Zoom in to read individual labels. FIBO links point to external terms without importing the full FIBO ontology.

The Harbor Credit 2.0 viewer reads the complete definitions dataset from a dedicated Fuseki endpoint without business graph credentials. Open the [analyst workspace](http://127.0.0.1:8998/) and open **Customers**, then select **Ownership** for a dated view of a company’s relationships. Access to business records depends on the analyst’s role.

Use **Instances** to find a particular definition. **Save diagram** stores the layout in this browser for the selected graph and release. **Entity model** returns to the full ontology.

## Verify the 2.0 viewer

The [2.0 deployment](operational.md#operate-an-existing-bank) starts the explorer, semantic service and Fuseki in the `harbor7-platform` Docker project. Keep the viewer on loopback. The [Docker build](../deployment/explorer/Dockerfile) pins Zazuko Graph Explorer.

From the repository root, use Node 20 or later to check the catalog and the access restrictions.

```sh
EXPLORER_PORT=11445 node deployment/explorer/verify.mjs
```

To compare the default canvas with the published statements and reload a saved layout, install Playwright and Chromium and run the following command. Set `CHROME_CHANNEL=chrome` for installed Chrome or `CHROME_BIN` to the full path of an existing Chromium executable.

```sh
EXPLORER_PORT=11445 node deployment/explorer/verify-diagram.cjs
```
