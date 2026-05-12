Write-Host "=== Submit Final Deliverable ===" -ForegroundColor Cyan

$contractId  = "PASTE_CONTRACT_ID_HERE"
$milestoneId = "PASTE_MILESTONE_ID_HERE"

$finalFile = "$env:TEMP\test_final.txt"
Set-Content -Path $finalFile -Value "This is the FINAL unwatermarked deliverable. Full resolution."

$form = @{
    engineer = "rfirm@gmail.com"
    file     = Get-Item $finalFile
}

$response = Invoke-RestMethod `
    -Uri "http://localhost:5000/api/contracts/$contractId/milestones/$milestoneId/final" `
    -Method POST `
    -Form $form

Write-Host "Success      : $($response.success)"
Write-Host "Final CID    : $($response.final_cid)"
Write-Host "File hash    : $($response.file_hash)"
Write-Host "Gateway URL  : $($response.gateway)"
