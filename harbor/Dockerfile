FROM eclipse-temurin:21-jdk AS ontology
WORKDIR /app
ADD --checksum=sha256:f88a891ea9a8c7ad37d6c29d77c61f6548f3b9cd7fafdf891fe99000ed040d99 https://repo.maven.apache.org/maven2/org/apache/jena/jena-fuseki-server/5.4.0/jena-fuseki-server-5.4.0.jar /app/fuseki.jar
COPY harbor/Harbor.java harbor/Portfolio.java harbor/launch ./
RUN javac -cp fuseki.jar Harbor.java Portfolio.java
ENTRYPOINT ["sh","/app/launch"]
CMD ["serve"]

FROM python:3.11-slim AS semantic
WORKDIR /app
COPY pyproject.toml compose.harbor.yaml compose.portfolio.yaml ./
COPY harbor/Harbor.java harbor/Portfolio.java harbor/Dockerfile harbor/launch ./harbor/
COPY esi ./esi/
RUN pip install --no-cache-dir '.[databases,harbor]'
ENV PYTHONDONTWRITEBYTECODE=1 HARBOR_DOCKER=1
CMD ["uvicorn","esi.harbor.api:create_app","--factory","--host","0.0.0.0","--port","8000","--no-access-log"]
