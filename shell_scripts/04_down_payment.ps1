Write-Host "=== Down Payment ===" -ForegroundColor Cyan

$contractId = "PASTE_CONTRACT_ID_HERE"

$body = @{
    client = "rclient@gmail.com"
} | ConvertTo-Json

$response = Invoke-RestMethod `
    -Uri "http://localhost:5000/api/contracts/$contractId/down-payment" `
    -Method POST `
    -ContentType "application/json" `
    -Body $body

Write-Host "Success    : $($response.success)"
Write-Host "New status : $($response.status)"
Write-Host "Amount     : $($response.amount)"
