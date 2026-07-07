@description('Name of the Cosmos DB account')
param name string

@description('Location for the resource')
param location string

@description('Tags for the resource')
param tags object = {}

resource cosmosDbAccount 'Microsoft.DocumentDB/databaseAccounts@2023-11-15' = {
  name: name
  location: location
  tags: tags
  kind: 'GlobalDocumentDB'
  properties: {
    databaseAccountOfferType: 'Standard'
    consistencyPolicy: {
      defaultConsistencyLevel: 'Session'
    }
    locations: [
      {
        locationName: location
        failoverPriority: 0
        isZoneRedundant: false
      }
    ]
    capabilities: [
      {
        name: 'EnableServerless'
      }
    ]
  }
}

resource database 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases@2023-11-15' = {
  parent: cosmosDbAccount
  name: 'mentoring'
  properties: {
    resource: {
      id: 'mentoring'
    }
  }
}

resource mentorsContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'mentors'
  properties: {
    resource: {
      id: 'mentors'
      partitionKey: {
        paths: ['/partitionKey']
        kind: 'Hash'
      }
      indexingPolicy: {
        indexingMode: 'consistent'
        automatic: true
        includedPaths: [
          { path: '/*' }
        ]
        excludedPaths: [
          { path: '/"_etag"/?' }
        ]
      }
    }
  }
}

resource menteesContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'mentees'
  properties: {
    resource: {
      id: 'mentees'
      partitionKey: {
        paths: ['/partitionKey']
        kind: 'Hash'
      }
    }
  }
}

resource matchesContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'matches'
  properties: {
    resource: {
      id: 'matches'
      partitionKey: {
        paths: ['/partitionKey']
        kind: 'Hash'
      }
    }
  }
}

// Per-user conversation state (stage, mentee_id, thread/conversation IDs).
// Lives only for the duration of an active onboarding session — deleted
// the moment a match is created, and TTL-purged after 30 days of
// inactivity as a safety net.
resource conversationsContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'conversations'
  properties: {
    resource: {
      id: 'conversations'
      partitionKey: {
        paths: ['/userId']
        kind: 'Hash'
      }
      defaultTtl: 2592000
    }
  }
}

// ---------------------------------------------------------------------
// One-time in-person event matcher containers.
//
// Mirror the production containers above but hold a completely separate
// mentor pool (curated attendee list) plus its own mentees/matches/
// conversations, so the event never touches production program data.
// The event-branch SWA preview environment points its
// MENTORS_CONTAINER_NAME / MENTEES_CONTAINER_NAME / MATCHES_CONTAINER_NAME /
// CONVERSATIONS_CONTAINER_NAME app settings at these container names; the
// production app settings are left untouched (default names above).
// Safe to delete after the event once it's over.
// ---------------------------------------------------------------------

resource eventMentorsContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'event_mentors'
  properties: {
    resource: {
      id: 'event_mentors'
      partitionKey: {
        paths: ['/partitionKey']
        kind: 'Hash'
      }
      indexingPolicy: {
        indexingMode: 'consistent'
        automatic: true
        includedPaths: [
          { path: '/*' }
        ]
        excludedPaths: [
          { path: '/"_etag"/?' }
        ]
      }
    }
  }
}

resource eventMenteesContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'event_mentees'
  properties: {
    resource: {
      id: 'event_mentees'
      partitionKey: {
        paths: ['/partitionKey']
        kind: 'Hash'
      }
    }
  }
}

resource eventMatchesContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'event_matches'
  properties: {
    resource: {
      id: 'event_matches'
      partitionKey: {
        paths: ['/partitionKey']
        kind: 'Hash'
      }
    }
  }
}

resource eventConversationsContainer 'Microsoft.DocumentDB/databaseAccounts/sqlDatabases/containers@2023-11-15' = {
  parent: database
  name: 'event_conversations'
  properties: {
    resource: {
      id: 'event_conversations'
      partitionKey: {
        paths: ['/userId']
        kind: 'Hash'
      }
      defaultTtl: 2592000
    }
  }
}

output endpoint string = cosmosDbAccount.properties.documentEndpoint
output name string = cosmosDbAccount.name
