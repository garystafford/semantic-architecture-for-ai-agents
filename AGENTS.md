# Enterprise Semantic Intelligence

## Merging into main

**Every change to `main` must go through a GitHub pull request**, including documentation and hotfixes. Never commit or push directly to `main`, merge a topic branch into local `main`, or bypass branch protections.

1. Work on a separate branch, run the relevant checks, and push that branch to GitHub.
2. Open a pull request targeting `main` before merging. Describe the changes and validation results. Check the diff and satisfy all required reviews and checks.
3. When authorized to merge, merge the pull request on GitHub using the web interface, GitHub CLI, or API. If the merge is blocked, leave the pull request open and report the blocker.
4. Verify that GitHub marks the pull request as merged and that `origin/main` contains the merge result. Update local `main` by fast-forward only and report the pull request link and commit.
5. After a successful merge, delete the merged topic branch on GitHub and locally, then verify both are gone. First confirm the branch has no new or unmerged work. Preserve worktree files and experimental evidence. If cleanup is unsafe, keep the branch and report why.

## Experiments and architecture claims

Use the engineering-experiments skill for experimental work. These requirements also apply if the skill is unavailable. Ordinary code inspection, documentation, and regression checks do not authorize new experiments.

**Preserve the production architecture. Obtain the user's explicit approval before implementing any deviation from it or the approved protocol.** This includes deliberate interventions. Present each difference in the conversation, explain its rationale, alternatives, effect on fairness, and limits on conclusions. Record the actual decision against a version. Neither generic permission to run nor approval to spend covers undisclosed differences.

### Establish the reference

- Verify the deployment or intended production design with the user. Trace the repository's live enterprise path separately from the offline demo, test fixtures, and evaluation harnesses. Identify any unverified production assumptions. Use authorized synthetic environments only unless the user explicitly authorizes another environment.
- Start with [the live demo](demo/agent.py), [agent tools](esi/agent.py), [enterprise analysis](esi/enterprise/report.py), [source connections](esi/enterprise/store.py), and [identity resolution](esi/enterprise/resolve.py). The reference uses KYC in MongoDB, core banking and risk in separate PostgreSQL instances, lending in MySQL, and trading in ClickHouse.
- Preserve independent stores, native schemas, source IDs, permissions, timestamps, resolution behavior, request-time work, and actual tool boundaries. The existing SQLite identity index is distinct from a consolidated financial database. The live app uses predefined tools and builds a graph for the requested group. Agent-written native queries, replacing the identity index, and a SPARQL interface are each changes to disclose.
- Use reproducible source seeds and check source versions. Never silently replace source reads with a snapshot, merged SQLite database, graph export, cached answer, precomputed membership, or synthetic replay. Keep evaluation keys and derived answers inaccessible to every agent. Preserve earlier studies and traces in place. Use fresh output directories.

### Required decisions and evidence

1. **Before implementation**, present a versioned contract. Diagram the reference and each arm. List the hypothesis, baseline knowledge, identity handling, mappings, semantic calculations, tools, limits, data, user-visible behavior, confounders, metrics, stopping rules, costs, and exclusions. Show all deviations explicitly and await the user's design approval. Record scope, version, date, and evidence of approval. A proposed design is never authorization.
2. **Before scoring**, have an independent reviewer compare the implementation to the approved contract, including baseline leakage and fairness. Use authorized reviewers only. Obtain user approval for any alternative if independent review is unavailable. With any necessary preflight spend authorized, show one representative unscored question per arm. Show expected and observed sources, actual queries, tool results, identifiers, aggregation, and trace evidence. Include a task requiring all five sources when claiming five-source capability.
3. **Enforce the contract.** Automate checks wherever feasible. Test that substituted data, prohibited shortcuts, and missing provenance fail. Verify actual source operations and their contribution to answers during preflight and scoring. A connection, health check, setup read, or unused query proves no contribution. Determine required sources per question. Respect denials and allow legitimate partial-source questions. Preserve redacted evidence.
4. **Before the scored run**, freeze and identify code, configurations, prompts, tools, source versions, tasks, graders, limits, and permissions. Show audit and preflight results. Obtain explicit execution approval for that version. Estimate and separately authorize paid usage before incurring it. Reuse existing approvals only within their stated scope.
5. **On drift**, stop affected work immediately. Preserve attempts, traces, failures, costs, and the original protocol. Tell the user what changed and what it invalidates. Obtain approval before adopting any deviation, revalidate affected paths, and obtain approval before a revised run. Never silently substitute a fallback, drop failures, or overwrite a baseline.
6. **Before reporting**, independently audit traces and results against the approved design. Report actual architecture, deviations, denominators, uncertainty, and limits. Studies 1–3 used prepared data. Their scores cannot establish performance against five independent databases at runtime.

SQL and SPARQL identify query languages. Identify ontology knowledge, dataset mappings, and executable semantic measures separately for each arm. The [A, B, and E proposal, Draft 3.2](docs/native-query-study-design-draft-3-2.md) was approved for implementation, independent review, and offline checks on December 19, 2026. The user also approved MongoDB authentication, separate study readers, and native offline checks. See the [native results and outstanding preflight requirements](evals/native/native-review.md). Preserve the original connector in the recovery ZIP and local backup. Run `python -m scripts.verify_native_history` to audit both connector versions. No paid API calls or scoring are authorized. [Draft 3.1](docs/native-query-study-design.md) remains unchanged. [SPARQL is deferred](docs/sparql-follow-up.md) to a separate experiment. [Draft 1](docs/three-way-production-design.md) and [Draft 2](docs/five-way-production-design.md) are preserved for comparison.
