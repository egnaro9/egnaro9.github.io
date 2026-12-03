# egnaro9.github.io

Portfolio site for **Erik Hill**, AI evaluation & testing engineer.

**Live:** https://erikhill.dev · Hand-written HTML/CSS, no framework, nothing compiled at deploy time. The pages under `suite/` are the exception: they are generated from committed artifacts by `suite/build.py`, `suite/runner.py` and `suite/refusals.py`, and the output is checked in.

This repo is the site's source, but it's also the **hub of a working system**: a
set of small, single-purpose repos that probe LLMs for regressions, store the
results in a real service, gate merges on them, and prove their own correctness.
The site links out to each; this README maps how they actually fit together, so
you can see the shape without leaving GitHub.

## The verifiable-evaluation suite

The top layer of this work is a program on **Agent Release
Readiness**, where a claim about an AI system ships as a **capability
contract** backed by a **replayable evidence bundle**.

- **[evalmut](https://github.com/egnaro9/evalmut)**: mutation testing for
  eval suites ([on PyPI](https://pypi.org/project/evalmut/)): inject a known
  defect mined from a real failure; a grader that stays green has a hole.
  Found 4 real holes in `gradecore`'s own graders (2 blind, 2 coverage-gap).
- **[reference-fleet](https://github.com/egnaro9/reference-fleet)**: six
  reference models broken in exactly one documented way each, at a stated,
  seeded rate, plus a [live audit board](https://erikhill.dev/reference-fleet/)
  of which suite styles notice. CI re-runs the audit before the board deploys.
- **[agent-certlab](https://github.com/egnaro9/agent-certlab)**: capability
  contracts for coding agents: seeded defects, artifacts-only grading, every
  committed contract independently re-graded in CI; five of eight certifications earned
  entirely inside GitHub Actions.
- **[vac-protocol](https://github.com/egnaro9/vac-protocol)**: the VAC spec
  and [registry](https://erikhill.dev/vac-protocol/) (11 accepted
  bundles, 1 invalidated, none pending, two-gated acceptance: structural verification, then
  semantic replay by the issuer's own deterministic grader). Accepted bundles are
  pinned by sha256 to a commit and replayed weekly in CI. model-drift/vac has failed
  every weekly replay since 2026-10-19 and is invalidated; the other 11 were green
  on 2026-11-30. Two were once refused by the verifier over their own
  evidence and stayed unreplayable until repaired.
- **[vac-gate](https://github.com/egnaro9/vac-gate)**: a composite GitHub
  Action: no verified contract, no green check.
  [vac-gate-demo](https://github.com/egnaro9/vac-gate-demo) is a worked
  example: a staged PR whose CI will not go green without the agent's
  capability contract.

`model-drift` and `crashkit` each emit their central claim into that registry
as a bundle (`emit_vac.py`).

## The system these repos form

Underneath that layer is a working eval stack, and its substrate is
**`eval-history`**, a FastAPI + Postgres regression store: model-drift and
rag-eval-lab CI write runs to its database, and it publishes a daily static
archive. Every arrow below is a real data path in the code, not an aspiration.

```mermaid
flowchart TD
    MD["<b>model-drift</b><br/>daily LLM regression probe<br/>deterministic grading, no LLM judge"]
    EH[("<b>eval-history</b><br/>FastAPI · SQLAlchemy 2.0 · Postgres<br/>Neon · archived to Pages · Alembic drift test<br/>/health · /readyz")]
    GW["<b>llm-gateway</b><br/>OpenAI-shaped API · auth · rate-limit<br/>cache · retries · cost accounting"]
    REL["<b>rag-eval-lab</b><br/>from-scratch BM25 · precision@k / recall@k<br/>faithfulness · optional pgvector"]
    DASH["<b>eval-dashboard</b><br/>Next.js · strict TS · static export"]
    PR["<b>prompt-regress</b><br/>PR merge gate: block on regression"]
    AG["<b>agent-graph</b><br/>LangGraph ReAct · safe AST tools"]
    MCP["<b>mcp-tools</b><br/>from-scratch MCP server · stdlib-only"]
    HUB["<b>egnaro9.github.io</b><br/>this hub · refresh_drift.py"]

    MD -->|narrative.json| HUB
    MD -->|live metrics lookup| MCP
    MD -->|writes each run to its database| EH
    REL -->|post_run.py stores runs| EH
    PR -->|reads main baseline from the archive| EH
    MCP -->|eval-run lookup, from the archive| EH
    REL -->|eval_run.json| DASH

    classDef svc fill:#0d3b66,stroke:#0d3b66,color:#fff;
    class EH,GW,REL svc;
```

`llm-gateway` and `agent-graph` stand alone (a service and an agent you run
directly); everything else feeds into or reads from `eval-history`.

## Backend & infra: where the depth is

Most of these read as libraries or CLIs. The backend story lives in one place
and is easy to miss, so, plainly:

- **`eval-history` is a real service, now published as a static archive.** FastAPI
  + SQLAlchemy 2.0 over **Neon Postgres**. The read routes are exported to
  [erikhill.dev/eval-history](https://erikhill.dev/eval-history/) by a scheduled
  job, byte-identical to what the API returned and hashed in a manifest. A static
  archive is the better shape for read-only history, so it stays that way.
  It has a **liveness/readiness split** (`/health` vs `/readyz`, 503 on DB-down
  without restart-looping), **Alembic migrations** with a model↔migration
  **drift test**, and **CI that runs the suite against SQLite *and* real
  Postgres 16 & 18**; secrets generated, never committed.
- **`rag-eval-lab` is a second deployed service**, live at
  [rag-eval-lab.erikhill.dev](https://rag-eval-lab.erikhill.dev/docs). A FastAPI
  wrapper over the RAG pipeline on **Cloudflare Workers**; the
  [in-browser version](https://erikhill.dev/rag-eval-lab/) needs no server at all.
  The service exposes:
  `POST /query`, `POST /eval`, `GET /healthz`, structured logging, and a pgvector
  path exercised in CI against a real pgvector Postgres.
- **`llm-gateway`** is production-shaped API discipline: versioned `/v1` routes,
  correct status semantics (401/429 with integer `Retry-After`/502/422), DI
  bearer auth, token-bucket rate limiting, retry, per-model cost accounting, and
  SSE streaming, behind one OpenAI-compatible contract.
- The **CI/infra habits** repeat across repos: green CI as the default, zero
  committed secrets, deterministic tests, and, in `model-drift`, a daily cron
  that files a regression as a GitHub issue.

Framed as *managed Postgres · health checks · IaC · migrations · CI-against-real-DB*,
this is a cloud/infra story that maps concept-for-concept onto AWS primitives
(RDS · ALB health checks · CloudFormation · CodePipeline). It was built on Render +
Neon; the Render host is gone, the Neon database is still written by CI every
day, and its read routes are published as a hashed static archive. It's honest
to say so.

## The repos

The canonical map is the site itself: [erikhill.dev](https://erikhill.dev).
How the agents behind this work are run is on the
[Orchestration page](https://erikhill.dev/orchestration/).

| Repo | What it is | What it proves |
|---|---|---|
| **[evalmut](https://github.com/egnaro9/evalmut)** | Mutation testing for eval suites (PyPI) | 17 mined defect operators plus 8 equivalent-mutant controls · holes proven against ground truth, never guessed |
| **[reference-fleet](https://github.com/egnaro9/reference-fleet)** | Certified defect models + live audit board | seeded exact defect rates · CI-reproduced board · a LoRA-trained native member |
| **[agent-certlab](https://github.com/egnaro9/agent-certlab)** | Capability contracts for coding agents | seeded-defect certification · artifacts-only grading · CI regrade |
| **[vac-protocol](https://github.com/egnaro9/vac-protocol)** | Verifiable Agent Claims spec + registry | replayable evidence bundles · two-gated acceptance |
| **[vac-gate](https://github.com/egnaro9/vac-gate)** | Composite Action gating CI on a verified contract | integrity gate · sha256-checked registry fetch |
| **[crashkit](https://github.com/egnaro9/crashkit)** | BYOK adversarial crash test, deployed on Cloudflare Workers | deterministic severity-weighted grading · twin-control mocks |
| **[gradecore](https://github.com/egnaro9/gradecore)** | The shared deterministic grading engine | the grader package used by crashkit, evalmut, rag-eval-lab and pi-eval; wire-compatible with model-drift (identical `suite_hash`) |
| **[harness-builder](https://github.com/egnaro9/harness-builder)** | Harness-shape sweep tool | paired sign test that refuses to over-claim · deterministic scoring |
| **[exposure-watch](https://github.com/egnaro9/exposure-watch)** | Known-exploited-vulnerability triage, plain code against agent pipelines | pre-registered held-out round of 57 pairs · a tie on correct answers (47 vs 45, exact McNemar p = 0.69) · the agent pipeline with a skeptic wrong on 0, code + keywords wrong on 12 |
| **[deadgate](https://github.com/egnaro9/deadgate)** | Finds CI checks that cannot fail ([PyPI](https://pypi.org/project/deadgate/)) | hand-labelled census of 653 findings · detectors deleted on evidence rather than tuned |
| **[deadcheck](https://github.com/egnaro9/deadcheck)** | Measures what an eval rubric can and cannot see | rubrics from promptfoo, OpenAI evals and Inspect AI, each with a finding on its first fair run |
| **[readme-test-count](https://github.com/egnaro9/readme-test-count)** | Fails CI when a README's prose test count disagrees with pytest | refuses the cases where a looser check passes (no count, collection errors, a file that collects nothing) |
| **[eval-history](https://github.com/egnaro9/eval-history)** | FastAPI + Postgres regression store for LLM eval runs | API design · data modeling · Alembic migrations · dual-DB CI · health/readiness |
| **[llm-gateway](https://github.com/egnaro9/llm-gateway)** | Multi-provider LLM gateway, OpenAI-shaped | API contract design · auth · rate limiting · caching · retries · cost accounting |
| **[model-drift](https://github.com/egnaro9/model-drift)** | Daily public LLM regression tracker | deterministic grading · frozen fingerprinted suite · cron CI · regression-as-issue |
| **[rag-eval-lab](https://github.com/egnaro9/rag-eval-lab)** | Dependency-free RAG pipeline + eval harness | IR/ML metrics (BM25 · precision@k · recall@k · faithfulness) · pgvector · honest negatives |
| **[mcp-tools](https://github.com/egnaro9/mcp-tools)** | From-scratch MCP server (stdio, stdlib-only) | protocol implementation · safe tool sandboxing (AST allow-list) · live service lookups |
| **[pi-gates](https://github.com/egnaro9/pi-gates)** | Refusal gates for the pi coding agent | a public port of the site's commit gate: an approval the session types for itself is refused |
| **[pi-eval](https://github.com/egnaro9/pi-eval)** | Deterministic grading for pi, over `gradecore` | fixed predicates, no LLM judge |
| **[agent-graph](https://github.com/egnaro9/agent-graph)** | LangGraph ReAct agent with guarded tools | multi-step tool use · deterministic/testable tools · max-step safety guard |
| **[prompt-regress](https://github.com/egnaro9/prompt-regress)** | PR eval gate: reads baselines from eval-history's archive; storing a run needs a writable eval-history | CI gating · dependency inversion · built on `eval-history` |
| **[eval-dashboard](https://github.com/egnaro9/eval-dashboard)** | Next.js + strict-TS dashboard for eval runs | TypeScript · runtime schema validation · static export |
| **[llm-wire-stub](https://github.com/egnaro9/llm-wire-stub)** | Scripted Anthropic Messages API for Playwright tests (npm) | stubs the wire and nothing above it: real SDK, real SSE decode, real tool loop |
| **[match3-engine](https://github.com/egnaro9/match3-engine)** | Standalone match-3 rules engine (Java) | property-based testing (16 jqwik invariants, 59 tests) · JVM→JS porting |
| **[tapdodge-engine](https://github.com/egnaro9/tapdodge-engine)** | The Play Store game's rules engine, compiled for the JVM and to JavaScript with TeaVM | a check that fails when the JVM and browser builds stop agreeing, which a same-runtime determinism test cannot see |
| **[evals-differential-oracle](https://github.com/egnaro9/evals-differential-oracle)** | The same logic written twice + invariant tests | differential testing / cross-implementation correctness |
| **[Harness case study](https://github.com/egnaro9/exposure-watch/blob/main/docs/HARNESS.md)** | Architecture case study | system-design write-up of the harness that builds these (the harness repo itself is private) |

## About this repo specifically

Hand-written HTML/CSS, no framework, and nothing compiled at deploy time. The pages under `suite/` are generated from committed artifacts by `suite/build.py`, `suite/runner.py` and `suite/refusals.py`; the output is checked in. It showcases an autonomous
development harness (a self-reviewing agent loop: Strategy → Execution → Critic →
Evaluation → Ops), a differential oracle that proves correctness across two
independent implementations, and a human-in-the-loop autonomy ladder.

One paragraph on the homepage, the drift board summary, is **generated**, not
hand-written: `tools/refresh_drift.py` splices in the text `model-drift`
produces, where every sentence is a predicate over the board's own numbers. It
refuses more readily than it writes (an empty, too-short, wrong-tag, or
unreachable paragraph exits non-zero and changes nothing). That refuse-or-write
policy is pinned down by [`tools/test_refresh_drift.py`](tools/test_refresh_drift.py),
run in [CI](.github/workflows/ci.yml) alongside a link-checker that keeps the
outbound links from rotting.

```bash
python -m pytest tools/ -q        # the refresh-drift refuse-or-write policy
```

---

Built by [Erik Hill](https://erikhill.dev) · MIT licensed.
