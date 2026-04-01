@description('SWA managed identity principal ID')
param principalId string

@description('Cosmos DB account name')
param cosmosDbAccountName string

@description('OpenAI account name')
param openAiAccountName string

@description('AI Foundry Hub name')
param aiHubName string

@description('AI Foundry Project name')
param aiProjectName string

// Role definition IDs
var azureAiDeveloperRoleId = '64702f94-c441-49e6-a78b-ef80e0188fee'
var cognitiveServicesOpenAiUserRoleId = '5e0bd9bd-7b93-4f28-af87-19fc36ad61bd'
var cosmosDbDataContributorRoleId = '00000000-0000-0000-0000-000000000002'

// Reference existing resources
resource cosmosDbAccount 'Microsoft.DocumentDB/databaseAccounts@2023-11-15' existing = {
  name: cosmosDbAccountName
}

resource openAi 'Microsoft.CognitiveServices/accounts@2023-10-01-preview' existing = {
  name: openAiAccountName
}

resource aiHub 'Microsoft.MachineLearningServices/workspaces@2024-04-01' existing = {
  name: aiHubName
}

resource aiProject 'Microsoft.MachineLearningServices/workspaces@2024-04-01' existing = {
  name: aiProjectName
}

// Azure AI Developer on AI Foundry Hub
resource aiDeveloperHubRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(aiHub.id, principalId, azureAiDeveloperRoleId)
  scope: aiHub
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiDeveloperRoleId)
    principalId: principalId
    principalType: 'ServicePrincipal'
  }
}

// Azure AI Developer on AI Foundry Project
resource aiDeveloperProjectRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(aiProject.id, principalId, azureAiDeveloperRoleId)
  scope: aiProject
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', azureAiDeveloperRoleId)
    principalId: principalId
    principalType: 'ServicePrincipal'
  }
}

// Cognitive Services OpenAI User on OpenAI resource
resource openAiUserRole 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(openAi.id, principalId, cognitiveServicesOpenAiUserRoleId)
  scope: openAi
  properties: {
    roleDefinitionId: subscriptionResourceId('Microsoft.Authorization/roleDefinitions', cognitiveServicesOpenAiUserRoleId)
    principalId: principalId
    principalType: 'ServicePrincipal'
  }
}

// Cosmos DB Built-in Data Contributor (native Cosmos DB RBAC)
resource cosmosDataContributorRole 'Microsoft.DocumentDB/databaseAccounts/sqlRoleAssignments@2023-11-15' = {
  parent: cosmosDbAccount
  name: guid(cosmosDbAccount.id, principalId, cosmosDbDataContributorRoleId)
  properties: {
    roleDefinitionId: '${cosmosDbAccount.id}/sqlRoleDefinitions/${cosmosDbDataContributorRoleId}'
    principalId: principalId
    scope: cosmosDbAccount.id
  }
}
