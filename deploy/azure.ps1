<#
  Deploys HydroSense (Streamlit) to Azure App Service (Linux, Python 3.12). Spec section 13.

  Share the IPL auction app's B1 plan (no extra cost):
      .\deploy\azure.ps1 -SharePlanWith ipl-auction-vhbiw
  Own plan (B1 is about US$13 a month on Azure for Students credit):
      .\deploy\azure.ps1
  Redeploy: run the same command again; it reuses the saved app name.

  Needs: Azure CLI (az) signed in with `az login`, and `hydro boundaries` run so artefacts/ exists.
#>
param(
  [string]$Name = "",
  [string]$Group = "hydrosense-rg",
  [string]$Location = "indiasouthcentral",
  [ValidateSet("F1", "B1", "B2", "S1")][string]$Sku = "B1",
  [string]$SharePlanWith = ""
)
# "Continue": az writes warnings to stderr, which Windows PowerShell 5.1 would turn into fatal
# errors under "Stop". Failures are detected by exit code in Run() instead.
$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$nameFile = Join-Path $PSScriptRoot ".azure-app-name"

function Run([string]$what, [scriptblock]$cmd) {
  Write-Host "-> $what" -ForegroundColor Cyan
  & $cmd
  if ($LASTEXITCODE -ne 0) { throw "Failed: $what" }
}

# 1. Checks.
if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
  $env:Path += ";C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin"
  if (-not (Get-Command az -ErrorAction SilentlyContinue)) {
    throw "Azure CLI not found. Install it with:  winget install -e --id Microsoft.AzureCLI"
  }
}
$account = az account show --query "{name:name, user:user.name}" -o tsv 2>$null
if ($LASTEXITCODE -ne 0) { throw "Not signed in. Run:  az login" }
Write-Host "Azure subscription: $account" -ForegroundColor Green
if (-not (Test-Path (Join-Path $root "artefacts\districts.geojson"))) {
  throw "artefacts\districts.geojson is missing. Run the pipeline (hydro boundaries) first."
}

# Sharing a plan: the app uses the plan's region but keeps its own resource group.
$planId = ""
if ($SharePlanWith) {
  $info = az webapp list --query "[?name=='$SharePlanWith'] | [0].{plan:appServicePlanId, group:resourceGroup, location:location}" -o json | ConvertFrom-Json
  if (-not $info) { throw "Web app $SharePlanWith not found in this subscription." }
  $planId = $info.plan
  $Location = ($info.location -replace "\s", "").ToLower()  # "India South Central" -> indiasouthcentral
  Write-Host "Sharing plan $planId ($Location); the app gets its own resource group $Group" -ForegroundColor Green
}

if (-not $Name) {
  if (Test-Path $nameFile) { $Name = (Get-Content $nameFile -Raw).Trim() }
  else {
    $suffix = -join ((97..122) | Get-Random -Count 5 | ForEach-Object { [char]$_ })
    $Name = "hydrosense-$suffix"
  }
}
Set-Content -Path $nameFile -Value $Name -Encoding ascii

# 2. Package: app code, config, exported artefacts and a build id. Zipped outside the repo
# because OneDrive briefly locks freshly written files while it syncs them.
$build = (Get-Date).ToUniversalTime().ToString("yyyyMMddTHHmmss")
New-Item -ItemType Directory -Force -Path (Join-Path $root "static") | Out-Null
Set-Content -Path (Join-Path $root "static\build.json") -Value "{`"build`": `"$build`"}" -Encoding ascii
$stage = Join-Path $env:TEMP "hydrosense-deploy"
$zip = Join-Path $env:TEMP "hydrosense-deploy.zip"
$items = @("streamlit_app.py", "requirements.txt", ".streamlit", "hydrosense", "config", "artefacts", "static", "data\manifest.json")
for ($try = 1; $try -le 5; $try++) {
  try {
    if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
    New-Item -ItemType Directory -Path $stage | Out-Null
    foreach ($item in $items) {
      $src = Join-Path $root $item
      if (-not (Test-Path $src)) { continue }
      $dest = Join-Path $stage $item
      New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dest) | Out-Null
      Copy-Item $src $dest -Recurse -Force -ErrorAction Stop
    }
    Get-ChildItem $stage -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force
    if (Test-Path $zip) { Remove-Item $zip -Force }
    # Windows' tar.exe writes forward-slash zip paths; PowerShell 5.1's Compress-Archive writes
    # backslashes, which Linux App Service cannot unpack.
    $top = @(Get-ChildItem -Path $stage -Name -Force)
    & "$env:SystemRoot\System32\tar.exe" -a -c -f $zip -C $stage @top
    if ($LASTEXITCODE -ne 0) { throw "tar exited with $LASTEXITCODE" }
    break
  } catch {
    Write-Host "Packaging attempt $try failed ($($_.Exception.Message)); retrying..." -ForegroundColor Yellow
    Start-Sleep -Seconds 3
  }
}
if (-not (Test-Path $zip)) { throw "Could not create $zip" }
Write-Host "Package: $([math]::Round((Get-Item $zip).Length / 1MB, 1)) MB, build $build"

# 3. Create the resources once.
$exists = $false
if ((az group exists --name $Group) -eq "true") {
  $exists = [bool](az webapp list --resource-group $Group --query "[?name=='$Name'].name" -o tsv)
}
if (-not $exists) {
  if (-not $planId) {
    # Student subscriptions only allow a few regions: pick an allowed one if needed.
    $allowed = @(az policy assignment list --query "[].parameters.listOfAllowedLocations.value[]" -o tsv)
    if ($allowed.Count -gt 0 -and $allowed -notcontains $Location) {
      $prefer = @("indiasouthcentral", "southindia", "centralindia", "westindia", "eastasia", "malaysiawest", "koreacentral")
      $pick = $prefer | Where-Object { $allowed -contains $_ } | Select-Object -First 1
      if (-not $pick) { $pick = $allowed[0] }
      Write-Host "Region $Location is not allowed; using $pick." -ForegroundColor Yellow
      $Location = $pick
    }
    if ((az group exists --name $Group) -ne "true") {
      Run "resource group $Group in $Location" { az group create --name $Group --location $Location -o none }
    }
    $plan = "$Name-plan"
    $hasPlan = az appservice plan list --resource-group $Group --query "[?name=='$plan'].id" -o tsv
    if (-not $hasPlan) {
      Run "App Service plan $plan ($Sku, Linux)" {
        az appservice plan create --name $plan --resource-group $Group --location $Location --is-linux --sku $Sku -o none
      }
      $hasPlan = az appservice plan list --resource-group $Group --query "[?name=='$plan'].id" -o tsv
    }
    $planId = $hasPlan
  }
  if ((az group exists --name $Group) -ne "true") {
    Run "resource group $Group in $Location" { az group create --name $Group --location $Location -o none }
  }
  Run "web app $Name (PYTHON:3.12)" {
    az webapp create --name $Name --resource-group $Group --plan $planId --runtime "PYTHON:3.12" -o none
  }
}
else {
  Write-Host "Web app $Name already exists: redeploying." -ForegroundColor Green
}

# 4. Settings: Streamlit start command, web sockets (Streamlit needs them), build on deploy, HTTPS.
$startup = "python -m streamlit run streamlit_app.py --server.port 8000 --server.address 0.0.0.0"
Run "configure startup and web sockets" {
  az webapp config set --name $Name --resource-group $Group --startup-file $startup --web-sockets-enabled true --always-on true -o none
}
Run "app settings" {
  az webapp config appsettings set --name $Name --resource-group $Group -o none --settings `
    SCM_DO_BUILD_DURING_DEPLOYMENT=true `
    WEBSITES_PORT=8000 `
    WEBSITES_CONTAINER_START_TIME_LIMIT=600
}
Run "HTTPS only" { az webapp update --name $Name --resource-group $Group --https-only true -o none }

# 5. Upload (Azure installs requirements.txt during the deploy) and wait for this build.
# --async: the synchronous call can end in a Kudu 504 while the build is still running fine,
# so success is judged only by the live build id below.
Run "deploy $zip" { az webapp deploy --name $Name --resource-group $Group --src-path $zip --type zip --async true -o none }

$url = "https://$Name.azurewebsites.net"
function Wait-Live([int]$tries) {
  for ($i = 0; $i -lt $tries; $i++) {
    try {
      $b = Invoke-RestMethod -Uri "$url/app/static/build.json?v=$i" -TimeoutSec 15
      if ($b.build -eq $build) { return $true }
    } catch { }
    Start-Sleep -Seconds 10
  }
  return $false
}
Write-Host "Waiting for $url to serve build $build (the first deploy installs packages: a few minutes) ..."
if (-not (Wait-Live 36)) {
  Write-Host "Still serving the old build: stopping and starting the app." -ForegroundColor Yellow
  Run "stop" { az webapp stop --name $Name --resource-group $Group -o none }
  Start-Sleep -Seconds 5
  Run "start" { az webapp start --name $Name --resource-group $Group -o none }
  if (-not (Wait-Live 36)) {
    Write-Host "Deployed, but the new build did not answer yet. Logs:  az webapp log tail --name $Name --resource-group $Group" -ForegroundColor Yellow
    exit 1
  }
}
Write-Host "Live: $url" -ForegroundColor Green
