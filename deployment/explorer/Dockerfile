ARG NODE=node:24-alpine@sha256:deb5d6677935319519001805859a80efb24b45a7e9e291f574809f3b938eba6f
FROM ${NODE} AS upstream
WORKDIR /build
ADD --checksum=sha256:332e881925d7fdd0d286ad87f52fc5d2eda0f51034132161f6885a9ad2a35165 https://codeload.github.com/zazuko/graph-explorer/tar.gz/a748252d29b40e9f4fd41f18a88c0485d236e991 /tmp/zazuko.tgz
RUN tar -xzf /tmp/zazuko.tgz --strip-components=1 && npm ci --ignore-scripts --no-audit --no-fund
ADD --checksum=sha256:92042b715919e17499ded134884b0318fd88041efac9b0f3204069df52222a61 https://registry.npmjs.org/font-awesome/-/font-awesome-4.7.0.tgz /tmp/icons.tgz
RUN mkdir -p examples/public/icons && tar -xzf /tmp/icons.tgz --strip-components=1 -C examples/public/icons package/css/font-awesome.min.css package/fonts/fontawesome-webfont.woff2 package/README.md
FROM upstream AS frontend
COPY index.html harbor.ts examples/
COPY vite.config.mts vite.harbor.config.mts
RUN --network=none ./node_modules/.bin/vite build --config vite.harbor.config.mts
FROM ${NODE}
WORKDIR /app
ENV NODE_ENV=production
COPY --from=frontend /build/dist/site ./site
COPY --from=upstream /build/LICENSE /build/thirdparty.txt ./site/
COPY --from=upstream /build/node_modules/sparqljs ./node_modules/sparqljs
COPY --from=upstream /build/node_modules/rdf-data-factory ./node_modules/rdf-data-factory
COPY --chmod=0644 server.cjs .
LABEL org.opencontainers.image.title="Zazuko Graph Explorer · Harbor Credit" org.opencontainers.image.source="https://github.com/zazuko/graph-explorer" org.opencontainers.image.revision="a748252d29b40e9f4fd41f18a88c0485d236e991"
USER node
EXPOSE 10444
CMD ["node","server.cjs"]
