Write-Host "=== Blockchain Status ===" -ForegroundColor Cyan

$response = Invoke-RestMethod -Uri "http://localhost:5000/api/blockchain/status" -Method GET

Write-Host "Block count : $($response.length)"
Write-Host "IPFS live   : $($response.ipfs_available)"
Write-Host "Valid chain : $($response.valid)"
