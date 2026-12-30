# Inspect a Harbor report in Phoenix

Phoenix v1.0 adds one optional container to the knowledge platform. The four projects run 11 containers by default and 12 with Phoenix. Only the analyst and semantic API export traces. The sync worker, simulator and five databases retain their original images and networks.

## Set up the local dashboard

Use the checkout that owns the operational deployment. The launcher uses fixed Docker project names. Use a separate Docker daemon for an isolated installation. A second checkout on the same daemon can replace running services.

1. For a new bank, follow [installation](operational.md) with tracing off. For an existing bank, keep the existing private profile, publication and volumes. Do not rerun installation.
2. Keep `HARBOR_TRACING=0` while setting up. Optionally set `HARBOR_PHOENIX_PORT` in `.env` if host port 6006 is occupied. Run `deployment/operational phoenix-setup`. This builds separate tracing images and starts only Phoenix. Setup creates private credentials in `$HC16_HOME/phoenix` and reuses them on subsequent runs.
3. Open [Phoenix](http://127.0.0.1:6006) and sign in as `admin@localhost`. Find the initial password in `PHOENIX_DEFAULT_ADMIN_INITIAL_PASSWORD` in `output/demo7/phoenix/server.env` with the default home. Protect this file, including its separate server signing secret. Use **Settings → API Keys** to create a dedicated system key. Treat it as privileged. See [Phoenix authentication](https://arize.com/docs/phoenix/self-hosting/features/authentication).
4. Supply only the key via standard input. On macOS, copy the key, run `pbpaste | deployment/operational phoenix-key`, then clear the clipboard. On Linux, use `deployment/operational phoenix-key < /path/to/private/key`. The launcher writes a private file and mounts it only in the analyst and semantic containers. Never put the key in Git or a command argument.
5. Set `HARBOR_TRACING=1` in the private `.env`. With no active reports, run `deployment/operational start` to switch the two services to their tracing images. This can interrupt existing sessions. Run `deployment/operational status` and `deployment/operational phoenix-status`. The latter checks the container only. Verify trace ingestion with a report.

## Follow one request

Open the [workspace](http://127.0.0.1:8998). Start with a report button. In Phoenix open **Projects → harbor-credit-2 → Traces** and select `report.query`. Allow a few seconds for background delivery. Manual reports have no model calls.

When paid inference is separately enabled and authorized, select Bennett Motor Group at the December 31, 2025 close and ask “What were the gross exposure and limit for the selected group?” Filter for `analyst.ask`. The following is an illustrative sequence. Branches depend on the request.

```text
analyst.ask                         AGENT
  tool.discover                     TOOL
    semantic.discover               CHAIN
  planner.select                    CHAIN
    openai.responses                LLM
  planner.validate                  CHAIN
  tool.query                        TOOL
    semantic.query                  CHAIN
      report.execute                CHAIN
        report.cut                  CHAIN
        report.evaluate             CHAIN
```

The Ask span ends when the analyst responds. A submitted report can still be queued. The executor inside the semantic service carries the same trace parent into its background thread. A late child may appear after its parent ends. Look in the same Phoenix session for separate `report.wait` and `report.page` traces. Match `harbor.report` on the submission to `harbor.related_report` on later requests. Each follow-up Ask starts a new trace. Correlation uses random references held in memory for up to 30 minutes with a shared limit of 4,096 entries. Restart or eviction can leave a continuation marked `harbor.unlinked`.

| Question | Where to look |
| --- | --- |
| Did a model run? | Each `openai.responses` span records the configured model when recognized, duration and token counts when supplied. A repair span represents another generation. |
| Was a submission repeated? | `harbor.acknowledgement_lost` marks a disconnected submission. Look for nested status checks, `harbor.recovered` or a reused receipt. |
| Where did time go? | Compare `harbor.queue_ms`, execution duration and `harbor.first_page_ms` on the first successful page. The last measures elapsed server time from the originating request, including client delays. Overlapping durations cannot be added. |
| Which sources did Harbor read? | Inspect `harbor.journal.*` on cut checks and `harbor.native.*` and `harbor.graph.fuseki.*` on evaluation. Counters aggregate calls, milliseconds and errors. A native read includes local row processing. A source read alone cannot establish contribution to an answer. |
| Did the report succeed? | Inspect the wait state and page outcome alongside the execution span. An already terminal job may have expired or been cancelled. The final wait or protected audit is authoritative. |

## Data and lifecycle

The [platform overlay](../compose.phoenix.yaml) pins Phoenix 23.5.0 by digest. The dashboard bridge publishes only a loopback HTTP port. The internal telemetry network joins Phoenix, the [analyst](../compose.phoenix-application.yaml) and semantic service. Phoenix has its own SQLite volume and no bank or OpenAI credentials. External resources are disabled. Keep the dashboard local. Docker administrators can inspect server environment values.

The exporter uses [OTLP/HTTP](https://arize.com/docs/phoenix/tracing/concepts-tracing/how-tracing-works) and [OpenInference span kinds](https://arize.com/docs/phoenix/tracing/concepts-tracing/otel-openinference/span-kinds). It sends no raw prompts, questions, model replies, arguments, identifiers from the bank, query text, rows, passwords or stack traces. Existing Harbor audits remain private and separate. A trace is diagnostic evidence and can be incomplete.

- **Collector outage.** The bank does not wait for Phoenix readiness. Each exporter batches up to 128 spans, queues up to 2,048, uses a 1.5 second HTTP timeout and waits up to two seconds for shutdown. Look for dropped spans in service logs. Failed batches are discarded. Recover the collector with `deployment/operational phoenix-setup`, then verify a new report.
- **Missing credentials.** Startup checks both files before changing the bank. Restore the original server secret if lost. For a revoked key, install a new one with `phoenix-key`, then run `deployment/operational phoenix-reload` during an idle period. This recreates both exporters. Revoke the old key after verifying ingestion.
- **Rollback.** Stop Phoenix with `deployment/operational phoenix-stop`, set `HARBOR_TRACING=0` and run `deployment/operational start`. This restores the original images and network attachments. Normal stop preserves the bank and trace volume. If credentials are missing, restore the profile to tracing off before starting Harbor.
- **Retention.** Monitor volume growth. The launcher does not purge traces. Use Phoenix project retention settings or explicitly delete approved traces in the UI after preserving required evidence. Keep the server secret with backups. Avoid volume deletion during rollback.

## Verification boundary

Run `python -m pytest -q tests/test_phoenix.py` with [test dependencies](../requirements-test.txt). The tests exercise both ASGI apps and the real OpenAI SDK with mock HTTP responses, a fixture report runtime and in-memory spans. The launcher tests use a recording stub. They cannot establish Docker connectivity, live data contribution, dashboard rendering or hosted model behavior. For isolated preflight, check both transports against the same close and role, compare audit records and result pages with tracing off and on, stop the collector during a manual report, and verify persistence after restarting Phoenix.
