// OmniSpatial Azure Infrastructure - Main Deployment
// Deploys: Storage Account, Blob Containers, Function App

targetScope = 'resourceGroup'

// ===== Parameters =====
@description('Base name for all resources')
param environmentName string = 'omnispatial'

@description('Azure region for resources')
param location string = resourceGroup().location

@description('Environment type: dev, staging, prod')
@allowed(['dev', 'staging', 'prod'])
param environmentType string = 'dev'

// ===== Variables =====
var resourceToken = toLower(uniqueString(resourceGroup().id, environmentName))
var storageAccountName = '${environmentName}${resourceToken}'
var functionAppName = '${environmentName}-func-${resourceToken}'
var appServicePlanName = '${environmentName}-plan-${resourceToken}'

// ===== Storage Account =====
module storage 'storage.bicep' = {
  name: 'storage-deployment'
  params: {
    location: location
    storageAccountName: storageAccountName
    environmentType: environmentType
  }
}

// ===== Function App =====
module functions 'functions.bicep' = {
  name: 'functions-deployment'
  params: {
    location: location
    functionAppName: functionAppName
    appServicePlanName: appServicePlanName
    storageAccountName: storage.outputs.storageAccountName
    storageConnectionString: storage.outputs.connectionString
    environmentType: environmentType
  }
}

// ===== Outputs =====
output storageAccountName string = storage.outputs.storageAccountName
output storageEndpoint string = storage.outputs.blobEndpoint
output functionAppName string = functions.outputs.functionAppName
output functionAppUrl string = functions.outputs.functionAppUrl
