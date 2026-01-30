@description('Name of the Bot Service')
param name string

@description('Location for the resource')
param location string

@description('Tags for the resource')
param tags object = {}

@description('Microsoft App ID for the bot')
param microsoftAppId string

resource botService 'Microsoft.BotService/botServices@2022-09-15' = {
  name: name
  location: 'global'
  tags: tags
  kind: 'azurebot'
  sku: {
    name: 'S1'
  }
  properties: {
    displayName: 'Mentoring Match Bot'
    description: 'A bot for matching interns with mentors'
    msaAppId: microsoftAppId
    msaAppType: 'SingleTenant'
    endpoint: 'https://${name}.azurewebsites.net/api/messages'
  }
}

resource teamsChannel 'Microsoft.BotService/botServices/channels@2022-09-15' = {
  parent: botService
  name: 'MsTeamsChannel'
  location: 'global'
  properties: {
    channelName: 'MsTeamsChannel'
    properties: {
      isEnabled: true
    }
  }
}

output name string = botService.name
output endpoint string = botService.properties.endpoint
