// OmniSpatial Azure Infrastructure - Storage Account
// Creates: Storage Account with Blob containers for Data Lakehouse

@description('Azure region')
param location string

@description('Storage account name (must be globally unique)')
param storageAccountName string

@description('Environment type')
@allowed(['dev', 'staging', 'prod'])
param environmentType string = 'dev'

// ===== Variables =====
var skuName = environmentType == 'prod' ? 'Standard_GRS' : 'Standard_LRS'

// ===== Storage Account =====
resource storageAccount 'Microsoft.Storage/storageAccounts@2023-01-01' = {
  name: storageAccountName
  location: location
  sku: {
    name: skuName
  }
  kind: 'StorageV2'
  properties: {
    accessTier: 'Hot'
    allowBlobPublicAccess: false
    supportsHttpsTrafficOnly: true
    minimumTlsVersion: 'TLS1_2'
    allowSharedKeyAccess: true
    // Enable hierarchical namespace for Data Lake features
    isHnsEnabled: true
  }
  tags: {
    environment: environmentType
    project: 'omnispatial'
  }
}

// ===== Blob Service =====
resource blobService 'Microsoft.Storage/storageAccounts/blobServices@2023-01-01' = {
  parent: storageAccount
  name: 'default'
  properties: {
    containerDeleteRetentionPolicy: {
      enabled: true
      days: 7
    }
  }
}

// ===== Containers =====
resource stagingContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobService
  name: 'staging'
  properties: {
    publicAccess: 'None'
    metadata: {
      purpose: 'Raw data staging for ingestion pipeline'
    }
  }
}

resource productionContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobService
  name: 'production'
  properties: {
    publicAccess: 'None'
    metadata: {
      purpose: 'Optimized GeoParquet and COG files'
    }
  }
}

resource stacContainer 'Microsoft.Storage/storageAccounts/blobServices/containers@2023-01-01' = {
  parent: blobService
  name: 'stac-catalog'
  properties: {
    publicAccess: 'None'
    metadata: {
      purpose: 'STAC catalog JSON files'
    }
  }
}

// ===== Outputs =====
output storageAccountName string = storageAccount.name
output storageAccountId string = storageAccount.id
output blobEndpoint string = storageAccount.properties.primaryEndpoints.blob
output connectionString string = 'DefaultEndpointsProtocol=https;AccountName=${storageAccount.name};EndpointSuffix=${environment().suffixes.storage};AccountKey=${storageAccount.listKeys().keys[0].value}'
