// OmniSpatial Azure Infrastructure - Function App
// Creates: App Service Plan, Function App for serverless API

@description('Azure region')
param location string

@description('Function app name')
param functionAppName string

@description('App service plan name')
param appServicePlanName string

@description('Storage account name for function app')
param storageAccountName string

@description('Storage connection string')
@secure()
param storageConnectionString string

@description('Environment type')
@allowed(['dev', 'staging', 'prod'])
param environmentType string = 'dev'

// ===== Variables =====
var skuName = environmentType == 'prod' ? 'EP1' : 'Y1'  // Premium for prod, Consumption for dev

// ===== App Service Plan =====
resource appServicePlan 'Microsoft.Web/serverfarms@2023-01-01' = {
  name: appServicePlanName
  location: location
  sku: {
    name: skuName
    tier: skuName == 'Y1' ? 'Dynamic' : 'ElasticPremium'
  }
  kind: 'functionapp'
  properties: {
    reserved: true  // Required for Linux
  }
  tags: {
    environment: environmentType
    project: 'omnispatial'
  }
}

// ===== Function App =====
resource functionApp 'Microsoft.Web/sites@2023-01-01' = {
  name: functionAppName
  location: location
  kind: 'functionapp,linux'
  properties: {
    serverFarmId: appServicePlan.id
    reserved: true
    siteConfig: {
      linuxFxVersion: 'PYTHON|3.11'
      pythonVersion: '3.11'
      cors: {
        allowedOrigins: ['*']
      }
      appSettings: [
        {
          name: 'AzureWebJobsStorage'
          value: storageConnectionString
        }
        {
          name: 'FUNCTIONS_EXTENSION_VERSION'
          value: '~4'
        }
        {
          name: 'FUNCTIONS_WORKER_RUNTIME'
          value: 'python'
        }
        {
          name: 'AZURE_STORAGE_CONNECTION_STRING'
          value: storageConnectionString
        }
        {
          name: 'AZURE_USE_AZURITE'
          value: 'false'
        }
        // Add your LLM API key
        {
          name: 'LLM_MODEL'
          value: 'gemini/gemini-2.0-flash'
        }
        // Neo4j settings (configure as needed)
        {
          name: 'NEO4J_URI'
          value: 'bolt://neo4j-host:7687'
        }
      ]
    }
  }
  tags: {
    environment: environmentType
    project: 'omnispatial'
  }
}

// ===== Outputs =====
output functionAppName string = functionApp.name
output functionAppUrl string = 'https://${functionApp.properties.defaultHostName}'
output functionAppId string = functionApp.id
