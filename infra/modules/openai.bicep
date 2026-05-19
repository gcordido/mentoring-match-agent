@description('Name of the Azure OpenAI resource')
param name string

@description('Location for the resource')
param location string

@description('Tags for the resource')
param tags object = {}

@description('Name of the custom RAI policy to apply to the gpt-5.2 deployment')
param raiPolicyName string = 'mentoring-match-strict'

resource openAi 'Microsoft.CognitiveServices/accounts@2024-10-01' = {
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

// ---------------------------------------------------------------------------
// Custom Azure AI Content Safety RAI policy
//
// Tighter than Microsoft.Default:
//   - Hate / Sexual / Violence / Self-harm: block at Medium severity (prompts AND completions)
//   - Prompt Shield (jailbreak): block on user prompts
//   - Indirect prompt injection (XPIA): block on tool / document content
//   - Protected material (text): block on completions
//   - Protected material (code): detect only
//   - Profanity: block on completions
// ---------------------------------------------------------------------------
resource raiPolicy 'Microsoft.CognitiveServices/accounts/raiPolicies@2024-10-01' = {
  parent: openAi
  name: raiPolicyName
  properties: {
    mode: 'Blocking'
    basePolicyName: 'Microsoft.Default'
    contentFilters: [
      { name: 'Hate',     severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Prompt' }
      { name: 'Sexual',   severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Prompt' }
      { name: 'Violence', severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Prompt' }
      { name: 'Selfharm', severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Prompt' }
      { name: 'Hate',     severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Completion' }
      { name: 'Sexual',   severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Completion' }
      { name: 'Violence', severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Completion' }
      { name: 'Selfharm', severityThreshold: 'Medium', blocking: true, enabled: true, source: 'Completion' }
      { name: 'Jailbreak',                blocking: true,  enabled: true, source: 'Prompt' }
      { name: 'Indirect Attack',          blocking: true,  enabled: true, source: 'Prompt' }
      { name: 'Protected Material Text',  blocking: true,  enabled: true, source: 'Completion' }
      { name: 'Protected Material Code',  blocking: false, enabled: true, source: 'Completion' }
      { name: 'Profanity',                blocking: true,  enabled: true, source: 'Completion' }
    ]
  }
}

resource gpt52Deployment 'Microsoft.CognitiveServices/accounts/deployments@2024-10-01' = {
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
    raiPolicyName: raiPolicy.name
  }
}

output endpoint string = openAi.properties.endpoint
output name string = openAi.name
output resourceId string = openAi.id
output raiPolicyName string = raiPolicy.name
