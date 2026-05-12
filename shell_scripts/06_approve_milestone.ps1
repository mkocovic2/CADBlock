Write-Host "=== Approve Milestone ===" -ForegroundColor Cyan

$contractId  = "PASTE_CONTRACT_ID_HERE"
$milestoneId = "PASTE_MILESTONE_ID_HERE"

$body = @{
    client = "rclient@gmail.com"
} | ConvertTo-Json

$response = Invoke-RestMethod `
    -Uri "http://localhost:5000/api/contracts/$contractId/milestones/$milestoneId/approve" `
    -Method POST `
    -ContentType "application/json" `
    -Body $body

Write-Host "Success        : $($response.success)"
Write-Host "Paid           : $($response.paid)"
Write-Host "Amount paid    : $($response.amount)"
