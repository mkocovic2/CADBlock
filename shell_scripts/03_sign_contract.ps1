Write-Host "=== Sign Contract ===" -ForegroundColor Cyan

$contractId = "PASTE_CONTRACT_ID_HERE"

Write-Host "Engineer signing..." -ForegroundColor Yellow
$engineerSign = @{ signer = "rfirm@gmail.com" } | ConvertTo-Json

$r1 = Invoke-RestMethod `
    -Uri "http://localhost:5000/api/contracts/$contractId/sign" `
    -Method POST `
    -ContentType "application/json" `
    -Body $engineerSign

Write-Host "Engineer sign success : $($r1.success)"
Write-Host "New status            : $($r1.status)"

Write-Host ""
Write-Host "Client signing..." -ForegroundColor Yellow
$clientSign = @{ signer = "rclient@gmail.com" } | ConvertTo-Json

$r2 = Invoke-RestMethod `
    -Uri "http://localhost:5000/api/contracts/$contractId/sign" `
    -Method POST `
    -ContentType "application/json" `
    -Body $clientSign

Write-Host "Client sign success : $($r2.success)"
Write-Host "New status          : $($r2.status)"
