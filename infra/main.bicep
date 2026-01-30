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

@description('Name of the Azure OpenAI resource')
param openAiResourceName string = ''

@description('Name of the Cosmos DB account')
param cosmosDbAccountName string = ''

@description('Name of the Bot Service')
param botServiceName string = ''

@description('Microsoft App ID for the bot')
param microsoftAppId string = ''

var abbrs = loadJsonContent('./abbreviations.json')
var resourceToken = toLower(uniqueString(subscription().id, environmentName, location))
var tags = { 'azd-env-name': environmentName }

// Resource Group
resource rg 'Microsoft.Resources/resourceGroups@2022-09-01' = {
  name: !empty(resourceGroupName) ? resourceGroupName : '${abbrs.resourcesResourceGroups}${environmentName}'
  location: location
  tags: tags
}

// Azure OpenAI
module openAi './modules/openai.bicep' = {
  name: 'openai'
  scope: rg
  params: {
    name: !empty(openAiResourceName) ? openAiResourceName : '${abbrs.cognitiveServicesAccounts}${resourceToken}'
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

// Bot Service
module botService './modules/botservice.bicep' = {
  name: 'botservice'
  scope: rg
  params: {
    name: !empty(botServiceName) ? botServiceName : '${abbrs.webSitesBots}${resourceToken}'
    location: location
    tags: tags
    microsoftAppId: microsoftAppId
  }
}

// Outputs for azd
output AZURE_LOCATION string = location
output AZURE_TENANT_ID string = tenant().tenantId
output RESOURCE_GROUP_NAME string = rg.name
output AZURE_OPENAI_ENDPOINT string = openAi.outputs.endpoint
output COSMOS_ENDPOINT string = cosmosDb.outputs.endpoint
output BOT_SERVICE_NAME string = botService.outputs.name
