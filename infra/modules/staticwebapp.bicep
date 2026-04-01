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

@description('Cosmos DB account key')
@secure()
param cosmosKey string = ''

@description('Azure OpenAI API key')
@secure()
param openAiApiKey string = ''

@description('Entra ID client ID for SWA auth')
param entraClientId string = ''

@description('Entra ID client secret for SWA auth')
@secure()
param entraClientSecret string = ''

@description('Azure tenant ID')
param tenantId string = ''

@description('Azure OpenAI deployment name')
param openAiDeploymentName string = 'gpt-5.2'

resource staticWebApp 'Microsoft.Web/staticSites@2023-12-01' = {
  name: name
  location: location
  tags: union(tags, { 'azd-service-name': 'web' })
  sku: {
    name: 'Standard'
    tier: 'Standard'
  }
  identity: {
    type: 'SystemAssigned'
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
    AZURE_OPENAI_API_KEY: openAiApiKey
    AZURE_OPENAI_DEPLOYMENT_NAME: openAiDeploymentName
    COSMOS_ENDPOINT: cosmosEndpoint
    COSMOS_KEY: cosmosKey
    AZURE_AI_PROJECT_CONNECTION_STRING: aiProjectConnectionString
    AZURE_CLIENT_ID: entraClientId
    AZURE_CLIENT_SECRET: entraClientSecret
    APP_TENANT_ID: tenantId
  }
}

output name string = staticWebApp.name
output hostname string = staticWebApp.properties.defaultHostname
output endpoint string = 'https://${staticWebApp.properties.defaultHostname}'
output deploymentToken string = staticWebApp.listSecrets().properties.apiKey
output principalId string = staticWebApp.identity.principalId
