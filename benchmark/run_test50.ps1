$ErrorActionPreference = "Stop"

$env:LLM_REASONING_EFFORT = "low"
$env:LLM_MAX_RETRY_DELAY_SEC = "600"
$env:LLM_MAX_RETRIES = "40"

$running = docker ps -q --filter "name=^/argus-hydradb$"
if (-not $running) {
    Write-Host "[test50] Starting argus-hydradb container..."
    docker start argus-hydradb | Out-Null
    Start-Sleep -Seconds 3
}

$systems = @(
    @{ name = "ours";        live = $true },
    @{ name = "hybrid";      live = $true },
    @{ name = "graph_off";   live = $false },
    @{ name = "same_budget"; live = $true },
    @{ name = "vector";      live = $true }
)

foreach ($entry in $systems) {
    $sys = $entry.name
    $outFile = "benchmark/results/cnli_test50_${sys}.json"
    if (Test-Path $outFile) {
        Write-Host "[test50] Skipping $sys (already completed: $outFile)"
        continue
    }

    Write-Host "[test50] Running system=$sys (live=$($entry.live))..."
    $cmdArgs = @("-m", "benchmark.contract_nli", "--eval", "--split", "test50", "--system", $sys, "--workers", "1")
    if ($entry.live) {
        $cmdArgs += "--live"
    }
    & .venv\Scripts\python.exe @cmdArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Error "[test50] Failed on system=$sys (exit $LASTEXITCODE). Re-run .\benchmark\run_test50.ps1 to resume from cache."
        exit $LASTEXITCODE
    }
}

Write-Host "[test50] Computing paired bootstrap CIs & exact McNemar p-values..."
& .venv\Scripts\python.exe -m benchmark.stats --split test50
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[test50] Verifying consistency & syncing README.md..."
& .venv\Scripts\python.exe -m benchmark.verify --split test50 --sync-readme
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host "[test50] Done! All 5 systems evaluated and verified."
