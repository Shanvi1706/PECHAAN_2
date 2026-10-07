# Run this script as ADMINISTRATOR to deploy the fixed backend
# Right-click → "Run with PowerShell (Admin)"

$src = "C:\Users\kinsh\Downloads\Cyberjoar AI\PECHAAN\windows-exe\build\dist\pehchan-backend"
$dst = "C:\Program Files\PECHAAN\resources\backend"

Write-Host "Stopping backend..." -ForegroundColor Cyan
Stop-Process -Name "pehchan-backend" -Force -ErrorAction SilentlyContinue
Start-Sleep -Seconds 2

Write-Host "Deploying new backend..." -ForegroundColor Cyan
Remove-Item -LiteralPath "$dst\_internal" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item -LiteralPath "$src\_internal" -Destination "$dst\_internal" -Recurse -Force
Copy-Item -LiteralPath "$src\pehchan-backend.exe" -Destination "$dst\pehchan-backend.exe" -Force

# Fix broken VC runtime DLLs by copying from System32
Write-Host "Replacing VC runtime DLLs from System32..." -ForegroundColor Cyan
$vcDlls = @("msvcp140.dll", "MSVCP140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll")
foreach ($dll in $vcDlls) {
    $sysSrc = "C:\Windows\System32\$dll"
    $dllDst = "$dst\_internal\$dll"
    if (Test-Path $sysSrc) {
        Copy-Item -LiteralPath $sysSrc -Destination $dllDst -Force
        Write-Host "  $dll replaced" -ForegroundColor Gray
    } else {
        Write-Host "  WARNING: $sysSrc not found" -ForegroundColor Yellow
    }
}

Write-Host "Verifying..." -ForegroundColor Cyan
if ((Get-Item "$dst\pehchan-backend.exe").Length -gt 100mb) {
    Write-Host "SUCCESS: Backend deployed!" -ForegroundColor Green
} else {
    Write-Host "FAILED: File too small - permission error" -ForegroundColor Red
}
