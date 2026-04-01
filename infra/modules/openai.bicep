@description('Name of the Azure OpenAI resource')
param name string

@description('Location for the resource')
param location string

@description('Tags for the resource')
param tags object = {}

resource openAi 'Microsoft.CognitiveServices/accounts@2023-10-01-preview' = {
  name: name
  location: location
  tags: tags
  kind: 'OpenAI'
  sku: {
    name: 'S0'
  }
  properties: {
    customSubDomainName: name
    publicNetworkAccess: 'Enabled'
  }
}

resource gpt51Deployment 'Microsoft.CognitiveServices/accounts/deployments@2023-10-01-preview' = {
  parent: openAi
  name: 'gpt-5.2'
  sku: {
    name: 'GlobalStandard'
    capacity: 30
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: 'gpt-5.2'
      version: '2025-04-14'
    }
  }
}

output endpoint string = openAi.properties.endpoint
output name string = openAi.name
output resourceId string = openAi.id
