$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$version = & py -3.13 -c "import platform; print(platform.python_version())"
if ($LASTEXITCODE -ne 0 -or $version -ne '3.13.5') { throw 'Install exact Python 3.13.5 (64-bit) before setup.' }
if (!(Test-Path .\.venv\Scripts\python.exe)) {
    & py -3.13 -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'venv failed' }
}
$venvVersion = & .\.venv\Scripts\python.exe -c "import platform; print(platform.python_version())"
if ($LASTEXITCODE -ne 0 -or $venvVersion -ne '3.13.5') { throw 'Existing .venv is not Python 3.13.5. Keep it unchanged and use a separate 3.13.5 environment.' }
& .\.venv\Scripts\python.exe -m pip install -r requirements_expanded.txt mysql-connector-python==9.7.0
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
& .\.venv\Scripts\python.exe Verify_Baseline_Package.py --workbook 'DATA FILE.xlsx'
if ($LASTEXITCODE -ne 0) { throw 'Preflight failed' }
Write-Host 'Setup complete. Run .\Run_Forecast.bat'
