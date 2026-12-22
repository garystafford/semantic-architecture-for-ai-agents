ARG BASE=2ffc10e58aa266c3d3284f03dfa8a27dd18a3afd5854a74453cf86b12ab71724
FROM harbor-book-ontology:${BASE} AS ontology
COPY Temporal.java /app/
RUN javac -cp fuseki.jar Temporal.java
ENTRYPOINT ["java","-Xmx1400m","-cp","/app/fuseki.jar:/app","Temporal"]

FROM harbor-book-semantic:${BASE} AS semantic
COPY hc16 /app/hc16
ENV HARBOR_DOCKER=1 HC16_HOME=/state
CMD ["uvicorn","hc16.api:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log"]
