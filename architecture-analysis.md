# Architecture Analysis: Mentoring Match Agent

> **Date:** 2026-02-11
> **Author:** Principal Software Architect Review
> **Project:** [mentoring-match-agent](https://github.com/gcordido/mentoring-match-agent) (private)

---

## Overview

This document compares two architectural approaches for the Mentoring Match Agent — a multi-agent solution that automates mentor-mentee matching for an internship program using Azure AI Foundry Agent Service.

- **Architecture A:** Current implementation — Microsoft Teams Bot + Bot Framework + Azure AI Foundry
- **Architecture B:** Alternative — Azure Static Web App (custom SPA) + Azure Functions + Azure AI Foundry

Both architectures share the same backend core: a connected-agents orchestrator (GPT-5.1), Cosmos DB persistence, and weighted matching logic.

> 📐 Visual diagrams available at `.copilot/diagrams/`:
> - `current-architecture-swa.excalidraw`
> - `alternative-architecture-teams-bot.excalidraw`

---

## Architecture A: Teams Bot (Current)

```
Mentee (Teams) ⟷ Microsoft Teams ⟷ Azure Bot Service ⟷ Azure App Service
                                                              │
                                                    Azure AI Foundry Agent Service
                                                    ├── Orchestrator Agent (GPT-5.1)
                                                    │   ├── Intake Agent
                                                    │   ├── Profile Builder Agent
                                                    │   └── Matching Agent
                                                    │       └── Agent Tools ──→ Azure Cosmos DB
                                                    └── Conversation Threads
```

### Key Characteristics

- **Frontend:** Microsoft Teams (no custom UI)
- **Auth:** Teams SSO via Entra ID (automatic)
- **Backend:** Python aiohttp server with Bot Framework SDK (thin adapter)
- **Agent Orchestration:** Azure AI Foundry Agent Service manages agent lifecycle and conversation threads
- **Azure Services Required:** 5 (Bot Service, App Service, AI Foundry, Cosmos DB, Entra ID)
- **Distribution:** Teams app manifest deployed via org store
- **Custom Frontend Code:** None

---

## Architecture B: Static Web App (Alternative)

```
Mentee (Browser) ⟷ Azure Static Web App (SPA) ⟷ Azure Functions (Managed API)
                         │                                │
                    MSAL.js (Entra ID)          Azure AI Foundry Agent Service
                                                ├── Orchestrator Agent (GPT-5.1)
                                                │   ├── Intake Agent
                                                │   ├── Profile Builder Agent
                                                │   └── Matching Agent
                                                │       └── Agent Tools ──→ Azure Cosmos DB
                                                └── Conversation Threads

                                          + Admin Panel (SWA Route)
                                            ├── Manage Mentors
                                            ├── View Matches
                                            └── Dashboard / Analytics
```

### Key Characteristics

- **Frontend:** Custom SPA (React/Vue/Svelte) with custom chat UI
- **Auth:** MSAL.js with Entra ID (OAuth2 PKCE flow)
- **Backend:** Azure Functions (SWA Managed API) — lightweight HTTP triggers
- **Agent Orchestration:** Same Azure AI Foundry Agent Service (identical backend)
- **Azure Services Required:** 4 (Static Web App, AI Foundry, Cosmos DB, Entra ID)
- **Distribution:** URL — accessible from any browser
- **New Capabilities:** Admin dashboard, custom branding, analytics, mobile/PWA support

---

## Comparison Matrix

| Dimension | **A: Teams Bot (Current)** | **B: Static Web App** |
|---|---|---|
| **Azure Services** | 5 (Bot Service, App Service, AI Foundry, Cosmos DB, Entra ID) | 4 (SWA, AI Foundry, Cosmos DB, Entra ID) |
| **Custom Frontend Code** | None (Teams is the UI) | Full SPA (React/Vue/Svelte) |
| **Auth Complexity** | Low (Teams SSO automatic) | Medium (MSAL.js + OAuth2 PKCE) |
| **Bot Framework SDK** | Required (thin adapter) | Not needed |
| **Distribution** | Teams app manifest → org store | URL → any browser |
| **Admin Capabilities** | None (seed script only) | Full admin panel possible |
| **Custom Branding** | None (Teams chrome) | Full control |
| **Mobile Support** | Teams mobile app | PWA / responsive web |
| **Backend Code Reuse** | `foundry_agents/` + `data/` | **100% reusable** — same orchestrator, tools, models |
| **Estimated New Code** | 0 (already built) | ~2K LOC frontend + ~200 LOC API shim |
| **Ongoing Maintenance** | Bot Framework SDK updates, Teams manifest | SPA framework updates, MSAL.js |
| **Audience Reach** | Only Teams users with org account | Anyone with Entra ID login |

---

## Reproducibility Analysis

### Architecture A — Reproducibility: ⭐⭐⭐⭐ (High)

- `azd up` deploys everything declaratively via Bicep
- Bot Framework has mature, stable APIs
- Conversation state managed entirely by Azure AI Foundry threads
- **Risk:** Bot Framework SDK is in maintenance mode — Microsoft is shifting investment to AI Foundry direct integrations. Teams bot channel config requires manual Azure Portal steps that are hard to automate.

### Architecture B — Reproducibility: ⭐⭐⭐⭐⭐ (Very High)

- SWA CLI (`swa init` / `swa deploy`) provides even simpler DevOps than App Service
- SWA has built-in CI/CD via GitHub Actions (zero-config)
- No manual portal steps — auth providers configured in `staticwebapp.config.json`
- `azd` supports SWA natively — entire stack deployable with one command
- Frontend is static assets (CDN-distributed, no server to manage)

---

## Recommendation: Hybrid Architecture (A + B)

Neither architecture should be pursued in isolation. The recommended approach is a **phased hybrid** strategy:

### Phase 1: Ship Architecture A (Now → Demo-ready)

The current Teams bot is ~80% complete. Finish deployment (`azd up`), seed the DB, and test in Teams. This gets a **working demo** with minimal new code. The core value — the Foundry orchestrator, matching algorithm, Cosmos DB tools — is already built and validated.

### Phase 2: Add Architecture B as the primary interface (Next sprint)

Build the SWA frontend **alongside** the Teams bot, not as a replacement:

1. **Zero backend rework:** The `src/foundry_agents/` and `src/data/` layers are transport-agnostic. The SWA Azure Functions API would call the exact same `MentoringOrchestrator.process_message()` — just wrapped in an HTTP trigger instead of a Bot Framework activity handler.

2. **Solves the biggest gap:** There is currently no admin interface for mentor management (noted as a known issue). A SWA provides that as an authenticated route.

3. **Reduces Azure service count:** SWA bundles hosting + API + auth + CDN + CI/CD into a single resource. Bot Service + App Service can eventually be **decommissioned**, going from 5 services to 4.

4. **Better demo story:** A custom chat UI with org branding, match visualization, and an admin dashboard is far more compelling than a Teams chat window for stakeholder presentations.

### Phase 3: Evaluate Teams channel deprecation

Once the SWA is live, measure actual Teams usage. If most users access via web, deprecate the Bot Service channel. If Teams adoption is high, keep both — the backend is shared.

---

## Implementation Sketch (Phase 2)

```
mentoring-match-agent/
├── src/
│   ├── foundry_agents/    # ✅ Reuse as-is
│   ├── data/              # ✅ Reuse as-is
│   ├── bot/               # ✅ Keep for Teams channel
│   └── api/               # 🆕 Azure Functions (3 files)
│       ├── chat.py        #     POST /api/chat → orchestrator.process_message()
│       ├── history.py     #     GET /api/history → thread retrieval
│       └── reset.py       #     POST /api/reset → clear thread
├── frontend/              # 🆕 SPA (~8-10 files)
│   ├── src/
│   │   ├── App.tsx
│   │   ├── ChatView.tsx
│   │   ├── AdminView.tsx
│   │   └── auth.ts        #     MSAL.js config
│   └── staticwebapp.config.json
└── infra/
    └── modules/
        └── staticwebapp.bicep  # 🆕 One new Bicep module
```

**Estimated effort:** 2–3 days for a senior developer. The API shim is ~50 lines per endpoint. The chat UI is a standard pattern.

---

## Bottom Line

The Foundry orchestrator is the crown jewel — it is clean, well-abstracted, and transport-agnostic. **Protect that investment** by keeping it as the single backend and letting the frontend be a pluggable concern. Ship the Teams bot now, build the SWA next, and let usage data decide which channel to invest in long-term.
