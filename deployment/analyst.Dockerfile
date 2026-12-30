FROM python:3.11-slim
WORKDIR /app
COPY pyproject.toml LICENSE ./
COPY esi ./esi
ARG TRACING_EXTRA=
RUN pip install --no-cache-dir ".[harbor,ai${TRACING_EXTRA}]" && pip check
COPY harbor ./harbor
COPY deployment/credit2-models.json deployment/
COPY demo/__init__.py demo/credentials.py demo/analyst.py demo/analyst.html demo/job.js demo/workspace.css demo/workspace.js demo/login.html demo/banking_reports.py demo/credit_questions.py demo/
ENV PYTHONDONTWRITEBYTECODE=1 HC16_HOME=/state HC16_CONTAINER_ANALYST=1
USER 10001
ENTRYPOINT ["python","-m","demo.analyst","--principal","combined"]
CMD ["--port","8998"]
