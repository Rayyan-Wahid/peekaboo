$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'use-d-drive.ps1')
$protocolPath = Join-Path $repoRoot 'models/session-candidate-v1/protocol.json'
$protocol = Get-Content -LiteralPath $protocolPath -Raw | ConvertFrom-Json
$folder = Join-Path $repoRoot "data/development/$($protocol.batch)"
if (Test-Path -LiteralPath $folder) { throw 'Pilot folder already exists. Preserve it and share its output.' }
foreach ($name in @('baseline', 'candidate')) {
    $model = if ($name -eq 'baseline') { 'models/experiment-v1/baseline.joblib' } else { 'models/session-candidate-v1/baseline.joblib' }
    $hash = (Get-FileHash -LiteralPath (Join-Path $repoRoot $model) -Algorithm SHA256).Hash.ToLower()
    if ($hash -ne $protocol."$($name)_sha256") { throw "Frozen $name model changed." }
}
$sitesPath = Join-Path $repoRoot 'configs/sites.csv'
if ((Get-FileHash -LiteralPath $sitesPath -Algorithm SHA256).Hash.ToLower() -ne $protocol.sites_sha256) {
    throw 'Website list changed since model freeze.'
}
$version = (Get-Item 'C:/Program Files/Google/Chrome/Application/chrome.exe').VersionInfo.ProductVersion
$driver = Join-Path $repoRoot ".cache/drivers/$version/chromedriver-win64/chromedriver.exe"
if (-not (Test-Path -LiteralPath $driver)) { throw "Matching cached driver missing for Chrome $version. Share this message." }
$driverVersion = & $driver --version
if ($LASTEXITCODE -ne 0 -or $driverVersion -notlike "ChromeDriver $version *") { throw 'Driver version check failed.' }
$collectionPython = Join-Path $repoRoot '.venv/Scripts/python.exe'
$analysisPython = Join-Path $repoRoot '.venv-research/Scripts/python.exe'
@'
from peekaboo.collect import executable
assert executable('tshark') and executable('dumpcap'), 'Wireshark capture tools missing'
'@ | & $collectionPython -
if ($LASTEXITCODE -ne 0) { throw 'Capture prerequisite check failed.' }
New-Item -ItemType Directory -Path $folder | Out-Null
@{role='development'; comparison_protocol_sha256=(Get-FileHash -LiteralPath $protocolPath -Algorithm SHA256).Hash.ToLower();
  planned_sites=$protocol.planned_sites; visits_per_site=$protocol.visits_per_site; seed=$protocol.seed;
  window_seconds=$protocol.window_seconds; reserved_final_test=$false; launch_context='user-terminal';
  powershell_version=$PSVersionTable.PSVersion.ToString(); purpose=$protocol.purpose} |
  ConvertTo-Json -Depth 4 | Set-Content (Join-Path $folder 'purpose.json')
$env:SE_OFFLINE = 'true'
Push-Location $repoRoot
try {
    & $collectionPython -m peekaboo collect --sites $sitesPath --output $folder --visits $protocol.visits_per_site --seconds $protocol.window_seconds --pause 10 --seed $protocol.seed --driver $driver
    if ($LASTEXITCODE -ne 0) { Write-Warning 'Some visits failed. They will remain in the comparison report.' }
    & $analysisPython (Join-Path $PSScriptRoot 'evaluate-prospective.py')
    if ($LASTEXITCODE -ne 0) { throw 'Comparison failed. Preserve the output and share this error.' }
} finally { Pop-Location }
