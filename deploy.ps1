# Azure Deployment Script for Inthub
# Usage: .\deploy.ps1
# Ensure you are logged in via 'az login' before running.

$ErrorActionPreference = "Stop"

# --- Configuration ---
$ResourceGroupName = "inthub-rg"
$Location = "japaneast"
$ACRName = "inthubacr" + (Get-Random -Minimum 1000 -Maximum 9999) # Unique name
$AppServiceName = "inthub-app-" + (Get-Random -Minimum 1000 -Maximum 9999)
$AppServicePlanName = "inthub-asp"
$FunctionAppName = "inthub-func-" + (Get-Random -Minimum 1000 -Maximum 9999)
$StorageAccountName = "inthubstore" + (Get-Random -Minimum 1000 -Maximum 9999)
$DBName = "inthub-db"
$DBAdminUser = "inthubadmin"
$DBAdminPassword = "ChangeMe123!" # CHANGE THIS IN PRODUCTION!

Write-Host "Starting Deployment..."
Write-Host "Resource Group: $ResourceGroupName"
Write-Host "Location: $Location"
Write-Host "ACR Name: $ACRName"
Write-Host "App Service Name: $AppServiceName"

# 1. Create Resource Group
Write-Host "`n[1/8] Creating Resource Group..."
az group create --name $ResourceGroupName --location $Location

# 2. Create Azure Container Registry (ACR)
Write-Host "`n[2/8] Creating ACR..."
az acr create --resource-group $ResourceGroupName --name $ACRName --sku Basic --admin-enabled true
$ACRLoginServer = $(az acr show --name $ACRName --query loginServer --output tsv)
$ACRPassword = $(az acr credential show --name $ACRName --query "passwords[0].value" --output tsv)

# 3. Build and Push Docker Image
Write-Host "`n[3/8] Building and Pushing Docker Image (This may take a while)..."
az acr login --name $ACRName
docker build -t "$ACRLoginServer/inthub-app:latest" .
docker push "$ACRLoginServer/inthub-app:latest"

# 4. Create PostgreSQL Flexible Server
Write-Host "`n[4/8] Creating PostgreSQL Flexible Server..."
az postgres flexible-server create `
    --resource-group $ResourceGroupName `
    --name $DBName `
    --location $Location `
    --admin-user $DBAdminUser `
    --admin-password $DBAdminPassword `
    --sku-name Standard_B1ms `
    --tier Burstable `
    --yes

# 5. Create App Service Plan
Write-Host "`n[5/8] Creating App Service Plan..."
az appservice plan create --name $AppServicePlanName --resource-group $ResourceGroupName --sku B1 --is-linux

# 6. Create Web App for Containers
Write-Host "`n[6/8] Creating Web App..."
az webapp create --resource-group $ResourceGroupName --plan $AppServicePlanName --name $AppServiceName --deployment-container-image-name "$ACRLoginServer/inthub-app:latest"

# Configure Web App to pull from ACR
az webapp config container set --name $AppServiceName --resource-group $ResourceGroupName `
    --docker-custom-image-name "$ACRLoginServer/inthub-app:latest" `
    --docker-registry-server-url "https://$ACRLoginServer" `
    --docker-registry-server-user $ACRName `
    --docker-registry-server-password $ACRPassword

# Set basic environment variables (User needs to fill the rest in Portal)
$DBHost = "$DBName.postgres.database.azure.com"
$DBUrl = "postgresql://$($DBAdminUser):$($DBAdminPassword)@$($DBHost)/postgres?sslmode=require"

az webapp config appsettings set --name $AppServiceName --resource-group $ResourceGroupName --settings `
    WEBSITES_PORT=8000 `
    MASTER_DB_URL=$DBUrl `
    POSTGRES_HOST=$DBHost `
    POSTGRES_USER=$DBAdminUser `
    POSTGRES_PW=$DBAdminPassword

# 7. Create Storage Account (for Function App)
Write-Host "`n[7/8] Creating Storage Account..."
az storage account create --name $StorageAccountName --location $Location --resource-group $ResourceGroupName --sku Standard_LRS

# 8. Create Function App
Write-Host "`n[8/8] Creating Function App..."
az functionapp create --resource-group $ResourceGroupName `
    --consumption-plan-location $Location `
    --runtime python `
    --runtime-version 3.11 `
    --functions-version 4 `
    --name $FunctionAppName `
    --storage-account $StorageAccountName `
    --os-type Linux

# Configure Function App Environment Variable
az functionapp config appsettings set --name $FunctionAppName --resource-group $ResourceGroupName --settings `
    API_BASE_URL="https://$AppServiceName.azurewebsites.net/api/v1"

Write-Host "`n--------------------------------------------------"
Write-Host "Deployment Infrastructure Complete!"
Write-Host "--------------------------------------------------"
Write-Host "IMPORTANT NEXT STEPS:"
Write-Host "1. Go to the Azure Portal."
Write-Host "2. Navigate to the Web App '$AppServiceName' -> Configuration."
Write-Host "3. Add the missing secrets from your .env file (OpenAI keys, Slack tokens, etc.)."
Write-Host "4. Navigate to the Function App '$FunctionAppName' and deploy your function code:"
Write-Host "   cd app/functions"
Write-Host "   func azure functionapp publish $FunctionAppName"
Write-Host "--------------------------------------------------"
