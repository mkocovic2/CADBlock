Write-Host "=== Create Contract ===" -ForegroundColor Cyan

$body = @{
    engineer    = "rfirm@gmail.com"
    client      = "rclient@gmail.com"
    title       = "Test Engineering Project"
    description = "Automated test contract"
    total_value = 10000
    terms = @{
        down_payment_pct     = 0.2
        late_fee_pct_per_day = 0.01
        max_late_fee_pct     = 0.1
        revision_limit       = 3
    }
    milestones = @(
        @{
            name        = "Initial Design"
            description = "First milestone"
            amount      = 4000
            due_days    = 14
        },
        @{
            name        = "Final Delivery"
            description = "Second milestone"
            amount      = 6000
            due_days    = 30
        }
    )
} | ConvertTo-Json -Depth 5

$response = Invoke-RestMethod `
    -Uri "http://localhost:5000/api/contracts" `
    -Method POST `
    -ContentType "application/json" `
    -Body $body

Write-Host "Success      : $($response.success)"
Write-Host "Contract ID  : $($response.contract_id)"
