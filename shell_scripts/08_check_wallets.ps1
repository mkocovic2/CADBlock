Write-Host "=== Wallet Balances ===" -ForegroundColor Cyan

$response = Invoke-RestMethod -Uri "http://localhost:5000/api/wallets" -Method GET

foreach ($wallet in $response.wallets) {
    Write-Host ""
    Write-Host "Wallet ID : $($wallet.wallet_id)"
    Write-Host "Type      : $($wallet.wallet_type)"
    Write-Host "Balance   : $($wallet.balance)"
}
