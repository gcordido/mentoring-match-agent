targetScope = 'subscription'

@minLength(1)
@maxLength(64)
@description('Name of the environment (e.g., dev, staging, prod)')
param environmentName string

@minLength(1)
@description('Primary location for all resources')
param location string

@description('Name of the resource group')
param resourceGroupName string = ''

@description('Name of the AI Foundry resource')
param aiFoundryName string = ''

@description('Name of the Cosmos DB account')
param cosmosDbAccountName string = ''

@description('Name of the Static Web App')
param staticWebAppName string = ''

var abbrs = loadJsonContent('./abbreviations.json')
var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))
var tags = { 'azd-env-name': environmentName }

// Resource Group
resource rg 'Microsoft.Resources/resourceGroups@2022-09-01' = {
  name: !empty(resourceGroupName) ? resourceGroupName : '${abbrs.resourcesResourceGroups}${environmentName}'
  location: location
  tags: tags
}

// AI Foundry (replaces separate OpenAI + ML Hub/Project)
module aiFoundry './modules/aifoundry.bicep' = {
  name: 'aifoundry'
  scope: rg
  params: {
    name: !empty(aiFoundryName) ? aiFoundryName : 'mentoring-match-foundry'
    projectName: 'mentoring-match-project'
    location: location
    tags: tags
  }
}

// Cosmos DB
module cosmosDb './modules/cosmosdb.bicep' = {
  name: 'cosmosdb'
  scope: rg
  params: {
    name: !empty(cosmosDbAccountName) ? cosmosDbAccountName : '${abbrs.documentDBDatabaseAccounts}${resourceToken}'
    location: location
    tags: tags
  }
}

// Static Web App (frontend + managed API)
module staticWebApp './modules/staticwebapp.bicep' = {
  name: 'staticwebapp'
  scope: rg
  params: {
    name: !empty(staticWebAppName) ? staticWebAppName : '${abbrs.staticSites}${resourceToken}'
    location: location
    tags: tags
    openAiEndpoint: aiFoundry.outputs.endpoint
    cosmosEndpoint: cosmosDb.outputs.endpoint
  }
}

// RBAC role assignments for SWA managed identity
module rbac './modules/rbac.bicep' = {
  name: 'rbac'
  scope: rg
  params: {
    principalId: staticWebApp.outputs.principalId
    cosmosDbAccountName: cosmosDb.outputs.name
    foundryAccountName: aiFoundry.outputs.name
  }
}

// Outputs for azd
output AZURE_LOCATION string = location
output AZURE_TENANT_ID string = tenant().tenantId
output RESOURCE_GROUP_NAME string = rg.name
output AZURE_OPENAI_ENDPOINT string = aiFoundry.outputs.endpoint
output COSMOS_ENDPOINT string = cosmosDb.outputs.endpoint
output STATIC_WEB_APP_NAME string = staticWebApp.outputs.name
output STATIC_WEB_APP_ENDPOINT string = staticWebApp.outputs.endpoint
output AI_FOUNDRY_NAME string = aiFoundry.outputs.name
output AI_FOUNDRY_PROJECT string = aiFoundry.outputs.projectName
