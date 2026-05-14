@description('Name of the AI Foundry resource')
param name string

@description('Name for the AI Foundry Project')
param projectName string

@description('Location for the resources')
param location string

@description('Tags for the resources')
param tags object = {}

@description('OpenAI model deployment name')
param modelDeploymentName string = 'gpt-5.2'

@description('OpenAI model name')
param modelName string = 'gpt-5.2'

@description('OpenAI model version')
param modelVersion string = '2025-12-11'

// Foundry resource (CognitiveServices account with project management)
resource foundry 'Microsoft.CognitiveServices/accounts@2025-06-01' = {
  name: name
  location: location
  tags: tags
  kind: 'AIServices'
  sku: {
    name: 'S0'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    allowProjectManagement: true
    customSubDomainName: name
    publicNetworkAccess: 'Enabled'
    disableLocalAuth: false
  }
}

// Foundry project (child of the Foundry resource)
resource project 'Microsoft.CognitiveServices/accounts/projects@2025-06-01' = {
  name: projectName
  parent: foundry
  location: location
  identity: {
    type: 'SystemAssigned'
  }
  properties: {}
}

// Model deployment on the Foundry resource
resource modelDeployment 'Microsoft.CognitiveServices/accounts/deployments@2025-06-01' = {
  parent: foundry
  name: modelDeploymentName
  sku: {
    name: 'GlobalStandard'
    capacity: 30
  }
  properties: {
    model: {
      format: 'OpenAI'
      name: modelName
      version: modelVersion
    }
  }
}

output name string = foundry.name
output endpoint string = foundry.properties.endpoint
output projectName string = project.name
output foundryResourceId string = foundry.id
