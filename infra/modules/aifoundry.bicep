@description('Base name for the AI Foundry Hub')
param name string

@description('Name for the AI Foundry Project')
param projectName string

@description('Location for the resources')
param location string

@description('Tags for the resources')
param tags object = {}

@description('Resource ID of the Azure OpenAI account to connect')
param openAiResourceId string

@description('Azure OpenAI endpoint URL')
param openAiEndpoint string

var storageAccountName = take(replace(toLower(name), '-', ''), 24)
var keyVaultName = take('kv-${name}', 24)

resource storageAccount 'Microsoft.Storage/storageAccounts@2023-05-01' = {
  name: storageAccountName
  location: location
  tags: tags
  kind: 'StorageV2'
  sku: {
    name: 'Standard_LRS'
  }
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    minimumTlsVersion: 'TLS1_2'
  }
}

resource keyVault 'Microsoft.KeyVault/vaults@2023-07-01' = {
  name: keyVaultName
  location: location
  tags: tags
  properties: {
    tenantId: subscription().tenantId
    sku: {
      family: 'A'
      name: 'standard'
    }
    enableRbacAuthorization: true
  }
}

resource hub 'Microsoft.MachineLearningServices/workspaces@2024-10-01' = {
  name: name
  location: location
  tags: tags
  kind: 'Hub'
  sku: {
    name: 'Basic'
    tier: 'Basic'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    friendlyName: name
    storageAccount: storageAccount.id
    keyVault: keyVault.id
  }
}

resource openAiConnection 'Microsoft.MachineLearningServices/workspaces/connections@2024-10-01' = {
  parent: hub
  name: 'aoai-connection'
  properties: {
    category: 'AzureOpenAI'
    target: openAiEndpoint
    authType: 'AAD'
    isSharedToAll: true
    metadata: {
      ApiType: 'Azure'
      ResourceId: openAiResourceId
    }
  }
}

resource project 'Microsoft.MachineLearningServices/workspaces@2024-10-01' = {
  name: projectName
  location: location
  tags: tags
  kind: 'Project'
  sku: {
    name: 'Basic'
    tier: 'Basic'
  }
  identity: {
    type: 'SystemAssigned'
  }
  properties: {
    friendlyName: projectName
    hubResourceId: hub.id
  }
}

output hubName string = hub.name
output hubId string = hub.id
output projectName string = project.name
output projectId string = project.id
output connectionString string = 'https://${hub.name}.services.ai.azure.com/api/projects/${project.name}'
output hubPrincipalId string = hub.identity.principalId
