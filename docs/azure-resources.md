# Azure Resource Inventory & Recreation Guide

> **Last updated:** 2025-07-15 · **Environment:** `dev` · **Region:** `eastus2`

## Overview

The Mentoring Match Agent runs on Azure Static Web Apps with a Python managed API backend.
AI capabilities are provided by Azure AI Foundry (hub + project) connected to Azure OpenAI.
Data is stored in Cosmos DB (serverless). Authentication uses Entra ID via SWA's built-in auth.

```
┌─────────────────────────────────────────────────────────────────────┐
│  Resource Group: rg-dev  (eastus2)                                  │
│                                                                     │
│  ┌──────────────────────┐    ┌────────────────────────────────────┐ │
│  │  Static Web App      │───▶│  Azure AI Foundry Hub              │ │
│  │  (frontend + API)    │    │  ├── AI Foundry Project            │ │
│  │  swa-7ixoc6nkkn3ho   │    │  ├── Storage Account (auto)       │ │
│  └──────┬───────┬───────┘    │  └── Key Vault (auto)             │ │
│         │       │            │  mentoring-match-hub               │ │
│         │       │            └────────────────────────────────────┘ │
│         │       │                                                   │
│         ▼       ▼                                                   │
│  ┌────────┐ ┌──────────┐     ┌────────────────────┐               │
│  │Cosmos  │ │ OpenAI   │     │  Entra ID App Reg  │               │
│  │DB      │ │ gpt-4o   │     │  (external)        │               │
│  └────────┘ └──────────┘     └────────────────────┘               │
└─────────────────────────────────────────────────────────────────────┘
```

| Property     | Value                                  |
| ------------ | -------------------------------------- |
| Subscription | `7a880728-70d3-49d0-adde-4250716cfd94` |
| Tenant       | `717acbfa-5ca9-4725-ae98-de0406a99e1a` |
| RG Name      | `rg-dev`                               |
| Location     | `eastus2`                              |

---

## Resource Inventory

| # | Resource Name                   | Type                  | SKU / Kind             | Location | In Bicep?  |
|---|----------------------------------|-----------------------|------------------------|----------|------------|
| 1 | `cosmos-7ixoc6nkkn3ho`          | Cosmos DB             | Standard (Serverless)  | eastus2  | ✅ Yes      |
| 2 | `oai-7ixoc6nkkn3ho`            | Azure OpenAI          | S0                     | eastus2  | ✅ Yes      |
| 3 | `swa-7ixoc6nkkn3ho`            | Static Web App        | Standard               | eastus2  | ✅ Partial  |
| 4 | `mentoring-match-hub`           | AI Foundry Hub        | S0 (AIServices)        | eastus2  | ❌ Manual   |
| 5 | `mentoring-match-project`       | AI Foundry Project    | AIServices             | eastus2  | ❌ Manual   |
| 6 | `mentorinstoraged1f6dd5ca`      | Storage Account       | Standard_LRS           | eastus2  | ❌ Auto     |
| 7 | `mentorinkeyvault0b5c405c`      | Key Vault             | Standard               | eastus2  | ❌ Auto     |
| 8 | `bot-7ixoc6nkkn3ho`            | Bot Service           | S1                     | global   | ⚠️ Legacy   |
| 9 | `mentoring-match-bot-dev`       | Entra ID App Reg      | —                      | —        | ❌ Manual   |

**Legend:** ✅ = managed by Bicep · ❌ Manual = created by hand · ❌ Auto = auto-created by Hub · ⚠️ Legacy = can be deleted

---

## Resource Details

### 1. Azure Cosmos DB — `cosmos-7ixoc6nkkn3ho`

| Property              | Value                                                     |
| --------------------- | --------------------------------------------------------- |
| Kind                  | `GlobalDocumentDB`                                        |
| Offer                 | Standard (Serverless)                                     |
| Consistency           | Session                                                   |
| Endpoint              | `https://cosmos-7ixoc6nkkn3ho.documents.azure.com:443/`   |
| Bicep                 | `infra/modules/cosmosdb.bicep`                            |

**Database:** `mentoring`

| Container  | Partition Key    | Indexing Policy                                        |
| ---------- | ---------------- | ------------------------------------------------------ |
| `mentors`  | `/partitionKey`  | Custom — consistent, include `/*`, exclude `/"_etag"/?` |
| `mentees`  | `/partitionKey`  | Default                                                |
| `matches`  | `/partitionKey`  | Default                                                |

### 2. Azure OpenAI — `oai-7ixoc6nkkn3ho`

| Property              | Value                                                  |
| --------------------- | ------------------------------------------------------ |
| Kind                  | `OpenAI`                                               |
| SKU                   | S0                                                     |
| Endpoint              | `https://oai-7ixoc6nkkn3ho.openai.azure.com/`         |
| Bicep                 | `infra/modules/openai.bicep`                           |

**Model deployment:**

| Deployment Name | Model    | Version      | SKU            | Capacity |
| --------------- | -------- | ------------ | -------------- | -------- |
| `gpt-4o`        | gpt-4o   | 2024-08-06   | GlobalStandard | 30       |

> ⚠️ **Drift:** The Bicep template deploys `gpt-5.2` (version `2025-04-14`), but the live
> deployment is `gpt-4o`. See [Known Issues / Drift](#known-issues--drift).

### 3. Azure Static Web App — `swa-7ixoc6nkkn3ho`

| Property              | Value                                                    |
| --------------------- | -------------------------------------------------------- |
| SKU                   | Standard                                                 |
| Hostname              | `icy-stone-09d17cd0f.1.azurestaticapps.net`              |
| Managed Identity      | SystemAssigned                                           |
| Identity Principal    | `1e2d38d0-6c57-46b9-94b7-a5948b6618e2`                  |
| Bicep                 | `infra/modules/staticwebapp.bicep`                       |

**Bicep coverage:** The Bicep template provisions the SWA and sets `AZURE_OPENAI_ENDPOINT`,
`COSMOS_ENDPOINT`, and `AZURE_AI_PROJECT_CONNECTION_STRING`. The remaining app settings
(`AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_OPENAI_API_KEY`, `COSMOS_KEY`, `APP_TENANT_ID`)
must be configured manually after deployment (see [App Settings](#app-settings)).

**Auth:** Entra ID via `frontend/staticwebapp.config.json`. Routes under `/api/*` require
the `authenticated` role; `/api/health` allows `anonymous`. Unauthenticated users are
redirected to `/.auth/login/aad`.

### 4. Azure AI Foundry Hub — `mentoring-match-hub`

| Property              | Value                                                    |
| --------------------- | -------------------------------------------------------- |
| Kind                  | AIServices (Hub type)                                    |
| SKU                   | S0                                                       |
| Identity              | SystemAssigned                                           |
| Bicep                 | ❌ Created manually in the Azure Portal                  |

**Connected resources (auto-created with Hub):**

| Resource                        | Type            | Purpose                      |
| ------------------------------- | --------------- | ---------------------------- |
| `mentorinstoraged1f6dd5ca`      | Storage Account | Hub artifact storage         |
| `mentorinkeyvault0b5c405c`      | Key Vault       | Hub secret management        |
| `oai-7ixoc6nkkn3ho`             | Azure OpenAI    | LLM access (connected at Hub level) |

### 5. Azure AI Foundry Project — `mentoring-match-project`

| Property              | Value                                                                                  |
| --------------------- | -------------------------------------------------------------------------------------- |
| Kind                  | AIServices (Project type)                                                              |
| Parent Hub            | `mentoring-match-hub`                                                                  |
| Connection String     | `https://mentoring-match-hub.services.ai.azure.com/api/projects/mentoring-match-project` |
| Bicep                 | ❌ Created manually in the Azure Portal                                                |

### 6. Storage Account — `mentorinstoraged1f6dd5ca`

| Property | Value                                        |
| -------- | -------------------------------------------- |
| Kind     | StorageV2                                    |
| SKU      | Standard_LRS                                 |
| Purpose  | Auto-created by AI Foundry Hub for artifacts |

### 7. Key Vault — `mentorinkeyvault0b5c405c`

| Property | Value                                       |
| -------- | ------------------------------------------- |
| Purpose  | Auto-created by AI Foundry Hub for secrets  |

### 8. Bot Service — `bot-7ixoc6nkkn3ho` ⚠️ LEGACY

| Property | Value                                                           |
| -------- | --------------------------------------------------------------- |
| Kind     | `azurebot`                                                      |
| SKU      | S1                                                              |
| Location | global                                                          |
| Status   | **LEGACY** — not used by the SWA architecture. Safe to delete.  |

> The Bot Service was part of an earlier architecture. The current SWA-based design does not
> use it. The Bicep file `infra/modules/botservice.bicep` was removed; only the live resource remains.

### 9. Entra ID App Registration — `mentoring-match-bot-dev`

| Property              | Value                                      |
| --------------------- | ------------------------------------------ |
| Application (client) ID | `0eb453eb-8e2d-4a4e-9ae2-c607fddc492e`   |
| Display Name          | `mentoring-match-bot-dev`                  |
| Sign-in Audience      | AzureADMultipleOrgs (multi-tenant)         |
| Bicep                 | ❌ Requires Microsoft Graph API — manual   |

**Redirect URIs:**
- `https://icy-stone-09d17cd0f.1.azurestaticapps.net`
- `https://icy-stone-09d17cd0f.1.azurestaticapps.net/.auth/login/aad/callback`

**API Permissions:** Microsoft Graph → `User.Read` (delegated)

**Client Secret:** A client secret exists for SWA auth. It must be stored in the SWA
app setting `AZURE_CLIENT_SECRET`.

---

## App Settings

Complete list of Azure Static Web App application settings:

| Setting                              | Source                   | Value / Placeholder                                                                       | Set by Bicep? |
| ------------------------------------ | ------------------------ | ----------------------------------------------------------------------------------------- | ------------- |
| `AZURE_OPENAI_ENDPOINT`             | OpenAI resource          | `https://mentoring-match-hub.openai.azure.com/openai/v1`                                  | ✅ Yes         |
| `COSMOS_ENDPOINT`                   | Cosmos DB resource       | `https://cosmos-7ixoc6nkkn3ho.documents.azure.com:443/`                                   | ✅ Yes         |
| `AZURE_AI_PROJECT_CONNECTION_STRING` | AI Foundry Project       | `https://mentoring-match-hub.services.ai.azure.com/api/projects/mentoring-match-project`   | ✅ Yes         |
| `APP_TENANT_ID`                     | Entra ID                 | `717acbfa-5ca9-4725-ae98-de0406a99e1a`                                                     | ❌ Manual      |
| `AZURE_CLIENT_ID`                   | Entra ID App Reg         | `0eb453eb-8e2d-4a4e-9ae2-c607fddc492e`                                                     | ❌ Manual      |
| `AZURE_CLIENT_SECRET`               | Entra ID App Reg         | `<your-client-secret>`                                                                     | ❌ Manual      |
| `AZURE_OPENAI_API_KEY`              | OpenAI resource          | `<your-openai-api-key>`                                                                    | ❌ Manual      |
| `COSMOS_KEY`                        | Cosmos DB resource       | `<your-cosmos-key>`                                                                        | ❌ Manual      |

**How to set manual app settings:**

```bash
az staticwebapp appsettings set \
  --name swa-7ixoc6nkkn3ho \
  --resource-group rg-dev \
  --setting-names \
    APP_TENANT_ID="717acbfa-5ca9-4725-ae98-de0406a99e1a" \
    AZURE_CLIENT_ID="0eb453eb-8e2d-4a4e-9ae2-c607fddc492e" \
    AZURE_CLIENT_SECRET="<your-client-secret>" \
    AZURE_OPENAI_API_KEY="<your-openai-api-key>" \
    COSMOS_KEY="<your-cosmos-key>"
```

---

## RBAC Assignments

The SWA managed identity needs the following role assignments to access backend resources.

| Role                                  | Scope                       | Role Definition ID                             |
| ------------------------------------- | --------------------------- | ---------------------------------------------- |
| Azure AI Developer                    | `mentoring-match-hub`       | `64702f94-c441-49e6-a78b-ef80e0188fee`         |
| Azure AI Developer                    | `mentoring-match-project`   | `64702f94-c441-49e6-a78b-ef80e0188fee`         |
| Cognitive Services OpenAI User        | `oai-7ixoc6nkkn3ho`         | `5e0bd9bd-7b93-4f28-af87-19fc36ad61bd`         |
| Cosmos DB Built-in Data Contributor   | `cosmos-7ixoc6nkkn3ho`      | `00000000-0000-0000-0000-000000000002`         |

**SWA Managed Identity Principal:** `1e2d38d0-6c57-46b9-94b7-a5948b6618e2`

**Bicep status:** A module exists at `infra/modules/rbac.bicep` but it is **not wired up**
in `infra/main.bicep`. Role assignments are currently applied manually. To automate, add
the RBAC module call to `main.bicep` after the AI Foundry Hub and Project are also managed
by Bicep.

**Manual CLI commands:**

```bash
SWA_PRINCIPAL="1e2d38d0-6c57-46b9-94b7-a5948b6618e2"

# Azure AI Developer on Hub
az role assignment create \
  --assignee-object-id "$SWA_PRINCIPAL" --assignee-principal-type ServicePrincipal \
  --role "64702f94-c441-49e6-a78b-ef80e0188fee" \
  --scope "/subscriptions/7a880728-70d3-49d0-adde-4250716cfd94/resourceGroups/rg-dev/providers/Microsoft.MachineLearningServices/workspaces/mentoring-match-hub"

# Azure AI Developer on Project
az role assignment create \
  --assignee-object-id "$SWA_PRINCIPAL" --assignee-principal-type ServicePrincipal \
  --role "64702f94-c441-49e6-a78b-ef80e0188fee" \
  --scope "/subscriptions/7a880728-70d3-49d0-adde-4250716cfd94/resourceGroups/rg-dev/providers/Microsoft.MachineLearningServices/workspaces/mentoring-match-project"

# Cognitive Services OpenAI User on OpenAI
az role assignment create \
  --assignee-object-id "$SWA_PRINCIPAL" --assignee-principal-type ServicePrincipal \
  --role "5e0bd9bd-7b93-4f28-af87-19fc36ad61bd" \
  --scope "/subscriptions/7a880728-70d3-49d0-adde-4250716cfd94/resourceGroups/rg-dev/providers/Microsoft.CognitiveServices/accounts/oai-7ixoc6nkkn3ho"

# Cosmos DB Built-in Data Contributor (native Cosmos RBAC)
az cosmosdb sql role assignment create \
  --account-name cosmos-7ixoc6nkkn3ho \
  --resource-group rg-dev \
  --role-definition-id "00000000-0000-0000-0000-000000000002" \
  --principal-id "$SWA_PRINCIPAL" \
  --scope "/subscriptions/7a880728-70d3-49d0-adde-4250716cfd94/resourceGroups/rg-dev/providers/Microsoft.DocumentDB/databaseAccounts/cosmos-7ixoc6nkkn3ho"
```

---

## Entra ID Configuration

The Entra ID app registration **cannot** be managed by Bicep (it requires Microsoft Graph API).
Follow these steps to create it manually.

### Create the App Registration

1. Go to **Azure Portal → Entra ID → App registrations → New registration**
2. Name: `mentoring-match-bot-dev`
3. Supported account types: **Accounts in any organizational directory** (multi-tenant)
4. Redirect URI (Web):
   - `https://<your-swa-hostname>`
   - `https://<your-swa-hostname>/.auth/login/aad/callback`
5. Click **Register**

### Add API Permissions

1. Go to **API permissions → Add a permission → Microsoft Graph → Delegated**
2. Select `User.Read`
3. Click **Grant admin consent** (if required by your org)

### Create a Client Secret

1. Go to **Certificates & secrets → Client secrets → New client secret**
2. Set a description and expiry
3. Copy the **Value** (not the Secret ID) — store it as `AZURE_CLIENT_SECRET` in SWA app settings

### Update SWA Auth Config

The file `frontend/staticwebapp.config.json` references two app settings for auth:

```json
{
  "auth": {
    "identityProviders": {
      "azureActiveDirectory": {
        "registration": {
          "openIdIssuer": "https://login.microsoftonline.com/common/v2.0",
          "clientIdSettingName": "AZURE_CLIENT_ID",
          "clientSecretSettingName": "AZURE_CLIENT_SECRET"
        }
      }
    }
  }
}
```

Ensure `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET` are set in SWA app settings (see
[App Settings](#app-settings)).

---

## Recreation Checklist

Follow these steps to recreate the entire environment from scratch.

### Prerequisites

- Azure subscription with Owner or Contributor + User Access Administrator role
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) (`az`) installed
- [Azure Developer CLI](https://learn.microsoft.com/azure/developer/azure-developer-cli/install-azd) (`azd`) installed
- [Node.js](https://nodejs.org/) ≥ 18 (for frontend build)
- Python 3.11
- Git clone of this repository

```bash
az login
azd auth login
```

### Step 1 — Create Entra ID App Registration

Follow the steps in [Entra ID Configuration](#entra-id-configuration) to create the app
registration and client secret. Note the **Application (client) ID** and **Client secret value**.

### Step 2 — Create Azure AI Foundry Hub & Project

These resources are not managed by Bicep and must be created manually.

1. Go to **Azure AI Foundry** (https://ai.azure.com)
2. Create a **Hub** named `mentoring-match-hub` in `eastus2`
   - This auto-creates a Storage Account and Key Vault
   - Connect your OpenAI resource (`oai-*`) to the Hub
3. Under the Hub, create a **Project** named `mentoring-match-project`
4. Copy the project **connection string** from the project overview page

### Step 3 — Provision Bicep Resources with `azd up`

```bash
azd init                  # if not already initialized
azd env set AZURE_AI_PROJECT_CONNECTION_STRING "<project-connection-string>"
azd up                    # provisions RG, Cosmos DB, OpenAI, SWA
```

This creates the following via `infra/main.bicep`:
- Resource Group
- Cosmos DB account + database + containers
- Azure OpenAI account + model deployment
- Static Web App (with partial app settings)

### Step 4 — Configure RBAC Role Assignments

Get the SWA managed identity principal ID:

```bash
az staticwebapp show \
  --name "$(azd env get-value STATIC_WEB_APP_NAME)" \
  --resource-group "$(azd env get-value RESOURCE_GROUP_NAME)" \
  --query identity.principalId -o tsv
```

Then apply the role assignments listed in [RBAC Assignments](#rbac-assignments).

### Step 5 — Configure SWA App Settings (Secrets)

Retrieve the secrets and apply them:

```bash
# Get Cosmos DB key
COSMOS_KEY=$(az cosmosdb keys list \
  --name "$(azd env get-value COSMOS_DB_NAME)" \
  --resource-group "$(azd env get-value RESOURCE_GROUP_NAME)" \
  --query primaryMasterKey -o tsv)

# Get OpenAI API key
OPENAI_KEY=$(az cognitiveservices account keys list \
  --name "$(azd env get-value OPENAI_NAME)" \
  --resource-group "$(azd env get-value RESOURCE_GROUP_NAME)" \
  --query key1 -o tsv)

# Set all manual app settings
az staticwebapp appsettings set \
  --name "$(azd env get-value STATIC_WEB_APP_NAME)" \
  --resource-group "$(azd env get-value RESOURCE_GROUP_NAME)" \
  --setting-names \
    APP_TENANT_ID="$(az account show --query tenantId -o tsv)" \
    AZURE_CLIENT_ID="<your-entra-app-client-id>" \
    AZURE_CLIENT_SECRET="<your-entra-app-client-secret>" \
    AZURE_OPENAI_API_KEY="$OPENAI_KEY" \
    COSMOS_KEY="$COSMOS_KEY"
```

### Step 6 — Provision AI Foundry Agents

```bash
python scripts/provision_agents.py
```

This creates the AI agents in the Foundry project. The runtime orchestrator looks up agents
by name — they must exist before the app is functional.

### Step 7 — Seed the Database

```bash
python -m src.data.seed
```

Populates the Cosmos DB `mentoring` database with initial mentor/mentee data.

### Step 8 — Deploy the Application

```bash
azd deploy
```

This triggers the `prepackage` hook (builds frontend, assembles `deploy/` directory with
API code), then deploys to the Static Web App.

### Post-Deployment Verification

1. Open `https://<your-swa-hostname>` — you should be redirected to Entra ID login
2. After login, verify the app loads correctly
3. Check `/api/health` returns a 200 response
4. Test a mentoring match request through the UI

---

## Known Issues / Drift

### 1. OpenAI Model Drift — `gpt-4o` vs `gpt-5.2`

| Aspect          | Bicep Template (`infra/modules/openai.bicep`) | Live Azure Resource          |
| --------------- | ---------------------------------------------- | ---------------------------- |
| Deployment Name | `gpt-5.2`                                     | `gpt-4o`                     |
| Model Name      | `gpt-5.2`                                     | `gpt-4o`                     |
| Model Version   | `2025-04-14`                                   | `2024-08-06`                 |
| SKU             | GlobalStandard / 30                            | GlobalStandard / 30          |

**Impact:** If you run `azd up` on a fresh environment, the Bicep template will deploy
`gpt-5.2`. The live `dev` environment has `gpt-4o` because the model was changed manually
after initial provisioning. Ensure the `scripts/provision_agents.py` and application code
reference the correct deployment name for your environment.

**Resolution:** Update `infra/modules/openai.bicep` to match whichever model you intend to
use, or parameterize the model name/version.

### 2. SWA App Settings — Partial Bicep Coverage

The Bicep template only sets 3 of 8 app settings. The remaining 5 (including secrets)
must be configured manually after `azd up`. This is partially by design — secrets should
not be stored in Bicep templates — but `APP_TENANT_ID` and `AZURE_CLIENT_ID` could be
added to the template.

### 3. RBAC Module Not Wired Up

The file `infra/modules/rbac.bicep` exists and defines all four required role assignments,
but it is **not referenced** in `infra/main.bicep`. This means role assignments are done
manually even though the Bicep code is ready. Wiring it up requires the AI Foundry Hub and
Project to be available as existing resources (they aren't Bicep-managed yet).

### 4. AI Foundry Hub & Project — Not in Bicep

The Hub and Project were created manually via the Azure Portal / AI Foundry UI.
Adding them to Bicep would require `Microsoft.MachineLearningServices/workspaces` resources
with `kind: Hub` and `kind: Project`. This would also enable wiring up the RBAC module.

### 5. OpenAI Endpoint Format Discrepancy

| Context                  | Endpoint Format                                              |
| ------------------------ | ------------------------------------------------------------ |
| SWA `AZURE_OPENAI_ENDPOINT` app setting | `https://mentoring-match-hub.openai.azure.com/openai/v1` |
| Bicep output (`openAi.outputs.endpoint`) | `https://oai-7ixoc6nkkn3ho.openai.azure.com/`           |

The SWA app setting uses the **Hub-proxied** endpoint (via `mentoring-match-hub`) with an
`/openai/v1` suffix, while Bicep outputs the **direct** OpenAI resource endpoint. Both
work, but the Hub-proxied endpoint routes through AI Foundry and may apply additional
policies. Ensure consistency when recreating the environment.

### 6. Bot Service — Legacy Resource

`bot-7ixoc6nkkn3ho` is a leftover from a previous architecture iteration. It is not used
by the current SWA-based design and can be safely deleted to avoid confusion and reduce costs.
