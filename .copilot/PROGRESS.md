# Mentoring Match Agent - Progress Document

> **Last Updated:** 2026-03-25T23:36:00Z
> **Project Location:** `/Users/gcordido/Local Documents/Projects/2026/mentoring-match-agent`
> **GitHub Repo:** https://github.com/gcordido/mentoring-match-agent (private)
> **Issues:** 7 open issues (10 closed via code review + consolidation)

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

### Phase 6: Credentials & AI Foundry
| Task | Status | Date | Notes |
|------|--------|------|-------|
| Create Azure AI Foundry Hub | ✅ Done | 2026-03-19 | `mentoring-match-hub` in rg-dev (eastus2) |
| Create Azure AI Foundry Project | ✅ Done | 2026-03-19 | `mentoring-match-project` under hub |
| Connect OpenAI to AI Foundry | ✅ Done | 2026-03-19 | `oai-7ixoc6nkkn3ho` linked to hub |
| Set AZURE_AI_PROJECT_CONNECTION_STRING | ✅ Done | 2026-03-19 | Set in azd env + SWA app settings |
| Create .env file | ✅ Done | 2026-03-19 | Populated with Cosmos, OpenAI, AI Foundry endpoints |
| Update .env.example | ✅ Done | 2026-03-19 | Removed legacy Bot Framework vars, aligned with SWA |
| Update local.settings.json | ✅ Done | 2026-03-19 | Filled with real endpoint values |
| Verify all endpoints | ✅ Done | 2026-03-19 | /api/health 200, auth enforced, 3/3 tests pass |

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

---

## Pending Tasks 🔲

### Phase 1: Database Setup (Blocking E2E Testing)
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Seed Cosmos DB with sample mentors | **High** | Cosmos DB access | [#18](https://github.com/gcordido/mentoring-match-agent/issues/18) | `python -m src.data.seed` — script updated for interest-based profiles but hasn't been run |

### Phase 2: Testing
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Update tests for Foundry agents | Medium | - | [#7](https://github.com/gcordido/mentoring-match-agent/issues/7) | Need tests for tools.py (get_available_mentors, save_mentee_profile, create_match, get_mentor_details) |
| End-to-end conversation test | **High** | #18 | [#9](https://github.com/gcordido/mentoring-match-agent/issues/9) | Full SWA flow: login → consent → profile → match. Consolidated from #9 + #19 |

### Phase 3: Documentation
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Create admin documentation | Low | Testing complete | [#14](https://github.com/gcordido/mentoring-match-agent/issues/14) | How to manage mentors, view matches, reset sessions |
| Create user guide | Low | Testing complete | [#15](https://github.com/gcordido/mentoring-match-agent/issues/15) | For mentees — conversation walkthrough, FAQ |

### Phase 4: Future Enhancements
| Task | Priority | Blocked By | Issue | Notes |
|------|----------|------------|-------|-------|
| Configurable matching platform | Low | E2E working | [#20](https://github.com/gcordido/mentoring-match-agent/issues/20) | Epic: config-driven profiles, Jinja2 prompts, multiple matching modes. Not started. |
| Build admin dashboard | Low | E2E working | [#27](https://github.com/gcordido/mentoring-match-agent/issues/27) | Admin API + frontend for managing matches, mentors, mentees. Not started. |

### Closed Issues (Verified ✅)
| Issue | Status | Notes |
|-------|--------|-------|
| [#1](https://github.com/gcordido/mentoring-match-agent/issues/1) azd init | ✅ Closed | Completed 2026-02-04 |
| [#2](https://github.com/gcordido/mentoring-match-agent/issues/2) azd up | ✅ Closed | All resources deployed |
| [#3](https://github.com/gcordido/mentoring-match-agent/issues/3) Entra ID registration | ✅ Closed | App registered |
| [#4](https://github.com/gcordido/mentoring-match-agent/issues/4) .env credentials | ✅ Closed | All values populated |
| [#5](https://github.com/gcordido/mentoring-match-agent/issues/5) Seed mentors | ✅ Closed | Duplicate of #18 |
| [#6](https://github.com/gcordido/mentoring-match-agent/issues/6) Verify containers | ✅ Closed | Containers exist in Cosmos DB |
| [#8](https://github.com/gcordido/mentoring-match-agent/issues/8) Bot Emulator test | ✅ Closed | Superseded by SWA architecture |
| [#10-13](https://github.com/gcordido/mentoring-match-agent/issues/10) Teams integration | ✅ Closed | Superseded by SWA architecture |
| [#16](https://github.com/gcordido/mentoring-match-agent/issues/16) Remove legacy code | ✅ Closed | Legacy agent files removed |
| [#17](https://github.com/gcordido/mentoring-match-agent/issues/17) SDK migration | ✅ Closed | Migrated to azure-ai-agents |
| [#19](https://github.com/gcordido/mentoring-match-agent/issues/19) SWA e2e test | ✅ Closed | Consolidated into #9 |
| [#21](https://github.com/gcordido/mentoring-match-agent/issues/21) Content Safety | ✅ Closed | Handled at OpenAI deployment level |
| [#22](https://github.com/gcordido/mentoring-match-agent/issues/22) Polling timeout | ✅ Closed | 90s timeout + run cancellation |
| [#23](https://github.com/gcordido/mentoring-match-agent/issues/23) Prompt injection | ✅ Closed | `_INJECTION_GUARD` on all prompts |
| [#24](https://github.com/gcordido/mentoring-match-agent/issues/24) Mentee ID passing | ✅ Closed | Explicit context injection |
| [#25](https://github.com/gcordido/mentoring-match-agent/issues/25) Anonymous fallback | ✅ Closed | Returns 401 without auth |

---

## Next Immediate Action

**Seed Cosmos DB** (#18) — The matching flow can't work end-to-end until mentors exist in the database. Run `python -m src.data.seed` with proper credentials.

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

## Next Immediate Action

**COMPLETED: Issue #17 — SDK migration to azure-ai-agents (2026-03-19)**

The orchestrator has been fully rewritten for the stable `azure-ai-agents` SDK:
- `AgentsClient` replaces `AIProjectClient`
- All methods are now synchronous
- Tool definitions use proper model objects
- RBAC roles assigned to SWA managed identity
- Deployed and verified: `/api/health` returns 200, auth enforced on `/api/chat`

**Next:** Test end-to-end chat flow (login → send message → get agent response).
The orchestrator should now initialize successfully. If `/api/chat` still returns errors after auth, check Application Insights for runtime errors.

**Deployed resources (in `rg-dev`):**
- Cosmos DB: `cosmos-7ixoc6nkkn3ho`
- Azure OpenAI: `oai-7ixoc6nkkn3ho` (with `gpt-4o` deployment)
- Static Web App: `swa-7ixoc6nkkn3ho` → `https://icy-stone-09d17cd0f.1.azurestaticapps.net`
  - Frontend: ✅ Serving (HTTP 200)
  - API (managed functions): ✅ `/api/health` returning HTTP 200
- AI Foundry Hub: `mentoring-match-hub` (created 2026-03-19)
  - Key Vault: `mentorinkeyvault0b5c405c`
  - Storage: `mentorinstoraged1f6dd5ca`
- AI Foundry Project: `mentoring-match-project` (under hub, created 2026-03-19)
  - Discovery URL: `https://eastus2.api.azureml.ms/discovery`
  - Connection string (azd env): `https://eastus2.api.azureml.ms;7a880728-...;rg-dev;mentoring-match-project`
  - OpenAI connection: `oai-7ixoc6nkkn3ho` linked at hub level
- AI Foundry Hub: `mentoring-match-hub`
- AI Foundry Project: `mentoring-match-project`
- Connection String: set in SWA app settings + azd env

**Entra ID App Registration:**
- Display Name: `mentoring-match-bot-dev`
- App ID: `0eb453eb-8e2d-4a4e-9ae2-c607fddc492e`
- Tenant ID: `717acbfa-5ca9-4725-ae98-de0406a99e1a`
- Redirect URIs: `/.auth/login/aad/callback` + base URL
- Sign-in audience: `AzureADMultipleOrgs` (multi-tenant)
- ID token issuance: enabled
- API permissions: Microsoft Graph `User.Read` (admin consent granted)
- Client secret: stored as SWA app setting `AZURE_CLIENT_SECRET`
