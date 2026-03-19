@description('Name of the Static Web App')
param name string

@description('Location for the resource')
param location string

@description('Tags for the resource')
param tags object = {}

@description('Azure OpenAI endpoint')
param openAiEndpoint string

@description('Cosmos DB endpoint')
param cosmosEndpoint string

@description('Azure AI Foundry project connection string')
param aiProjectConnectionString string = ''

resource staticWebApp 'Microsoft.Web/staticSites@2023-12-01' = {
  name: name
  location: location
  tags: union(tags, { 'azd-service-name': 'web' })
  sku: {
    name: 'Standard'
    tier: 'Standard'
  }
  properties: {
    stagingEnvironmentPolicy: 'Enabled'
    allowConfigFileUpdates: true
    enterpriseGradeCdnStatus: 'Disabled'
  }
}

resource staticWebAppSettings 'Microsoft.Web/staticSites/config@2023-12-01' = {
  parent: staticWebApp
  name: 'appsettings'
  properties: {
    AZURE_OPENAI_ENDPOINT: openAiEndpoint
    COSMOS_ENDPOINT: cosmosEndpoint
    AZURE_AI_PROJECT_CONNECTION_STRING: aiProjectConnectionString
  }
}

output name string = staticWebApp.name
output hostname string = staticWebApp.properties.defaultHostname
output endpoint string = 'https://${staticWebApp.properties.defaultHostname}'
output deploymentToken string = staticWebApp.listSecrets().properties.apiKey
