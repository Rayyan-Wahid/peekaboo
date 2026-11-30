param([Parameter(Mandatory=$true)][ValidateRange(1,3)][int]$Session)
$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'use-d-drive.ps1')
$folder = Join-Path $repoRoot "data/reserved/defense-v1/session-$Session"
if (Test-Path -LiteralPath $folder) { throw "Session already exists. Preserve $folder." }
$sites = Join-Path $repoRoot 'configs/sites.csv'
$model = Join-Path $repoRoot 'models/experiment-v1/baseline.joblib'
if ((Get-FileHash $model).Hash -ne '0caf1addba09aa7bd183762881ad708af17ee4dbd2dfd4c065857e56b9ce5544' -or
    (Get-FileHash $sites).Hash -ne 'f852c8e5757275458b05105033ac63fe3ce4e2a803d7889624477e1e63371eba') { throw 'Frozen inputs differ from the protocol.' }
$python = Join-Path $repoRoot '.venv/Scripts/python.exe'
@'
from peekaboo.collect import executable
assert executable('tshark') and executable('dumpcap'), 'Wireshark capture tools missing'
'@ | & $python -
if ($LASTEXITCODE -ne 0) { throw 'Capture tools check failed.' }
$version = (Get-Item 'C:/Program Files/Google/Chrome/Application/chrome.exe').VersionInfo.ProductVersion
if ($version -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw 'Could not identify Chrome version.' }
$cache = Join-Path $repoRoot ".cache/drivers/$version"
$driver = Join-Path $cache 'chromedriver-win64/chromedriver.exe'
if (-not (Test-Path -LiteralPath $driver)) {
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    $zip = Join-Path $cache 'chromedriver-win64.zip'
    Invoke-WebRequest -UseBasicParsing -Uri "https://storage.googleapis.com/chrome-for-testing-public/$version/win64/chromedriver-win64.zip" -OutFile $zip
    Expand-Archive -LiteralPath $zip -DestinationPath $cache -Force
}
$driverVersion = & $driver --version
if ($LASTEXITCODE -ne 0 -or $driverVersion -notlike "ChromeDriver $version *") { throw 'ChromeDriver version check failed.' }
$seed = 2300 + $Session
New-Item -ItemType Directory -Path $folder | Out-Null
@{role='reserved'; reserved_final_test=$true; session_number=$Session; seed=$seed;
  planned_sites=@((Import-Csv $sites).site_id); visits_per_site=1; window_seconds=20;
  protocol_sha256=(Get-FileHash (Join-Path $repoRoot 'docs/reserved-defense-evaluation.md')).Hash
} | ConvertTo-Json | Set-Content (Join-Path $folder 'purpose.json')
$env:SE_OFFLINE = 'true'
Push-Location $repoRoot
try {
    & $python -m peekaboo collect --sites $sites --output $folder --visits 1 --seconds 20 --pause 10 --seed $seed --driver $driver
    exit $LASTEXITCODE
} finally { Pop-Location }
