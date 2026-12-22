# Harbor Credit v1.4 · Meridian verification

**December 22, 2026 · Milestone A, phases 1–4.** The instruction to proceed was applied to the group service and local verification against the existing synthetic bank. Portfolio schema changes, a new population, hosted model calls and scoring were excluded. The [operations guide](harbor-credit.md) describes the service and recovery procedure.

The local deployment used branch `feature/harbor-credit-v14` from `a79898f7e8c0201c94904d44dc0278da474b24ba` with uncommitted implementation changes. The service release pins file hashes independently of the branch head.

| Artifact | Identifier |
|---|---|
| Active release | `141a13b973275b915ef2e2f98bc57c9a665b47197bfdf2a1ec1c1d5e64398434` |
| Jena graph | `9f057a22b2c5b9ff17789f22fdf4a91778e4103c683375114ba71173bab230e2` |
| Synthetic close | December 31, 2025 |
| Docker Compose project | `harbor-v14-local` |
| Local API readiness | [Check readiness](http://127.0.0.1:8094/ready) |

## Reconciliation

The live [contract test](../tests/test_harbor.py) exercised separate REST and MCP interactions. Each analyst path looked up Meridian Global Holdings, analyzed exposure and projected the same proposed increase. Both returned identical analyst reports after removing interaction-specific references. Both aggregate paths returned only the group total, status and opaque evidence reference. Denied callers received HTTP 403 on both interfaces. Both denials were recorded before any business read. The MCP denial is an authentication event because the server rejects the request before parsing its body.

| Company | Control | Contribution |
|---|---|---:|
| Meridian Global Holdings | Parent | $137M |
| Meridian Logistics | Direct | $73M |
| Meridian Treasury | Direct | $35M |
| Meridian Components | Through Logistics | $50M |
| Meridian Freight Services | Through Logistics | $27M |
| **Total** | | **$322M** |

The parent and direct subsidiaries contributed $245M. The two indirect subsidiaries added $77M, putting the group $72M above the $250M limit. The illustrative $50M increase produced $372M against a proposed $350M limit, or $22M excess.

- Jena validated 571,592 published source objects. Removing and restoring transitivity changed the number of inferred subsidiaries from four to two and back to four. Only Components and Freight disappeared. The service excluded the minority interest and expired control edge.
- Each analyst audit contained 22 verified identity links and 42 instrument contributions. MongoDB identified the parent. Core PostgreSQL supplied 12 account legs, reconciled to eight MySQL facilities. The accounts were checked by two keys and counted once. Drawn and undrawn exposure were $184.2M and $72.6M. MySQL also supplied $26.8M in guarantees. ClickHouse supplied the marks and rates for $38.4M in derivatives and the other USD conversions. Risk PostgreSQL supplied the effective limit and ratings.
- The audit separates active Jena membership from a nonrecursive check of KYC ownership and directory records against release fingerprints. Projection and confirmation recheck selected records. No claim is made about concurrent changes elsewhere in the bank or whole-book completeness.

## Evidence and limits

Independent review identified four issues with release promotion, reuse of references after regrant, unsupported analyst answers and native source changes. The implementation now probes a candidate before promotion, invalidates references on grant-state changes, renders confirmed results and rechecks scoped inputs. The final independent review verified all 15 audit events for this release and the API and operations file hashes. It found no blocker for the Meridian service demonstration.

The application suite passed 151 tests with four opt-in skips. The Harbor live test was run separately and passed. The remaining three opt-in tests belong to the original application. The new rollback checks simulated probe failure, startup failure and a revoked prior release. No live failure was induced. One Starlette test-client deprecation warning remains.

An additional repository-wide run initially lacked evaluation-only dependencies. With those available, nine older three-way tests could not find their fixtures in the isolated worktree. All 11 tests in that module passed when run against the original fixture directory. Four unrelated Study 4.1 checks were blocked by sandbox access to MongoDB. This is not a claim that the entire historical evaluation suite passed. The earlier nested-if lint finding in the embedded report remains unchanged.

Direct service checks use the host HTTP client and MCP tool calls. Model-facing restrictions were tested with scripted responses. The host renders service-mode answers from confirmed fields, which limits free-form answers. A model-driven live interaction, portfolio calculation, comparative study and production deployment remain unverified.

## Local deployment notes

Docker Desktop stalled on home-directory mounts and could not read a hard-linked bank manifest. The working deployment uses an owner-only temporary mount directory. The manifest and SQLite index are read-only, byte-verified release copies. No financial database was copied or reseeded. Existing reader files are linked privately. This temporary setup may need restaging after system cleanup. Changes to the authorization state directory expire other active interactions as well.

Local paths are recorded in the ignored `output/harbor/local.env`. The restricted release manifest and audit records are preserved in `output/harbor/verified/<release-id>/` outside the build context. Publication and deployment logs, including unsuccessful attempts, are under `output/harbor/`. The final successful run is at the end of `deploy-private.log`. Do not distribute raw audit files or credentials.
