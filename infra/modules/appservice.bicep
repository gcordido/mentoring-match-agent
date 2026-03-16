@description('Name prefix for App Service resources')
param name string

@description('Location for the resource')
param location string

@description('Tags for the resource')
param tags object = {}

@description('Microsoft App ID for the bot')
param microsoftAppId string

@description('Microsoft App Tenant ID for the bot')
param microsoftAppTenantId string

@description('Azure OpenAI endpoint')
param openAiEndpoint string

@description('Cosmos DB endpoint')
param cosmosEndpoint string

resource appServicePlan 'Microsoft.Web/serverfarms@2023-12-01' = {
  name: '${name}-plan'
  location: location
  tags: tags
  kind: 'linux'
  sku: {
    name: 'S1'
    tier: 'Standard'
  }
  properties: {
    reserved: true
  }
}

resource webApp 'Microsoft.Web/sites@2023-12-01' = {
  name: name
  location: location
  tags: union(tags, { 'azd-service-name': 'bot' })
  kind: 'app,linux'
  properties: {
    serverFarmId: appServicePlan.id
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      appSettings: [
        { name: 'MicrosoftAppId', value: microsoftAppId }
        { name: 'MicrosoftAppPassword', value: '' }
        { name: 'MicrosoftAppTenantId', value: microsoftAppTenantId }
        { name: 'MicrosoftAppType', value: 'SingleTenant' }
        { name: 'AZURE_OPENAI_ENDPOINT', value: openAiEndpoint }
        { name: 'COSMOS_ENDPOINT', value: cosmosEndpoint }
        { name: 'SCM_DO_BUILD_DURING_DEPLOYMENT', value: 'true' }
      ]
    }
    httpsOnly: true
  }
}

output name string = webApp.name
output hostname string = webApp.properties.defaultHostName
output endpoint string = 'https://${webApp.properties.defaultHostName}'
