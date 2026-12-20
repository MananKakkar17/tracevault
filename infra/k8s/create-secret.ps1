# Builds the Kubernetes secret from your .env without printing any value.
#   powershell -File infra/k8s/create-secret.ps1
# Needs: kubectl, and the namespace to exist (kubectl apply -k infra/k8s first).
$ErrorActionPreference = "Stop"
$root = Resolve-Path (Join-Path $PSScriptRoot "..\..")
$keep = "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB", "QDRANT_API_KEY", "GROQ_API_KEY",
        "JWT_SECRET", "DEMO_PASSWORD", "METRICS_TOKEN", "BOOTSTRAP_ADMIN_USER", "BOOTSTRAP_ADMIN_PASSWORD"
$lines = Get-Content (Join-Path $root ".env") | Where-Object {
    $name = ($_ -split "=", 2)[0]
    $keep -contains $name
}
if (-not $lines) { throw "No matching keys found in .env" }
$temp = New-TemporaryFile
try {
    Set-Content -Path $temp -Value $lines -Encoding ascii
    kubectl create secret generic tracevault-secrets --namespace tracevault --from-env-file=$temp `
        --dry-run=client -o yaml | kubectl apply -f -
} finally {
    Remove-Item $temp -Force
}
Write-Host "Secret tracevault-secrets is in place (values were not printed)."
