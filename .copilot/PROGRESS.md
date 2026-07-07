# Mentoring Match Agent - Progress Document

> **Last Updated:** 2026-06-04T00:04:00-07:00
> **Project Location:** `/Users/gcordido/Local Documents/Projects/2026/mentoring-match-agent`
> **GitHub Repo:** https://github.com/gcordido/mentoring-match-agent (private)
> **Live URL:** https://agreeable-sky-04ee0710f.7.azurestaticapps.net
> **Issues:** 2 open / 25 closed

---

## Project Overview

A multi-agent solution that automates mentor-mentee matching for an internship program. Mentees authenticate via Microsoft SSO, chat with a bot to provide their profile information, and receive their best mentor match.

**Tech Stack:** Python 3.11+ | **Azure AI Foundry Agent Service** | React + TypeScript (SPA) | Azure Static Web Apps | Cosmos DB

---

## Architecture Change Log

| Date | Change | Reason |
|------|--------|--------|
| 2026-01-30 | Migrated from custom Bot Framework orchestration to Azure AI Foundry Agent Service | Native multi-agent support, simpler architecture, built-in conversation memory |
| 2026-02-12 | Added App Service Bicep module + Entra ID app registration | Required for bot hosting and Bot Service authentication |
| 2026-02-12 | Updated Bot Service Bicep with tenant ID and dynamic messaging endpoint | SingleTenant bots require msaAppTenantId; endpoint now points to App Service |
| 2026-03-16 | Pivoted from Architecture A (Teams Bot) to Architecture B (Static Web App) | App Service VM quota blocked; SWA is serverless (no quota), fewer Azure resources (4 vs 5), browser-accessible, supports admin panel |
| 2026-03-19 | Created Azure AI Foundry Hub + Project | Required for Agent Service orchestrator; connected existing OpenAI resource |
| 2026-03-25 | UX redesign: purple theme, dark mode, react-markdown | HOLA brand styling, system dark mode with SVG toggle, markdown chat bubbles |
| 2026-03-25 | Removed auto-bootstrap on stage transitions | Users now see each agent's response before next stage; matching agent auto-starts via prompt |
| 2026-03-25 | Issue consolidation: 21→7 open issues | Closed duplicates (#5→#18, #19→#9), verified completed (#6, #8, #10-13, #16-17, #21-25) |
| 2026-05-18 | Replaced `SAMPLE_MENTORS` with CSV loader; seeded 91 real mentors into Cosmos | Unblocks E2E flow (#18 done → #9 ready); IDs are `mentor-{alias}` for idempotent re-seeds via upsert |
| 2026-05-14 | Migrated infra to new Foundry resource types | Replaced separate OpenAI + ML Hub/Project (`MachineLearningServices/workspaces`) with unified `CognitiveServices/accounts` (kind: AIServices, allowProjectManagement: true) + `/projects`. Deleted `openai.bicep`; single Foundry resource hosts both models and projects. |
| 2026-05-14 | Re-provisioned all Azure resources in `rg-mentoring` | Subscription transferred to new tenant (`edca8f7b`). Created new resource group, Foundry resource (`mentoring-match-foundry`), project, Cosmos DB, SWA. Re-deployed app via `azd deploy`. |
| 2026-05-14 | Ported RAI content safety policy to Foundry module | `mentoring-match-strict` policy (medium severity filters, prompt shield, XPIA, profanity) now in `aifoundry.bicep` |
| 2026-05-19 | Service-auth split from EasyAuth | `AZURE_CLIENT_ID`/`_SECRET` reserved for SWA user sign-in (bot app `91abd902-...`); new SP `mentoring-match-swa-sp` (`e3798706-...`) for Foundry/Cosmos via `AZURE_AI_SP_*` env vars. SWA Managed Functions can't acquire managed identity tokens (sandboxed runtime), hence SP. |
| 2026-05-20 | `CosmosRepository` honours `AZURE_AI_SP_*` | Mirrors orchestrator auth so writes (e.g., `save_mentee_profile`) succeed in production. |
| 2026-05-20 | Consent classifier hardened + confirmation gate before matching | Multi-word phrases ("sure thing", "no thanks") now match; LLM fallback no longer truncates "UNCLEAR". Profile→matching transition now prompts for explicit confirmation before the matching agent runs. |
| 2026-05-26 | Foundry **v2 agent stack** alongside v1 behind `USE_FOUNDRY_V2` flag | New `azure-ai-projects>=2.0` + OpenAI **Responses API** (conversations instead of threads, `responses.create` instead of runs polling, `create_version` + `PromptAgentDefinition` instead of `create_agent`). New `MentoringOrchestratorV2` mirrors v1 state machine but uses synchronous tool-call loop. Models switched: `gpt-5-mini` for intake + profile_builder, `gpt-5.2` for matching. v2 flag flipped on globally — v1 retained as instant rollback. |
| 2026-05-28 | Profile builder: one question at a time + never expose internal IDs | Replaced "ask 1-2 questions at a time" / "group related questions" with explicit single-question rule. Added ID-non-disclosure rule on both profile and matching agents. |
| 2026-06-01 → 2026-06-02 | **Match-notification emails** via Power Automate flow (4 iterations to land) | Iteration history: (1) static bearer plan abandoned. (2) User-Entra-auth tried — SWA strips `Authorization` header; (3) `/.auth/me` exposes no `access_token` by default; loginParameters scope change locked out login (reverted). (4) Path A (server-managed-identity) blocked — Power Automate Service has no app-only permissions, only delegated. (5) Cross-tenant SP attempted but `MisMatchingOAuthClaims` (flow tid 72f988…, our MI tid edca8f7b…); blocked by tenant separation + Microsoft tenant app-reg ban. (6) **Final: "Anyone with the URL"** flow trigger + `MATCH_EMAIL_FLOW_AUTH_MODE=none`. Daemon-thread POST, never blocks chat, `email_status`/`email_sent_at`/`email_error` audit trail on Match record. URL is a SAS-signed credential and is provably never logged. |
| 2026-06-02 | **Semantic match scoring** (`deterministic-v2`) | Cosine similarity replaces literal/token matching for `hobbies` + `mentoring_areas`; new `interesting_fact` factor (semantic-only) added at weight 0.10. Re-balanced weights still sum to 1.0. Embeddings (`text-embedding-3-small`, 1536d) precomputed at profile-save time and stored on Cosmos docs; in-process LRU cache; cosine math is pure-python. Fallback to v1 token matching when an embedding is missing. All existing mentors backfilled via `scripts/backfill_embeddings.py`. |
| 2026-06-02 | Mentor seed bumped to 104 (added Ricardo Saenz Barragan) | Surgical insert of one new CSV row — preserves the 103 existing mentor embeddings (no re-embed cost). Seed script default CSV path updated to `(1-104).csv` for future re-seeds. |
| 2026-06-02 | Weight rebalance: `interesting_fact` ↑ 0.10→0.15, `mentoring_areas` ↓ 0.15→0.10 | `interesting_fact` is the only fully-semantic factor and proved to be a high-signal differentiator in observed matches (often identical concepts across mentor/mentee). Sum still 1.0. No code changes elsewhere — `WEIGHTS` is the single source of truth. |
| 2026-06-02 | **EmbeddingClient: SP auth + log hardening** (bugfix) | Root cause of depressed prod match scores (~60-70% on near-perfect pairs): `EmbeddingClient.is_configured` required `AZURE_OPENAI_API_KEY`, but SWA has no key set — service auth is `AZURE_AI_SP_*` per the 2026-05-19 split. Failure was silent (`info` log + `except: pass` in `_populate_embeddings`). Fix: (a) honor `AZURE_AI_SP_*` via `ClientSecretCredential` + `get_bearer_token_provider`, with `DefaultAzureCredential` fallback (matches orchestrator / repository pattern). (b) Upgrade not-configured log from `info` → `warning`; (c) log warning on `_populate_embeddings` failure with `exc_info=True`; (d) one info line per successful save listing which embeddings were populated. Verified end-to-end in prod: same mentor/mentee pair jumped 59.7% → 89.4% after SP auth path was exercised. |
| 2026-06-02 | Removed temporary diagnostic endpoints | Deleted `/api/whoami`, `/api/diag`, `/api/diag_email` from `function_app.py` (all marked "TEMPORARY — remove before going public"). `whoami` had no auth gate at all and leaked the full admin email list; `diag` exposed env-var presence, stack traces, and full mentor record dumps; `diag_email` exposed AAD token claims (aud/iss/tid/appid). Also dropped unused `sys` / `Path` imports they were the only consumers of. Route count: 10 → 7 (chat, reset, health, dash_{mentors,mentees,matches,stats}). |
| 2026-06-03 | **Email flow payload redesign** (PR #48) | `src/flow/call.json` originally contained a meta-schema (schema-of-a-schema) — Power Automate's `triggerBody()?['emailBody']` always resolved to null, so users received empty match emails. Rewrote `_build_payload` to flat `{menteeEmail, mentorEmail, emailSubject, emailBody}` and rewrote `_build_body` as a `<br>`-based HTML fragment. Removed dead `DEFAULT_FROM` / `from_address` / `MATCH_EMAIL_FROM` config. Added redacted POST payload logging for future debugging. |
| 2026-06-03 | **Auto-run matching after profile save** (PR #49) | Profile agent used to save the profile then ask for a second confirmation before invoking the matching agent — unnecessary extra step that lengthened the questionnaire window. New `_run_matching_after_profile` helper in both orchestrators recursively calls `process_message("")` immediately after `save_mentee_profile` returns success. Detects swallowed agent errors (generic apology prefixes) and substitutes a clear retry hint. |
| 2026-06-03 | **Intent-based consent classifier** (PR #50) | Real example: user replied "Yup" and stayed stuck in intake because "Yup" wasn't in the keyword set. Replaced strict keyword matching with 4-layer permissive logic: (1) explicit decline → NO, (2) ambiguous/question → UNCLEAR, (3) permissive regex `_AFFIRM_PATTERN` + negation veto, (4) permissive LLM prompt biased to YES. Unclear-fallback message rewritten to explicitly request yes/no. Now accepts "yup", "yass", "mhm", "let's roll", "💯", etc. |
| 2026-06-04 | **Persist conversation state to Cosmos** (PR #51) | SWA Python workers recycle aggressively, wiping the orchestrators' in-memory per-user state (stage, mentee_id, thread/conv IDs). Mid-questionnaire users were silently bounced back to consent. Added new `conversations` container (partition `/userId`, 30-day TTL); mirrors state via `_hydrate_state` / `_persist_state` with read-through/write-through caching. Distinguishes Cosmos 404 (default to INTAKE) from transient errors (preserve cache — never silently reset). Centralised wipe in `_clear_user_state` (cache + Cosmos row) wired into `reset_thread`, successful `create_match`, and matched-mentee short-circuit so no PII lingers post-match. `STAGE_COMPLETE` is never persisted — the DB short-circuit re-derives 'already matched' from the mentee document. v1 `_user_threads` refactored from `AgentThread` objects to thread *ID* strings (JSON-serialisable). 165 tests passing. |

---

## Completed Tasks ✅

### Phase 1: Project Setup & Infrastructure Templates
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Create project folder structure | ✅ Done | 2026-01-24 | `/Local Documents/projects/2026/mentoring-match-agent` |
| Initialize Python project (pyproject.toml) | ✅ Done | 2026-01-24 | Updated 2026-01-30 for agent-framework |
| Create README.md | ✅ Done | 2026-01-24 | Basic documentation |
| Create .gitignore | ✅ Done | 2026-01-24 | Python + Azure patterns |
| Create .env.example | ✅ Done | 2026-01-24 | Updated 2026-01-30 for Foundry |
| Create azure.yaml (azd config) | ✅ Done | 2026-01-24 | Azure Developer CLI configuration |
| Create Bicep templates | ✅ Done | 2026-01-24 | main.bicep + modules for OpenAI, CosmosDB, Bot Service |
| Create virtual environment | ✅ Done | 2026-01-24 | Python 3.11.14, `.venv/` directory |
| Install dependencies | ✅ Done | 2026-01-30 | agent-framework-core + azure-ai installed |
| Create GitHub repo | ✅ Done | 2026-01-30 | https://github.com/gcordido/mentoring-match-agent (private) |

### Phase 2: Data Layer
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Design Pydantic models | ✅ Done | 2026-01-24 | `src/data/models.py` - MentorProfile, MenteeProfile, Match |
| Implement Cosmos DB repository | ✅ Done | 2026-01-24 | `src/data/repository.py` - CRUD operations |
| Create seed data | ✅ Done | 2026-01-24 | `src/data/seed.py` - 5 sample mentors |

### Phase 3: Agent Development (Legacy - Custom)
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Implement Intake Agent | ✅ Done | 2026-01-24 | `src/agents/intake.py` - **LEGACY** |
| Implement Profile Builder Agent | ✅ Done | 2026-01-24 | `src/agents/profile_builder.py` - **LEGACY** |
| Implement Matching Agent | ✅ Done | 2026-01-24 | `src/agents/matching.py` - **LEGACY** |
| Custom Orchestrator | ✅ Done | 2026-01-24 | `src/bot/orchestrator.py` - **LEGACY** |

### Phase 3b: Agent Development (Foundry Agent Service) 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Create agent prompts | ✅ Done | 2026-01-30 | `src/foundry_agents/prompts.py` |
| Create Cosmos DB tools | ✅ Done | 2026-01-30 | `src/foundry_agents/tools.py` |
| Create Foundry Orchestrator | ✅ Done | 2026-01-30 | `src/foundry_agents/orchestrator.py` |
| Update Bot adapter | ✅ Done | 2026-01-30 | `src/bot/bot.py` - thin adapter |
| Update app entry point | ✅ Done | 2026-01-30 | `src/bot/app.py` - lifecycle hooks |

### Phase 5: Architecture B — Static Web App Pivot 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Create SWA Bicep module | ✅ Done | 2026-03-16 | `infra/modules/staticwebapp.bicep` (Standard tier) |
| Update main.bicep | ✅ Done | 2026-03-16 | Removed appservice + botservice, added SWA module |
| Update azure.yaml | ✅ Done | 2026-03-16 | Services: web (staticwebapp) + api (function) |
| Create Azure Functions API | ✅ Done | 2026-03-16 | `src/api/` — chat, reset, health endpoints |
| Scaffold React+TS frontend | ✅ Done | 2026-03-16 | `frontend/` — Vite + React + TypeScript |
| Configure MSAL.js auth | ✅ Done | 2026-03-16 | `frontend/src/auth/` — Entra ID integration |
| Build chat UI | ✅ Done | 2026-03-16 | `frontend/src/components/` — ChatView + LoginPage |
| Create staticwebapp.config.json | ✅ Done | 2026-03-16 | Routes, auth, API proxy, SPA fallback |
| Fix main.parameters.json | ✅ Done | 2026-03-17 | Removed stale Bot Service params, added aiProjectConnectionString |
| Fix Python imports for deployment | ✅ Done | 2026-03-17 | Relative `..data` → absolute `data` in tools.py; removed `src/api/__init__.py` |
| Combine azd services | ✅ Done | 2026-03-17 | Single `web` service with prepackage hook builds frontend + copies API |
| Provision SWA via `azd up` | ✅ Done | 2026-03-17 | `swa-7ixoc6nkkn3ho` at `agreeable-sky-04ee0710f.7.azurestaticapps.net` (hostname rotated post-redeploy) |
| Fix main.parameters.json | ✅ Done | 2026-03-17 | Removed stale Bot Service params, added aiProjectConnectionString |
| Fix Python imports for deployment | ✅ Done | 2026-03-17 | Relative `..data` → absolute `data` in tools.py; removed `src/api/__init__.py` |
| Combine azd services | ✅ Done | 2026-03-17 | Single `web` service with prepackage hook builds frontend + copies API |
| Configure Entra ID for SWA | ✅ Done | 2026-03-17 | Redirect URI + AZURE_CLIENT_ID + AZURE_CLIENT_SECRET app settings |
| Deploy frontend to SWA | ✅ Done | 2026-03-17 | Frontend serving at SWA endpoint (HTTP 200) |
| Fix SWA managed functions 404 | ✅ Done | 2026-03-17 | Added postdeploy hook with `--api-language python --api-version 3.11`; lazy imports in function_app.py |
| Fix Entra ID login | ✅ Done | 2026-03-17 | Changed to multi-tenant, enabled ID token issuance, added Graph User.Read permission |
| Replace MSAL.js with SWA auth | ✅ Done | 2026-03-17 | Removed `@azure/msal-browser`/`@azure/msal-react`; frontend now uses `/.auth/me` + `/.auth/login/aad` |
| Add @microsoft.com domain check | ✅ Done | 2026-03-17 | API layer checks `X-MS-CLIENT-PRINCIPAL` email domain; returns 403 for non-Microsoft accounts |

### Phase 8: UX Redesign 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| HOLA brand UI redesign | ✅ Done | 2026-03-25 | Purple theme (#6856ac), CSS variables, login page branding |
| Dark mode (system + toggle) | ✅ Done | 2026-03-25 | `prefers-color-scheme` default, SVG sun/moon toggle, localStorage persist |
| React-markdown chat bubbles | ✅ Done | 2026-03-25 | Assistant messages render with markdown formatting |
| Remove auto-bootstrap | ✅ Done | 2026-03-25 | Stage transitions no longer auto-fire next agent; user sees current response first |
| Profile builder bullet lists | ✅ Done | 2026-03-25 | Business functions and mentoring areas as markdown bullet lists |
| Clean match output | ✅ Done | 2026-03-25 | Removed confidence score display, replaced next steps with warm congratulations |
| Re-provision agents | ✅ Done | 2026-03-25 | All 3 agents recreated with updated prompts |

### Phase 4: Testing
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Create matching tests | ✅ Done | 2026-01-24 | `tests/test_matching.py` - 3 tests |
| Run test suite | ✅ Done | 2026-01-24 | **3/3 tests passing** |
| Fix Pydantic deprecation warnings | ✅ Done | 2026-01-24 | Updated to model_config |

### Phase 9: Real Mentor Data Seeding 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Replace SAMPLE_MENTORS with CSV loader | ✅ Done | 2026-05-18 | `src/data/seed.py` parses SOMOS 2026 Mentor Sign Up CSV; path overridable via `MENTORS_CSV_PATH` |
| Grant Cosmos Data Contributor RBAC to local user | ✅ Done | 2026-05-18 | Built-in role `00000000-0000-0000-0000-000000000002` assigned to `gcordido@microsoft.com` on `cosmos-7ixoc6nkkn3ho` |
| Seed Cosmos DB with real mentors | ✅ Done | 2026-05-18 | 91/91 mentors seeded initially; now 104 (incl. all with semantic embeddings as of 2026-06-02); closes #18 |

### Phase 6: Credentials & AI Foundry
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Create Azure AI Foundry resource | ✅ Done | 2026-03-19 | `mentoring-match-foundry` (kind=`AIServices`) in `rg-mentoring` (eastus2). Consolidates OpenAI + Foundry into a single resource (newer pattern, no separate Hub) |
| Create Azure AI Foundry Project | ✅ Done | 2026-03-19 | `mentoring-match-project` under `mentoring-match-foundry` |
| Deploy gpt-5.2 model | ✅ Done | — | Deployment name `gpt-5.2`, version `2025-12-11`, RAI policy `Microsoft.DefaultV2` (to be replaced with custom `mentoring-match-strict`) |
| Set AZURE_AI_PROJECT_CONNECTION_STRING | ✅ Done | — | Current value: `https://mentoring-match-foundry.services.ai.azure.com/api/projects/mentoring-match-project` (new endpoint-style format, not legacy 4-part) |
| Create .env file | ✅ Done | 2026-03-19 | Populated with Cosmos, OpenAI, AI Foundry endpoints |
| Update .env.example | ✅ Done | 2026-03-19 | Removed legacy Bot Framework vars, aligned with SWA |
| Update local.settings.json | ✅ Done | 2026-03-19 | Filled with real endpoint values |
| Verify all endpoints | ✅ Done | 2026-05-19 | `/api/health` → HTTP 200 at `https://agreeable-sky-04ee0710f.7.azurestaticapps.net` |

### Phase 7: SDK Migration (azure-ai-agents) 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Remove dead dependencies | ✅ Done | 2026-03-19 | Removed `agent-framework-core`, `agent-framework-azure-ai` from requirements.txt + pyproject.toml |
| Update SDK packages | ✅ Done | 2026-03-19 | Replaced `azure-ai-projects` with `azure-ai-agents>=1.0.0` |
| Rewrite orchestrator.py | ✅ Done | 2026-03-19 | Migrated to `AgentsClient` API: sync methods, `FunctionToolDefinition`, `ConnectedAgentToolDefinition`, connection string parsing |
| Update orchestrator_factory.py | ✅ Done | 2026-03-19 | Sync singleton with `threading.Lock` |
| Update function_app.py | ✅ Done | 2026-03-19 | All handlers converted to sync |
| Assign RBAC roles | ✅ Done | 2026-03-19 | SWA identity: Azure AI Developer (hub+project), Cosmos DB Data Contributor, OpenAI User |
| Deploy and verify | ✅ Done | 2026-03-19 | `/api/health` 200, auth enforced, 3/3 tests pass, clean requirements |

### Phase 10: Foundry v2 Agent Stack (Responses API) 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Research v2 (azure-ai-projects 2.0 + Responses API) | ✅ Done | 2026-05-26 | Conversations replace threads, responses replace runs polling, `create_version` + `PromptAgentDefinition` replace `create_agent`. Classic stack retires 2027-03-31. |
| New Foundry project `mentoring-v2` | ✅ Done | 2026-05-26 | Sibling project under existing `mentoring-match-foundry` (account already kind=AIServices). |
| `orchestrator_v2.py` with synchronous tool-call loop | ✅ Done | 2026-05-26 | Mirrors v1 state machine. Reuses `MentorTools` dispatcher; preserves stage-transition side effects on `save_mentee_profile` + `create_match`. |
| `USE_FOUNDRY_V2` feature flag in `orchestrator_factory.py` | ✅ Done | 2026-05-26 | Default off; flipped on globally 2026-05-28. v1 kept as instant rollback. |
| Provision v2 agents via `scripts/provision_agents_v2.py` | ✅ Done | 2026-05-26 | `intake-agent-v2`, `profile-builder-v2`, `matching-agent-v2` (hyphens — v2 API rejects underscores). |
| Model split | ✅ Done | 2026-05-26 | `gpt-5-mini` for intake + profile_builder (cheap classifier / Q&A), `gpt-5.2` for matching (multi-step reasoning). |
| Tests | ✅ Done | 2026-05-26 | 25 new tests, full suite 103/103 → green after v2. |
| Production cutover | ✅ Done | 2026-05-26 | `USE_FOUNDRY_V2=true` on SWA. v1 traffic = 0. |
| Profile builder prompt tightening | ✅ Done | 2026-05-28 | Exactly one question per turn; never expose internal IDs (commit `d2ae527`). Re-versioned both agents in Foundry portal. |

### Phase 11: Match-Notification Emails (Power Automate flow) 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| `Match` model: `email_status` / `email_sent_at` / `email_error` | ✅ Done | 2026-06-01 | Backward-compatible defaults; Cosmos schemaless so no migration. |
| `repository.update_match_email_status` | ✅ Done | 2026-06-01 | Best-effort patch from background thread; swallows missing-match errors. |
| `MatchEmailService` (daemon-thread POST + status write-back) | ✅ Done | 2026-06-01 | Fire-and-forget — never blocks chat. URL + token redacted from all error paths (3 tests lock this in). |
| Initial user-Entra-auth attempt | ❌ Blocked | 2026-06-01 | SWA Managed Functions strip `Authorization`; `/.auth/me` has no `access_token`; adding loginParameters scope locked out login (reverted). |
| Managed-identity (Path A) attempt | ❌ Blocked | 2026-06-02 | Power Automate Service exposes only delegated permissions — no app-only token possible. |
| Cross-tenant SP attempt | ❌ Blocked | 2026-06-02 | Flow tid (`72f988…` Microsoft corp) ≠ SWA tid (`edca8f7b…`); `MisMatchingOAuthClaims`. Tenant separation + Microsoft tenant blocks app-reg creation. |
| **Final: `MATCH_EMAIL_FLOW_AUTH_MODE=none` + Anyone-with-URL flow trigger** | ✅ Done | 2026-06-02 | SAS-signed URL acts as the credential. All four flow-config env vars (`url`, `audience`, `from`, `auth_mode`) re-read on every send so SWA app-settings changes take effect without worker recycle. |
| Frontend redaction of dead user-token plumbing | ✅ Done | 2026-06-02 | Removed `/.auth/me` cache + `X-User-AAD-Token` header (server-side handles auth now). |
| Tests | ✅ Done | 2026-06-02 | 19 email tests covering every status branch, URL/token redaction, auth-mode toggle. Full suite 124/124. |
| Production deploy + live-test | ✅ Done | 2026-06-02 | Email arrives at both mentee + mentor in `To:` line; `email_status=sent` written to Cosmos. |

### Phase 12: Semantic Match Scoring (`deterministic-v2`) 🆕
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Deploy `text-embedding-3-small` on Foundry account | ✅ Done | 2026-06-02 | 1536d, GlobalStandard 50 capacity, alongside `gpt-5.2` + `gpt-5-mini`. |
| `Mentor/MenteeProfile`: add `hobbies_embedding`, `mentoring_areas_embedding`, `interesting_fact_embedding` | ✅ Done | 2026-06-02 | All `Optional[list[float]]`, backward-compatible. |
| `EmbeddingClient` (lazy AzureOpenAI, in-process LRU, cosine_similarity with FP clamping) | ✅ Done | 2026-06-02 | `src/foundry_agents/embeddings.py`. Falls back gracefully if `AZURE_OPENAI_*` env unset. |
| `scoring.py` bumped to `deterministic-v2` | ✅ Done | 2026-06-02 | Semantic cosine for `hobbies`/`mentoring_areas` with fallback to v1 token logic when embedding missing. New `interesting_fact` factor (semantic-only). Re-balanced weights still sum to 1.0: business_function 0.25, hobbies 0.20, location 0.15, mentoring_areas 0.15, personal_connection 0.10, interesting_fact 0.10, education 0.05. Semantic floor 0.30 + linear stretch to 0.95 so noise doesn't get free points. |
| `tools.save_mentee_profile` auto-embeds on save | ✅ Done | 2026-06-02 | Best-effort: embedding failure never blocks profile save. |
| `scripts/backfill_embeddings.py` for existing data | ✅ Done | 2026-06-02 | Idempotent — skips records with all 3 fields populated unless `--force`. |
| Backfill all existing mentors | ✅ Done | 2026-06-02 | 103/103 mentors embedded successfully. |
| Add mentor #104 (Ricardo Saenz Barragan) | ✅ Done | 2026-06-02 | Surgical insert preserving existing embeddings. **Current count: 104 mentors, all with embeddings.** |
| Tests | ✅ Done | 2026-06-02 | +26 new (15 embeddings + 11 semantic scoring). Full suite 150/150. |
| Production deploy | ✅ Done | 2026-06-02 | PR #43 + #44 merged, CI green, `/api/health` 200. Next match uses semantic scoring. |

---

## Pending Tasks 🔲

### Open Issues
| Issue | Priority | Notes |
|-------|----------|-------|
| [#20](https://github.com/gcordido/mentoring-match-agent/issues/20) Epic: Configurable matching platform | Low | Not started. Multi-program config (mentoring / coffee-chat / networking), Jinja2 prompts, configurable weights & pre-filters. Largest remaining piece of work. |
| [#31](https://github.com/gcordido/mentoring-match-agent/issues/31) Content handling for consent responses | Medium | Partially addressed 2026-05-20 (multi-word phrases, robust LLM fallback). Remaining: Azure AI Content Safety for hostile input, broader multilingual support, emoji-only handling. |

### Untracked Follow-ups
| Task | Priority | Notes |
|------|----------|-------|
| Email notifications on match | ✅ Done | Shipped 2026-06-02 via Power Automate flow + server-side POST. See Phase 11. |
| Remove `/api/diag` endpoint | **High** (pre-public) | Leaks env-var presence + stack traces. See `src/api/function_app.py`. |
| Rotate SP secret `e3798706-...` | High | Secret was emitted in tool output during 2026-05-19 troubleshooting. |
| Restore `azd provision` cleanly | Medium | `AZURE_AI_SP_*` + `AZURE_CLIENT_ID/SECRET` are currently set imperatively via `az staticwebapp appsettings set`. Bicep/azd hook should set them so a clean re-provision works. |

### Closed Issues (Verified ✅)
| Issue | Closed | Notes |
|-------|--------|-------|
| [#1](https://github.com/gcordido/mentoring-match-agent/issues/1) azd init | 2026-02-04 | |
| [#2](https://github.com/gcordido/mentoring-match-agent/issues/2) azd up | — | All resources deployed |
| [#3](https://github.com/gcordido/mentoring-match-agent/issues/3) Entra ID registration | — | |
| [#4](https://github.com/gcordido/mentoring-match-agent/issues/4) .env credentials | — | |
| [#5](https://github.com/gcordido/mentoring-match-agent/issues/5) Seed mentors | — | Duplicate of #18 |
| [#6](https://github.com/gcordido/mentoring-match-agent/issues/6) Verify containers | — | |
| [#7](https://github.com/gcordido/mentoring-match-agent/issues/7) Update tests for Foundry agents | 2026-05-20 | 60 tests passing across `test_tools.py`, `test_orchestrator.py`, `test_api.py` |
| [#8](https://github.com/gcordido/mentoring-match-agent/issues/8) Bot Emulator test | — | Superseded by SWA architecture |
| [#9](https://github.com/gcordido/mentoring-match-agent/issues/9) End-to-end conversation test | 2026-05-20 | Full SWA flow verified in production: login → consent → profile → confirmation → match |
| [#10-13](https://github.com/gcordido/mentoring-match-agent/issues/10) Teams integration | — | Superseded by SWA architecture |
| [#14](https://github.com/gcordido/mentoring-match-agent/issues/14) Admin documentation | 2026-05-20 | `docs/admin-guide.md` |
| [#15](https://github.com/gcordido/mentoring-match-agent/issues/15) User guide for mentees | 2026-05-20 | `docs/user-guide.md` |
| [#16](https://github.com/gcordido/mentoring-match-agent/issues/16) Remove legacy code | — | |
| [#17](https://github.com/gcordido/mentoring-match-agent/issues/17) SDK migration | — | `azure-ai-agents` 1.0.0+ |
| [#18](https://github.com/gcordido/mentoring-match-agent/issues/18) Seed real mentors | 2026-05-18 | 91 SOMOS/HOLA mentors |
| [#19](https://github.com/gcordido/mentoring-match-agent/issues/19) SWA e2e test | — | Consolidated into #9 |
| [#21](https://github.com/gcordido/mentoring-match-agent/issues/21) Content Safety | — | Handled at OpenAI deployment level |
| [#22](https://github.com/gcordido/mentoring-match-agent/issues/22) Polling timeout | — | 90s timeout + run cancellation |
| [#23](https://github.com/gcordido/mentoring-match-agent/issues/23) Prompt injection | — | `_INJECTION_GUARD` on all prompts |
| [#24](https://github.com/gcordido/mentoring-match-agent/issues/24) Mentee ID passing | — | Explicit context injection |
| [#25](https://github.com/gcordido/mentoring-match-agent/issues/25) Anonymous fallback | — | Returns 401 without auth |
| [#27](https://github.com/gcordido/mentoring-match-agent/issues/27) Admin dashboard | 2026-05-20 | `/api/admin/{mentors,mentees,matches,stats}` + frontend |

---

## Next Immediate Action

**Status:** all major shipped work is live in production (Foundry v2, match emails actually delivering content, semantic scoring, 104 mentors with embeddings, permissive consent, auto-matching after profile save, durable conversation state).

**Remaining hygiene before going wider:**
1. Decide on stance for the orphaned `MATCH_EMAIL_SP_*` SWA app settings (they were set during the cross-tenant SP attempt, are now unused with `MATCH_EMAIL_FLOW_AUTH_MODE=none`). Currently deleted via `az staticwebapp appsettings delete` 2026-06-02 — verify they stay deleted.
2. Rotate the SP secret for `mentoring-match-swa-sp` (`e3798706-...`) and update `AZURE_AI_SP_CLIENT_SECRET` on the SWA.
3. Bake `AZURE_AI_SP_*` and EasyAuth credentials into Bicep / azd post-provision hook so `azd up` from scratch produces a working deployment without manual `az staticwebapp appsettings set`.
4. Delete v1 orchestrator (`src/foundry_agents/orchestrator.py`) + drop `azure-ai-agents` dep + delete the 3 classic agents in the old project. v2 has been serving prod since 2026-05-26 with no regressions. (Note: PR #51 added Cosmos-state persistence to v1 too in case rollback is ever needed — safe to delete now.)
5. Verify the new `conversations` container is created in production (`azd provision` or manual Bicep deploy) — PR #51 added it but it must exist before the first prod write or upserts will 404.

**Then:** Tackle [#31](https://github.com/gcordido/mentoring-match-agent/issues/31) (content safety for consent inputs) or kick off [#20](https://github.com/gcordido/mentoring-match-agent/issues/20) (configurable matching platform epic).

---

## In-Person Event Matcher (one-time-use branch) 🆕

| Date | Change | Notes |
|------|--------|-------|
| 2026-07-07 | `CosmosRepository` container names made configurable | New optional constructor args (`mentors_container_name`, `mentees_container_name`, `matches_container_name`, `conversations_container_name`) + matching env vars (`MENTORS_CONTAINER_NAME`, etc.), all defaulting to today's hard-coded names. `main`/production behavior is unchanged — this only matters when the env vars are set. |
| 2026-07-07 | New `event_mentors` / `event_mentees` / `event_matches` / `event_conversations` Cosmos containers | Created directly via `az cosmosdb sql container create` in the existing `cosmos-7ixoc6nkkn3ho` account/`mentoring` database (also added to `infra/modules/cosmosdb.bicep` for reproducibility). Purely additive — production containers (`mentors`, `mentees`, `matches`, `conversations`) untouched. |
| 2026-07-07 | `scripts/seed_event_mentors.py` | One-off loader for the event's curated mentor CSV (a brand-new group of mentors, not a subset of the 104 program mentors) into `event_mentors`, computing the same embeddings used by production scoring. |
| 2026-07-07 | Branch `feature/in-person-event-matcher` | Mentees still go through the full SSO + chat questionnaire; only the mentor pool being matched changes (via the container-name env vars above). Deployed as an isolated **SWA PR preview environment** — production `main` is never touched. Algorithm in `scoring.py` is unmodified. |

**Deploying the event preview:** open a PR from `feature/in-person-event-matcher` into `main` (existing `.github/workflows/deploy-swa.yml` already builds PR preview environments). Then set the preview environment's app settings to point at the event containers, e.g.:
```
az staticwebapp appsettings set \
  --name <STATIC_WEB_APP_NAME> \
  --environment-name <preview-env-name> \
  --setting-names \
    MENTORS_CONTAINER_NAME=event_mentors \
    MENTEES_CONTAINER_NAME=event_mentees \
    MATCHES_CONTAINER_NAME=event_matches \
    CONVERSATIONS_CONTAINER_NAME=event_conversations
```
Seed mentors first: `python scripts/seed_event_mentors.py --csv /path/to/event_mentors.csv`.

**Teardown after the event:** close the PR without merging (preview environment is torn down automatically), then delete the `event_*` containers with `az cosmosdb sql container delete` (or remove the resources from `infra/modules/cosmosdb.bicep` and redeploy) — production data is never at risk since it lives in separate containers.

---

## Files Created

```
mentoring-match-agent/
├── .env.example
├── .gitignore
├── azure.yaml                      # Updated: web (SWA) + api (managed functions)
├── pyproject.toml                   # Updated: azure-functions replaces botbuilder
├── README.md
├── frontend/                        # 🆕 React + TypeScript SPA
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   ├── staticwebapp.config.json     # SWA routes, auth, API proxy
│   └── src/
│       ├── main.tsx                 # MSAL Provider setup
│       ├── App.tsx                  # Auth-gated routing
│       ├── api.ts                   # API client (chat, reset)
│       ├── auth/
│       │   ├── index.ts
│       │   ├── msalConfig.ts        # Entra ID config
│       │   └── useAuth.ts           # Auth hook
│       └── components/
│           ├── ChatView.tsx          # Chat interface
│           ├── ChatView.css
│           └── LoginPage.tsx         # Login page
├── infra/
│   ├── abbreviations.json
│   ├── main.bicep                   # Updated: SWA module replaces App Service + Bot Service
│   ├── main.parameters.json
│   └── modules/
│       ├── staticwebapp.bicep       # 🆕 Static Web App (Standard tier)
│       ├── aifoundry.bicep          # 🆕 Foundry resource + project + RAI policy + model deployment
│       ├── cosmosdb.bicep
│       └── rbac.bicep               # RBAC for SWA managed identity
├── src/
│   ├── api/                         # 🆕 SWA Managed API (Azure Functions)
│   │   ├── __init__.py
│   │   ├── function_app.py          # HTTP routes: /api/chat, /api/reset, /api/health
│   │   ├── orchestrator_factory.py  # Singleton orchestrator lifecycle
│   │   ├── host.json
│   │   ├── local.settings.json
│   │   └── requirements.txt
│   ├── foundry_agents/              # ✅ Unchanged — reused by API layer
│   │   ├── __init__.py
│   │   ├── orchestrator.py
│   │   ├── prompts.py
│   │   └── tools.py
│   ├── bot/                         # LEGACY (kept on main branch)
│   │   ├── __init__.py
│   │   ├── app.py
│   │   ├── bot.py
│   │   ├── orchestrator.py
│   │   └── requirements.txt
│   ├── data/                        # ✅ Unchanged — reused by API layer
│   │   ├── __init__.py
│   │   ├── models.py
│   │   ├── repository.py
│   │   └── seed.py                  # Loads mentors from SOMOS CSV (MENTORS_CSV_PATH env var)
│   └── utils/
│       └── __init__.py
└── tests/
    ├── __init__.py
    └── test_matching.py
```

---

## Key Decisions Made

1. **Architecture Migration (2026-01-30):** Moved from custom Bot Framework orchestration to Azure AI Foundry Agent Service
2. **Connected Agents Pattern:** Orchestrator delegates to Intake, Profile Builder, and Matching agents
3. **Tools-based Integration:** Cosmos DB operations exposed as agent tools
4. **Thin Bot Adapter:** Bot Framework only handles Teams channel routing
5. **Matching Weights:** Skills 30%, Career 25%, Personality 25%, Availability 15%, Capacity 5%
6. **Single Best Match:** Returns one mentor, not ranked list

---

## Known Issues / Considerations

1. **Agent Framework Preview:** `agent-framework` SDK may have breaking changes
2. **Mentor Onboarding:** No admin interface yet for adding mentors (only seed script)
3. **Email Extraction:** Teams SSO email extraction needs testing with real Teams environment
4. **Legacy Code:** `src/agents/` and `src/bot/orchestrator.py` kept for reference, can be removed later
5. **RESOLVED:** SDK migration completed — orchestrator now uses stable `azure-ai-agents` 1.0.0+ API
6. **OpenAI Connection Auth:** OpenAI connection in AI Foundry hub was created with API key auth — may need to switch to managed identity for production
7. **RESOLVED:** Dead dependencies removed from `requirements.txt` and `pyproject.toml`
8. **SWA Managed Identity RBAC:** System-assigned identity enabled (principal `1e2d38d0-6c57-46b9-94b7-a5948b6618e2`) but no RBAC roles assigned yet. Needs roles on AI Foundry project, Cosmos DB, and OpenAI resource.
9. **azd deploy Gap:** azd deploy doesn't auto-push AZURE_AI_PROJECT_CONNECTION_STRING to SWA app settings — was set manually via az staticwebapp appsettings set
10. **⚠️ PRE-SHIP: Remove `/api/debug-auth` endpoint** from `src/api/function_app.py` before production. It exposes auth claims, env var presence, and principal details to any authenticated user. Useful during development only.
11. **No Content Safety Filters:** Agents are created without Azure AI Content Safety policies. Must configure before production. ([#21](https://github.com/gcordido/mentoring-match-agent/issues/21))
12. **No Run Timeout:** `process_message()` polling loop has no timeout — can hang indefinitely. ([#22](https://github.com/gcordido/mentoring-match-agent/issues/22))
13. **Prompt Injection Vulnerability:** Agent prompts lack injection resistance instructions. ([#23](https://github.com/gcordido/mentoring-match-agent/issues/23))
14. **Mentee ID Hallucination:** Matching agent relies on parsing mentee_id from thread history rather than explicit context. ([#24](https://github.com/gcordido/mentoring-match-agent/issues/24))
15. **Anonymous Thread Sharing:** API falls back to user_id="anonymous" if X-MS-CLIENT-PRINCIPAL-ID header is missing. ([#25](https://github.com/gcordido/mentoring-match-agent/issues/25))

---

## Quick Commands

```bash
# Navigate to project
cd "/Users/gcordido/Local Documents/projects/2026/mentoring-match-agent"

# Activate virtual environment
source .venv/bin/activate

# Install/update dependencies (includes agent-framework)
pip install -e ".[dev]"

# Run tests
pytest tests/

# Start local bot
python -m src.bot.app

# Deploy to Azure
azd up

# Seed mentors (after deployment)
python -m src.data.seed
```

---

## Recent Milestone

**COMPLETED: Phase 12 — Semantic match scoring + mentor #104 (2026-06-02)**

- Deployed `text-embedding-3-small` on Foundry account `mentoring-match-foundry`.
- New `MatchEmailService` is fire-and-forget on a daemon thread; URL + tokens never logged.
- Scoring engine bumped to `deterministic-v2`: cosine similarity for `hobbies` + `mentoring_areas`; new `interesting_fact` factor (semantic-only, weight 0.10). All weights still sum to 1.0.
- Backfilled all existing mentors (1536d embeddings on all 3 fields).
- Added mentor #104 (Ricardo Saenz Barragan) with surgical insert (preserved existing embeddings).
- Tests: 150/150. Live in production.

**COMPLETED: Phase 11 — Match-notification emails (2026-06-02)**

- 6-iteration journey landing on Power Automate `Anyone-with-URL` flow trigger + server-side POST.
- Daemon-thread architecture so the "you're matched" message returns to the user with zero added latency.
- Failed-email audit trail in Cosmos (`email_status`, `email_sent_at`, `email_error`) — admin can list `failed` rows and manually resend.
- All flow-config env vars are re-read on every send (no warm-worker staleness).

**COMPLETED: Phase 10 — Foundry v2 agent stack (2026-05-26)**

- Migrated to `azure-ai-projects>=2.0` + OpenAI Responses API behind `USE_FOUNDRY_V2` flag, then flipped live.
- Models: `gpt-5-mini` for intake + profile builder, `gpt-5.2` for matching.
- Profile builder retrained: exactly one question per turn, never echoes internal IDs.
- v1 orchestrator retained as instant rollback (zero v1 traffic since 2026-05-26).

**COMPLETED: Issue #18 — Seed Cosmos DB with real mentors (2026-05-18, updated 2026-06-02)**

- Replaced `SAMPLE_MENTORS` with a CSV loader in `src/data/seed.py`
- Source: `SOMOS Mentorship Program - 2026 Mentor Sign Up (1-104).csv` (Desktop, overridable via `MENTORS_CSV_PATH`)
- Granted `gcordido@microsoft.com` the Cosmos DB Built-in Data Contributor role on `cosmos-7ixoc6nkkn3ho`
- **Current count: 104 mentors**, all with 1536-dim semantic embeddings
- Stable IDs (`mentor-{alias}`) + upsert make re-seeds idempotent

**COMPLETED: Issue #17 — SDK migration to azure-ai-agents (2026-03-19)**

The orchestrator has been fully rewritten for the stable `azure-ai-agents` SDK:
- `AgentsClient` replaces `AIProjectClient`
- All methods are now synchronous
- Tool definitions use proper model objects
- RBAC roles assigned to SWA managed identity
- Deployed and verified: `/api/health` returns 200, auth enforced on `/api/chat`

**Next:** Test end-to-end chat flow (login → send message → get agent response).
The orchestrator should now initialize successfully. If `/api/chat` still returns errors after auth, check Application Insights for runtime errors.

**Deployed resources (in `rg-mentoring`, eastus2, subscription `ai-team`):**
- Cosmos DB: `cosmos-7ixoc6nkkn3ho` → `https://cosmos-7ixoc6nkkn3ho.documents.azure.com:443/`
- Azure AI Foundry (AIServices): `mentoring-match-foundry` → `https://mentoring-match-foundry.cognitiveservices.azure.com/`
  - Deployment: `gpt-5.2`, version `2025-12-11`, current RAI policy `Microsoft.DefaultV2`
- AI Foundry Project: `mentoring-match-project` (under `mentoring-match-foundry`)
  - Project endpoint: `https://mentoring-match-foundry.services.ai.azure.com/api/projects/mentoring-match-project`
- Static Web App: `swa-7ixoc6nkkn3ho` → `https://agreeable-sky-04ee0710f.7.azurestaticapps.net`
  - Frontend: ✅ Serving (HTTP 200)
  - API (managed functions): ✅ `/api/health` returning HTTP 200 (verified 2026-05-19)

> **Note on architecture change:** Earlier versions of this doc referenced a separate `oai-7ixoc6nkkn3ho` Azure OpenAI account, an `mentoring-match-hub` AI Foundry Hub, and the SWA hostname `icy-stone-09d17cd0f.1.azurestaticapps.net`. Those were superseded by the unified `mentoring-match-foundry` AIServices resource. The SWA hostname rotated to `agreeable-sky-04ee0710f.7.azurestaticapps.net` after a redeploy.

**Entra ID App Registration:**
- Display Name: `mentoring-match-bot-dev`
- App ID: `0eb453eb-8e2d-4a4e-9ae2-c607fddc492e`
- Tenant ID: `717acbfa-5ca9-4725-ae98-de0406a99e1a`
- Redirect URIs: `/.auth/login/aad/callback` + base URL
- Sign-in audience: `AzureADMultipleOrgs` (multi-tenant)
- ID token issuance: enabled
- API permissions: Microsoft Graph `User.Read` (admin consent granted)
- Client secret: stored as SWA app setting `AZURE_CLIENT_SECRET`
