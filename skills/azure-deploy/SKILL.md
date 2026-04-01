---
name: azure-deploy
description: Deploys or redeploys the Mentoring Match Agent to Azure. Use when the user wants to (1) deploy the app from scratch to a new Azure environment, (2) redeploy after resource deletion, (3) update deployed infrastructure, or (4) troubleshoot deployment issues. Handles Bicep provisioning, Entra ID setup, SWA configuration, agent provisioning, and database seeding.
---

# Azure Deploy

Deploy or redeploy the Mentoring Match Agent application to Azure.

## Prerequisites

Before starting, verify these tools are installed:

```bash
az --version      # Azure CLI
azd version       # Azure Developer CLI
node --version    # Node.js ≥ 18
python3 --version # Python 3.11+
gh --version      # GitHub CLI (optional, for PR creation)
```

If any are missing, stop and tell the user what to install.

## Deployment Flow

Follow these phases **in order**. Each phase has a verification step — do not proceed until it passes.

---

### Phase 1: Authentication & Environment

```bash
az login
azd auth login
```

Ask the user which Azure subscription and location to use. Then:

```bash
azd init          # Only if no .azure/ directory exists
azd env new <environment-name>
azd env set AZURE_LOCATION <location>    # e.g., eastus2
```

**Verification:** `az account show --query "{sub:id, tenant:tenantId}" -o table` succeeds.

---

### Phase 2: Entra ID App Registration (Manual — Prompt the User)

This cannot be automated via Bicep. Prompt the user with these instructions:

> **I need you to create an Entra ID App Registration.** This is required for SWA authentication.
>
> 1. Go to **Azure Portal → Microsoft Entra ID → App registrations → New registration**
> 2. Name: `mentoring-match-bot-<env>` (e.g., `mentoring-match-bot-dev`)
> 3. Supported account types: **Accounts in any organizational directory** (multi-tenant)
> 4. Redirect URI: Leave blank for now (we'll set it after SWA is created)
> 5. Click **Register**
> 6. Go to **Certificates & secrets → New client secret** → copy the **Value**
> 7. Go to **API permissions → Add permission → Microsoft Graph → Delegated → User.Read** → Grant admin consent
>
> **Please provide me:**
> - Application (client) ID
> - Client secret value

Use the `ask_user` tool to collect these two values. Store them:

```bash
azd env set AZURE_CLIENT_ID <client-id>
azd env set AZURE_CLIENT_SECRET <client-secret>
```

---

### Phase 3: Provision Azure Resources

```bash
azd up
```

This runs `infra/main.bicep` which creates:
- Resource Group
- Azure Cosmos DB (serverless) with `mentoring` database and 3 containers
- Azure OpenAI with model deployment
- Azure AI Foundry Hub + Project (with Storage Account and Key Vault)
- Azure Static Web App with managed identity
- RBAC role assignments for SWA identity

**Verification:**
```bash
az resource list --resource-group "$(azd env get-value RESOURCE_GROUP_NAME)" --query "[].{name:name, type:type}" -o table
```

Expect 6+ resources (Cosmos, OpenAI, SWA, AI Hub, AI Project, Storage, Key Vault).

---

### Phase 4: Configure SWA App Settings (Secrets)

Secrets cannot be stored in Bicep. Retrieve and set them:

```bash
# Get resource names from azd
RG=$(azd env get-value RESOURCE_GROUP_NAME)
SWA_NAME=$(azd env get-value STATIC_WEB_APP_NAME)

# Retrieve Cosmos DB key
COSMOS_KEY=$(az cosmosdb keys list \
  --name "$(azd env get-value COSMOS_DB_NAME)" \
  --resource-group "$RG" \
  --query primaryMasterKey -o tsv)

# Retrieve OpenAI API key
OPENAI_KEY=$(az cognitiveservices account keys list \
  --name "$(azd env get-value OPENAI_NAME)" \
  --resource-group "$RG" \
  --query key1 -o tsv)

# Get tenant ID
TENANT_ID=$(az account show --query tenantId -o tsv)

# Set all secrets on SWA
az staticwebapp appsettings set \
  --name "$SWA_NAME" \
  --resource-group "$RG" \
  --setting-names \
    APP_TENANT_ID="$TENANT_ID" \
    AZURE_CLIENT_ID="$(azd env get-value AZURE_CLIENT_ID)" \
    AZURE_CLIENT_SECRET="$(azd env get-value AZURE_CLIENT_SECRET)" \
    AZURE_OPENAI_API_KEY="$OPENAI_KEY" \
    COSMOS_KEY="$COSMOS_KEY"
```

**Verification:**
```bash
az staticwebapp appsettings list --name "$SWA_NAME" --resource-group "$RG" --query "properties | keys(@)" -o json
```

Expect 9 keys: `APP_TENANT_ID`, `AZURE_AI_PROJECT_CONNECTION_STRING`, `AZURE_CLIENT_ID`, `AZURE_CLIENT_SECRET`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_ENDPOINT`, `COSMOS_ENDPOINT`, `COSMOS_KEY`, `AZURE_OPENAI_DEPLOYMENT_NAME`.

---

### Phase 5: Configure Entra ID Redirect URIs (Manual — Prompt the User)

Get the SWA hostname:

```bash
SWA_HOSTNAME=$(az staticwebapp show --name "$SWA_NAME" --resource-group "$RG" --query defaultHostname -o tsv)
echo "SWA URL: https://$SWA_HOSTNAME"
```

Prompt the user:

> **Add redirect URIs to your Entra ID app registration:**
>
> 1. Go to **Azure Portal → Entra ID → App registrations → your app**
> 2. Go to **Authentication → Add platform → Web**
> 3. Add these redirect URIs:
>    - `https://<SWA_HOSTNAME>`
>    - `https://<SWA_HOSTNAME>/.auth/login/aad/callback`
> 4. Under **Implicit grant and hybrid flows**, check **ID tokens**
> 5. Save

---

### Phase 6: Create .env for Local Development

```bash
cp .env.example .env
```

Then populate `.env` with the values from the deployment. The user can run locally with:

```bash
cd frontend && npm install && npm run dev
```

The `useAuth.ts` hook auto-logs in as "Dev User" when running in dev mode.

---

### Phase 7: Provision AI Foundry Agents

The agents must be created in the AI Foundry project. This uses the prompts defined in `src/foundry_agents/prompts.py`.

```bash
# Ensure .env has AZURE_AI_PROJECT_CONNECTION_STRING, AZURE_TENANT_ID, AZURE_CLIENT_ID, AZURE_CLIENT_SECRET
.venv/bin/python scripts/provision_agents.py
```

If agents already exist (e.g., redeployment), use:

```bash
.venv/bin/python scripts/provision_agents.py --recreate
```

**Verification:**
```bash
.venv/bin/python scripts/provision_agents.py --list
```

Expect 3 agents: `intake_agent`, `profile_builder`, `matching_agent`.

---

### Phase 8: Seed the Database

```bash
# Ensure .env has COSMOS_ENDPOINT and either COSMOS_KEY or DefaultAzureCredential access
.venv/bin/python -m src.data.seed
```

**Verification:** Check Cosmos DB Data Explorer for 5 mentors in the `mentors` container.

---

### Phase 9: Deploy the Application

```bash
azd deploy
```

This runs the `prepackage` hook (builds frontend, assembles API) and `postdeploy` hook (redeploys with Python 3.11 API settings).

**Verification:**
```bash
SWA_HOSTNAME=$(az staticwebapp show --name "$SWA_NAME" --resource-group "$RG" --query defaultHostname -o tsv)
curl -s "https://$SWA_HOSTNAME/api/health"
```

Expect: `{"status": "ok"}`

Then open `https://<SWA_HOSTNAME>` in a browser — should redirect to Entra ID login.

---

## Troubleshooting

### "Backend Call Failure" on chat

1. Check SWA app settings are complete (Phase 4)
2. Verify agents exist: `python scripts/provision_agents.py --list`
3. Verify mentors are seeded (Phase 8)
4. Check RBAC: SWA identity needs AI Developer + Cosmos Contributor + OpenAI User roles

### "No assistant found with id '...'"

The agents were recreated with new IDs but the running Function App cached old IDs. Fix:

```bash
azd deploy    # Redeploy to restart the Function App
```

### Empty welcome message or {"reply": ""}

1. The welcome message is static (no AI call) — check `orchestrator.py` for the static message
2. If it happens after consent, check that the profile builder agent exists

### Cosmos DB RBAC errors

The SWA managed identity needs the **Cosmos DB Built-in Data Contributor** role:

```bash
SWA_PRINCIPAL=$(az staticwebapp identity show --name "$SWA_NAME" --resource-group "$RG" --query principalId -o tsv)
COSMOS_ID=$(az cosmosdb show --name "$(azd env get-value COSMOS_DB_NAME)" --resource-group "$RG" --query id -o tsv)

az cosmosdb sql role assignment create \
  --account-name "$(azd env get-value COSMOS_DB_NAME)" \
  --resource-group "$RG" \
  --role-definition-id "00000000-0000-0000-0000-000000000002" \
  --principal-id "$SWA_PRINCIPAL" \
  --scope "$COSMOS_ID"
```

---

## Quick Reference

| What | Command |
|------|---------|
| Full deploy from scratch | Follow Phases 1–9 above |
| Redeploy code only | `azd deploy` |
| Recreate agents | `.venv/bin/python scripts/provision_agents.py --recreate && azd deploy` |
| Re-seed mentors | `.venv/bin/python -m src.data.seed` |
| Check health | `curl https://<hostname>/api/health` |
| View SWA settings | `az staticwebapp appsettings list --name <name> --resource-group <rg>` |
| Check RBAC | `az role assignment list --resource-group <rg> --all -o table` |

## Key Files

| File | Purpose |
|------|---------|
| `infra/main.bicep` | Main infrastructure template |
| `infra/modules/*.bicep` | Resource modules (OpenAI, Cosmos, SWA, AI Foundry, RBAC) |
| `azure.yaml` | azd service config with build/deploy hooks |
| `frontend/staticwebapp.config.json` | SWA routing, auth, API proxy |
| `scripts/provision_agents.py` | Creates AI agents in Foundry |
| `src/data/seed.py` | Seeds mentor data into Cosmos DB |
| `docs/azure-resources.md` | Full resource inventory and recreation guide |
| `.env.example` | Template for local environment variables |
