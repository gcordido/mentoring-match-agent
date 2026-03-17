# Mentoring Match Agent - Progress Document

> **Last Updated:** 2026-03-17T22:55:00Z
> **Project Location:** `/Users/gcordido/Local Documents/Projects/2026/mentoring-match-agent`
> **GitHub Repo:** https://github.com/gcordido/mentoring-match-agent (private)
> **Issues:** 16 open issues created from pending tasks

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
| Provision SWA via `azd up` | ✅ Done | 2026-03-17 | `swa-7ixoc6nkkn3ho` at `icy-stone-09d17cd0f.1.azurestaticapps.net` |
| Configure Entra ID for SWA | ✅ Done | 2026-03-17 | Redirect URI + AZURE_CLIENT_ID + AZURE_CLIENT_SECRET app settings |
| Deploy frontend to SWA | ✅ Done | 2026-03-17 | Frontend serving at SWA endpoint (HTTP 200) |
| Fix SWA managed functions 404 | ✅ Done | 2026-03-17 | Added postdeploy hook with `--api-language python --api-version 3.11`; lazy imports in function_app.py |
| Fix Entra ID login | ✅ Done | 2026-03-17 | Changed to multi-tenant, enabled ID token issuance, added Graph User.Read permission |
| Replace MSAL.js with SWA auth | ✅ Done | 2026-03-17 | Removed `@azure/msal-browser`/`@azure/msal-react`; frontend now uses `/.auth/me` + `/.auth/login/aad` |
| Add @microsoft.com domain check | ✅ Done | 2026-03-17 | API layer checks `X-MS-CLIENT-PRINCIPAL` email domain; returns 403 for non-Microsoft accounts |

### Phase 4: Testing
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Create matching tests | ✅ Done | 2026-01-24 | `tests/test_matching.py` - 3 tests |
| Run test suite | ✅ Done | 2026-01-24 | **3/3 tests passing** |
| Fix Pydantic deprecation warnings | ✅ Done | 2026-01-24 | Updated to model_config |

---

## Pending Tasks 🔲

### Phase 1: Azure Deployment (Required)
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| ~~Run `azd init`~~ | ✅ Done | - | [#1](https://github.com/gcordido/mentoring-match-agent/issues/1) | Completed 2026-02-04, env: `dev` |
| Run `azd up` | High | #1 | [#2](https://github.com/gcordido/mentoring-match-agent/issues/2) | Partially done — Cosmos DB, OpenAI, Bot Service provisioned. App Service blocked by VM quota (Standard VMs: 0 in eastus2). Request quota increase in `ai-team` subscription. |
| Create Microsoft Entra ID app registration | ✅ Done | Azure subscription | [#3](https://github.com/gcordido/mentoring-match-agent/issues/3) | App ID: `0eb453eb-8e2d-4a4e-9ae2-c607fddc492e`, Tenant: `717acbfa-5ca9-4725-ae98-de0406a99e1a` |
| Populate `.env` with credentials | High | #2 | [#4](https://github.com/gcordido/mentoring-match-agent/issues/4) | Including `AZURE_AI_PROJECT_CONNECTION_STRING` |

### Phase 2: Database Setup
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Run seed script to populate mentors | Medium | #2 | [#5](https://github.com/gcordido/mentoring-match-agent/issues/5) | `python -m src.data.seed` |
| Verify Cosmos DB containers created | Medium | #2 | [#6](https://github.com/gcordido/mentoring-match-agent/issues/6) | mentors, mentees, matches |

### Phase 3: Testing
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Update tests for Foundry agents | Medium | - | [#7](https://github.com/gcordido/mentoring-match-agent/issues/7) | Test tools.py functions |
| Test with Bot Framework Emulator | Medium | #4 | [#8](https://github.com/gcordido/mentoring-match-agent/issues/8) | Download from MS |
| End-to-end conversation test | Medium | #8 | [#9](https://github.com/gcordido/mentoring-match-agent/issues/9) | Test full flow |

### Phase 4: Teams Integration
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Configure Teams channel in Bot Service | Medium | #2 | [#10](https://github.com/gcordido/mentoring-match-agent/issues/10) | Azure Portal |
| Deploy bot to Azure App Service | Medium | #2 | [#11](https://github.com/gcordido/mentoring-match-agent/issues/11) | `azd deploy` |
| Install bot in Teams | Low | #10 | [#12](https://github.com/gcordido/mentoring-match-agent/issues/12) | Create Teams app manifest |
| Test in Teams | Low | #12 | [#13](https://github.com/gcordido/mentoring-match-agent/issues/13) | Full integration test |

### Phase 5: Documentation & Polish
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Create admin documentation | Low | Testing complete | [#14](https://github.com/gcordido/mentoring-match-agent/issues/14) | How to manage mentors |
| Create user guide | Low | Testing complete | [#15](https://github.com/gcordido/mentoring-match-agent/issues/15) | For mentees |
| Remove legacy agent code | Low | Foundry working | [#16](https://github.com/gcordido/mentoring-match-agent/issues/16) | Clean up src/agents/ |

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
│       ├── cosmosdb.bicep
│       ├── openai.bicep
│       ├── appservice.bicep         # LEGACY (kept on main branch)
│       └── botservice.bicep         # LEGACY (kept on main branch)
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
│   │   └── seed.py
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
5. **SDK Import Issue:** `azure.ai.projects.models.Agent` import is broken in installed SDK — `src/foundry_agents/orchestrator.py` needs import fix before tests can run
6. **App Service Quota:** `ai-team` subscription has 0 VM quota (Free/Basic/Standard) in eastus2 — request quota increase for Standard VMs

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

## Next Immediate Action

**RESOLVED: SWA Managed Functions 404 — now returning HTTP 200**

Root cause: `azd deploy` called `swa deploy` without `--api-location`, `--api-language`, `--api-version` flags. The SWA CLI defaulted to Node 16 runtime, so Python Functions were never registered.

**What's been done (2026-03-17):**
1. ✅ Ran `azd up` — provisioned SWA (`swa-7ixoc6nkkn3ho`) + verified Cosmos DB + OpenAI
2. ✅ Configured Entra ID redirect URI → `https://icy-stone-09d17cd0f.1.azurestaticapps.net/.auth/login/aad/callback`
3. ✅ Set SWA app settings: `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`
4. ✅ Fixed `main.parameters.json` (removed stale Bot Service params)
5. ✅ Combined web + api into single azd service with prepackage hook
6. ✅ Fixed Python imports (relative → absolute for cross-package refs)
7. ✅ Removed `src/api/__init__.py` (Azure Functions v2 loads `function_app.py` directly)
8. ✅ Deployed via `swa deploy` with `--api-language python --api-version 3.11`
9. ✅ Removed stale `cp src/api/__init__.py` from `azure.yaml` prepackage hook (file no longer exists)
10. ✅ Hardened API import paths in `src/api/orchestrator_factory.py` to support both source layout and packaged SWA layout
11. ✅ Made orchestrator import lazy (`orchestrator_factory`) so API route registration doesn't fail at startup due Foundry imports
12. ✅ Made `function_app.py` lazily load orchestrator and return explicit `500` init errors for `/api/chat` and `/api/reset`
13. ✅ Verified local smoke checks: `pytest` passes (3/3), API modules compile, packaging layout includes `function_app.py`, `host.json`, `requirements.txt`, `foundry_agents/`, and `data/`
14. ✅ Added `postdeploy` hook in `azure.yaml` to re-run `swa deploy` with explicit Python API flags (`--api-location deploy/api --api-language python --api-version 3.11`)
15. ✅ Ran `azd deploy --service web` — postdeploy hook deploys API correctly
16. ✅ Verified live endpoint: `GET /api/health` returns HTTP 200 with `{"status": "ok"}`

**Next immediate action:**

**NEW ISSUE: `/api/chat` returning error on first message (orchestrator init failure)**

Login is working (SWA built-in auth with Entra ID multi-tenant, restricted to @microsoft.com in API layer). Chat UI loads. But the initial welcome message fails — likely the orchestrator can't initialize (missing `AZURE_AI_PROJECT_CONNECTION_STRING`, or Foundry SDK dependency install failure in managed functions runtime).

1. Check if `AZURE_AI_PROJECT_CONNECTION_STRING` is populated in SWA app settings
2. If chat/reset fails with 500, inspect SWA managed Functions logs (App Insights) for Python dependency/runtime issues (`azure-ai-projects`, `agent-framework-*`)
3. If managed runtime remains unstable for Foundry dependencies, switch to **linked backend** (standalone Function App on Consumption plan)

**Deployed resources (in `rg-dev`):**
- Cosmos DB: `cosmos-7ixoc6nkkn3ho`
- Azure OpenAI: `oai-7ixoc6nkkn3ho` (with `gpt-4o` deployment)
- Static Web App: `swa-7ixoc6nkkn3ho` → `https://icy-stone-09d17cd0f.1.azurestaticapps.net`
  - Frontend: ✅ Serving (HTTP 200)
  - API (managed functions): ✅ `/api/health` returning HTTP 200

**Entra ID App Registration:**
- Display Name: `mentoring-match-bot-dev`
- App ID: `0eb453eb-8e2d-4a4e-9ae2-c607fddc492e`
- Tenant ID: `717acbfa-5ca9-4725-ae98-de0406a99e1a`
- Redirect URIs: `/.auth/login/aad/callback` + base URL
- Sign-in audience: `AzureADMultipleOrgs` (multi-tenant)
- ID token issuance: enabled
- API permissions: Microsoft Graph `User.Read` (admin consent granted)
- Client secret: stored as SWA app setting `AZURE_CLIENT_SECRET`
