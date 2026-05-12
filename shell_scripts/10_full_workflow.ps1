# 10 - Full end-to-end workflow test
# Runs through the entire contract lifecycle in one script
# Create, sign, pay, submit, approve, final upload, verify chain

Write-Host "=== Full Workflow Test ===" -ForegroundColor Cyan
Write-Host "Running complete contract lifecycle..." -ForegroundColor Yellow
Write-Host ""

$BASE = "http://localhost:5000"

# Step 1 - Create contract
Write-Host "[ 1/7 ] Creating contract..." -ForegroundColor Yellow
$body = @{
    engineer    = "rfirm@gmail.com"
    client      = "rclient@gmail.com"
    title       = "End to End Test Contract"
    description = "Full workflow automated test"
    total_value = 5000
    terms = @{
        down_payment_pct     = 0.2
        late_fee_pct_per_day = 0.01
        max_late_fee_pct     = 0.1
        revision_limit       = 2
    }
    milestones = @(
        @{
            name        = "Test Milestone"
            description = "Single milestone for e2e test"
            amount      = 5000
            due_days    = 7
        }
    )
} | ConvertTo-Json -Depth 5

$c = Invoke-RestMethod -Uri "$BASE/api/contracts" -Method POST -ContentType "application/json" -Body $body
$contractId = $c.contract_id
Write-Host "    Contract ID : $contractId"

# Step 2 - Engineer signs
Write-Host "[ 2/7 ] Engineer signing..." -ForegroundColor Yellow
$r = Invoke-RestMethod -Uri "$BASE/api/contracts/$contractId/sign" -Method POST -ContentType "application/json" -Body (@{ signer = "rfirm@gmail.com" } | ConvertTo-Json)
Write-Host "    Status : $($r.status)"

# Step 3 - Client signs
Write-Host "[ 3/7 ] Client signing..." -ForegroundColor Yellow
$r = Invoke-RestMethod -Uri "$BASE/api/contracts/$contractId/sign" -Method POST -ContentType "application/json" -Body (@{ signer = "rclient@gmail.com" } | ConvertTo-Json)
Write-Host "    Status : $($r.status)"

# Step 4 - Down payment
Write-Host "[ 4/7 ] Client paying down payment..." -ForegroundColor Yellow
$r = Invoke-RestMethod -Uri "$BASE/api/contracts/$contractId/down-payment" -Method POST -ContentType "application/json" -Body (@{ client = "rclient@gmail.com" } | ConvertTo-Json)
Write-Host "    Status : $($r.status)"

# Get milestone ID
$contract = Invoke-RestMethod -Uri "$BASE/api/contracts/$contractId" -Method GET
$milestoneId = ($contract.contract.milestones.PSObject.Properties | Select-Object -First 1).Name
Write-Host "    Milestone ID : $milestoneId"

# Step 5 - Submit watermarked file
Write-Host "[ 5/7 ] Submitting watermarked deliverable..." -ForegroundColor Yellow
$testFile = "$env:TEMP\e2e_watermarked.txt"
Set-Content -Path $testFile -Value "Watermarked deliverable for e2e test."
$r = Invoke-RestMethod -Uri "$BASE/api/contracts/$contractId/milestones/$milestoneId/submit" -Method POST -Form @{ engineer = "rfirm@gmail.com"; file = Get-Item $testFile }
Write-Host "    Watermarked CID : $($r.watermarked_cid)"

# Step 6 - Approve and release payment
Write-Host "[ 6/7 ] Client approving milestone..." -ForegroundColor Yellow
$r = Invoke-RestMethod -Uri "$BASE/api/contracts/$contractId/milestones/$milestoneId/approve" -Method POST -ContentType "application/json" -Body (@{ client = "rclient@gmail.com" } | ConvertTo-Json)
Write-Host "    Paid : $($r.paid)"

# Step 7 - Submit final file
Write-Host "[ 7/7 ] Submitting final deliverable..." -ForegroundColor Yellow
$finalFile = "$env:TEMP\e2e_final.txt"
Set-Content -Path $finalFile -Value "Final unwatermarked deliverable for e2e test."
$r = Invoke-RestMethod -Uri "$BASE/api/contracts/$contractId/milestones/$milestoneId/final" -Method POST -Form @{ engineer = "rfirm@gmail.com"; file = Get-Item $finalFile }
Write-Host "    Final CID : $($r.final_cid)"

# Final - chain status
Write-Host ""
Write-Host "=== Final Chain Status ===" -ForegroundColor Cyan
$status = Invoke-RestMethod -Uri "$BASE/api/blockchain/status" -Method GET
Write-Host "Block count  : $($status.length)"
Write-Host "Chain valid  : $($status.valid)"
Write-Host ""
Write-Host "Full workflow completed successfully." -ForegroundColor Green
