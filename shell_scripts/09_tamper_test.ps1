# 09 - Tamper detection test
# Checks chain validity before and after simulating a tamper
# The chain should report invalid after tampering

Write-Host "=== Tamper Detection Test ===" -ForegroundColor Cyan

# Step 1 - check chain is currently valid
$before = Invoke-RestMethod -Uri "http://localhost:5000/api/blockchain/status" -Method GET
Write-Host "Chain valid before tamper : $($before.valid)"
Write-Host "Block count               : $($before.length)"

# Step 2 - read the chain file and modify a transaction directly
$chainFile = "C:\Users\micha\Desktop\New folder (5)\chain_data.json"

if (Test-Path $chainFile) {
    Write-Host ""
    Write-Host "Tampering with chain file..." -ForegroundColor Red

    $raw     = Get-Content $chainFile -Raw
    $tampered = $raw -replace '"actor":', '"actor_TAMPERED":'
    Set-Content -Path $chainFile -Value $tampered

    # Step 3 - check chain is now invalid
    $after = Invoke-RestMethod -Uri "http://localhost:5000/api/blockchain/status" -Method GET
    Write-Host "Chain valid after tamper  : $($after.valid)"

    # Step 4 - restore original
    Set-Content -Path $chainFile -Value $raw
    Write-Host "Chain file restored."
} else {
    Write-Host "Chain file not found at $chainFile — update the path if needed." -ForegroundColor Yellow
}
