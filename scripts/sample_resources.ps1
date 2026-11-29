# Part F5: sample CPU and memory of every pod in the namespace while the pipeline works,
# so requests and limits are set from measurements.
#   powershell -File scripts/sample_resources.ps1 -Out eval/results/resources/top.txt -Minutes 300
param(
    [string]$Out = "eval/results/resources/top-samples.txt",
    [int]$Minutes = 300,
    [int]$Every = 30,
    [string]$Context = "rahbar",
    [string]$Namespace = "rahbar"
)
$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')
New-Item -ItemType Directory -Force (Split-Path $Out) | Out-Null
$deadline = (Get-Date).AddMinutes($Minutes)
while ((Get-Date) -lt $deadline) {
    $stamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
    $rows = kubectl --context=$Context -n $Namespace top pods --no-headers 2>$null
    foreach ($row in $rows) { Add-Content -Path $Out -Value "$stamp $row" -Encoding utf8 }
    Start-Sleep -Seconds $Every
}
