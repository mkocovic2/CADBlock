Write-Host "=== Submit Milestone Deliverable ===" -ForegroundColor Cyan

$contractId  = "PASTE_CONTRACT_ID_HERE"
$milestoneId = "PASTE_MILESTONE_ID_HERE"

$testFile = "$env:TEMP\test_deliverable.txt"
Set-Content -Path $testFile -Value "This is a test watermarked deliverable file."

$form = @{
    engineer  = "rfirm@gmail.com"
    file      = Get-Item $testFile
}

$response = Invoke-RestMethod `
    -Uri "http://localhost:5000/api/contracts/$contractId/milestones/$milestoneId/submit" `
    -Method POST `
    -Form $form

Write-Host "Success          : $($response.success)"
Write-Host "Watermarked CID  : $($response.watermarked_cid)"
Write-Host "File hash        : $($response.file_hash)"
Write-Host "Gateway URL      : $($response.gateway)"
