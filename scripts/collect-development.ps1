param([Parameter(Mandatory=$true)][string]$Driver,
      [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]*$')][string]$BatchName = 'development-v1',
      [int]$Seed = 1107,
      [string]$Sites = 'configs/sites.csv',
      [ValidateRange(1, 100)][int]$Visits = 1,
      [ValidateSet('unspecified', 'user-terminal', 'agent')][string]$LaunchContext = 'unspecified')
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'use-d-drive.ps1')
$collectionPython = Join-Path $repoRoot '.venv\Scripts\python.exe'
$folder = Join-Path $repoRoot "data\development\$BatchName"
if (Test-Path -LiteralPath $folder) { throw 'Batch exists; preserve it and choose a new name.' }
if (-not (Test-Path -LiteralPath $Driver)) { throw 'Explicit cached Chrome driver missing.' }
@'
from peekaboo.collect import executable
assert executable('tshark') and executable('dumpcap'), 'Install or locate Wireshark before collecting'
'@ | & $collectionPython -
if ($LASTEXITCODE -ne 0) { throw 'Capture prerequisite check failed.' }
$plannedSites = @((Import-Csv (Join-Path $repoRoot $Sites)).site_id)
New-Item -ItemType Directory -Path $folder | Out-Null
@{role='development'; sites=$Sites; planned_sites=$plannedSites; visits_per_site=$Visits; seed=$Seed;
  launch_context=$LaunchContext; powershell_version=$PSVersionTable.PSVersion.ToString();
  window_seconds=20; reserved_final_test=$false} | ConvertTo-Json | Set-Content (Join-Path $folder 'purpose.json')
$env:SE_OFFLINE = 'true'
Push-Location $repoRoot
try {
    & $collectionPython -m peekaboo collect --sites $Sites --output $folder --visits $Visits --seconds 20 --pause 10 --seed $Seed --driver $Driver
    exit $LASTEXITCODE
} finally { Pop-Location }
