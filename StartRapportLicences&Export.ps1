# ========================================
# CONFIGURATION
# ========================================

$JobName       = "caj-rapportlicences"
$ResourceGroup = "RG-RapportLicences"
$SubscriptionId = "152c4e21-eb09-4bb3-81bc-9e14b6ea743e"

# Power BI Details
$WorkspaceId = "70f173d0-5f57-48ee-85eb-9ac891ac8e9e"
$ReportId    = "f1b8de20-2f75-4fb3-833d-0b617a004ca6"

# Ensure C:\temp exists
if (-not (Test-Path "C:\temp")) { New-Item -ItemType Directory -Force -Path "C:\temp" | Out-Null }
$SavePath = "C:\temp\Rapport_Licences_$(Get-Date -Format 'yyyy-MM-dd').pdf"

# FORCE TLS 1.2 (Crucial for Power BI API calls in older PowerShell 5.1 environments)
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# ========================================
# SCRIPT START
# ========================================

Write-Host "========================================" -ForegroundColor Cyan
Write-Host "   Rapport PAGINATED & Export PDF" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

try {
    # --- STEP 1: LOGIN ---
    Write-Host "1. Connexion à Azure..." -ForegroundColor Yellow
    
    # We use --output json here to suppress random text output issues
    $azCheck = az account show --output json 2>&1
    if ($LASTEXITCODE -ne 0) { 
        Write-Host "   Need to login..." -ForegroundColor Gray
        az login --output none
    }
    
    az account set --subscription $SubscriptionId 2>&1 | Out-Null
    Write-Host "   Authentification réussie." -ForegroundColor Green

    # --- STEP 2: GET POWER BI TOKEN (ROBUST METHOD) ---
    Write-Host "2. Obtention du jeton Power BI..." -ForegroundColor Yellow
    
    # === THE FIX IS HERE ===
    # 1. Use --output json instead of tsv
    # 2. Parse the JSON using ConvertFrom-Json
    # 3. Select the .accessToken property directly
    # This ignores any CLI warnings (text) that might appear before/after the JSON
    $TokenJson = az account get-access-token --resource "https://analysis.windows.net/powerbi/api" --query "{accessToken:accessToken}" --output json | ConvertFrom-Json
    $PbiToken = $TokenJson.accessToken

    if (-not $PbiToken) { throw "Impossible d'obtenir le jeton Power BI." }
    
    $AuthHeader = @{ Authorization = "Bearer $PbiToken" }
    Write-Host "   Jeton acquis." -ForegroundColor Green

    # --- STEP 3: START CONTAINER JOB ---
    Write-Host "3. Lancement du conteneur ($JobName)..." -ForegroundColor Yellow
    
    # Capture the specific execution name from the start command
    $StartResponse = az containerapp job start --name $JobName --resource-group $ResourceGroup --output json | ConvertFrom-Json
    $ExecutionName = $StartResponse.name
    
    if (-not $ExecutionName) { throw "Échec du démarrage du job." }
    Write-Host "   Execution ID démarrée: $ExecutionName" -ForegroundColor Cyan

    # --- STEP 4: MONITOR JOB ---
    Write-Host "4. Attente de la fin de l'execution du conteneur..." -ForegroundColor Yellow
    
    $JobStatus = "Running"
    while ($true) {
        # Fetch status for THIS specific execution ID
        $StatusJson = az containerapp job execution show --name $JobName --resource-group $ResourceGroup --job-execution-name $ExecutionName --output json | ConvertFrom-Json
        
        # Azure CLI output can vary; checking multiple property paths
        if ($StatusJson.properties.status) { $JobStatus = $StatusJson.properties.status } 
        elseif ($StatusJson.status) { $JobStatus = $StatusJson.status } 

        Write-Host "   Status: $JobStatus" -ForegroundColor Gray

        # Break if finished
        if ($JobStatus -eq "Succeeded" -or $JobStatus -eq "Failed" -or $JobStatus -eq "Stopped") {
            break
        }

        Start-Sleep -Seconds 15
    }

    if ($JobStatus -ne "Succeeded") { throw "Le Job a échoué avec le statut: $JobStatus" }
    Write-Host "   Traitement SQL terminé avec succès !" -ForegroundColor Green

    # --- STEP 6: EXPORT TO PDF ---
    Write-Host "6. Génération du PDF vers $SavePath ..." -ForegroundColor Yellow
    
    $ExportUrl = "https://api.powerbi.com/v1.0/myorg/groups/$WorkspaceId/reports/$ReportId/ExportTo"
    
    # Using a compressed JSON string to avoid depth issues
    $Body = '{"format":"PDF","paginatedReportConfiguration":{}}'

    try {
        Write-Host "   Sending Request..." -ForegroundColor Gray
        $ExportResponse = Invoke-RestMethod -Uri $ExportUrl -Method Post -Headers $AuthHeader -Body $Body -ContentType "application/json"
        $ExportId = $ExportResponse.id
    } catch {
         # Enhanced Error Logging
         Write-Host "   [API ERROR] Status Code: $($_.Exception.Response.StatusCode)" -ForegroundColor Red
         if ($_.Exception.Response) {
             $Stream = $_.Exception.Response.GetResponseStream()
             if ($Stream) {
                 $Reader = New-Object System.IO.StreamReader($Stream)
                 $ErrorDetails = $Reader.ReadToEnd()
                 Write-Host "   [DETAILS] $ErrorDetails" -ForegroundColor Red
             }
         }
         throw "Erreur export API"
    }

    # Poll for completion
    $StatusUrl = "https://api.powerbi.com/v1.0/myorg/groups/$WorkspaceId/reports/$ReportId/exports/$ExportId"
    do {
        Start-Sleep -Seconds 5
        $StatusResponse = Invoke-RestMethod -Uri $StatusUrl -Method Get -Headers $AuthHeader
        $CurrentStatus = $StatusResponse.status
        $PercentComplete = $StatusResponse.percentComplete
        Write-Host "   Export Status: $CurrentStatus ($PercentComplete%)" -ForegroundColor Gray
    } while ($CurrentStatus -ne "Succeeded" -and $CurrentStatus -ne "Failed")

    if ($CurrentStatus -eq "Succeeded") {
        $FileUrl = $StatusResponse.resourceLocation
        Invoke-WebRequest -Uri $FileUrl -OutFile $SavePath -Headers $AuthHeader
        Write-Host "========================================" -ForegroundColor Green
        Write-Host "SUCCÈS: Rapport sauvegardé!" -ForegroundColor Green
        Write-Host "Fichier: $SavePath" -ForegroundColor Green
        Write-Host "========================================" -ForegroundColor Green
        Invoke-Item $SavePath
    } else {
        throw "L'exportation PDF a échoué."
    }

} catch {
    Write-Host "========================================" -ForegroundColor Red
    Write-Host "ERREUR: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "========================================" -ForegroundColor Red
}

Write-Host "Appuyez sur Entrée pour fermer..." -ForegroundColor Gray
$null = Read-Host