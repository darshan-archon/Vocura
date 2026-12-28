# Run only from the working tree root, with the local Docker and Ollama services idle.
$ErrorActionPreference='Stop'
$OutputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=$OutputEncoding
$base='tests/qwen_retest'
function Invoke-CheckPython {
    python -B @args
    if($LASTEXITCODE){throw "Python test step failed: $args"}
}
Invoke-CheckPython "$base/prepare.py"
if(!(Test-Path "$base/runner.pid")){
    pwsh -NoProfile -File "$base/start.ps1"
    if ($LASTEXITCODE){throw 'Could not start isolated Ollama'}
}
Invoke-CheckPython "$base/manifest.py"
foreach($size in 3,4) {
    & "./$base/stack.ps1" $size up
    Start-Sleep -Seconds 14
    Invoke-CheckPython "$base/monitor.py" $size api
    & "./$base/post.ps1" $size
    Invoke-CheckPython "$base/monitor.py" $size unique
    & "./$base/stack.ps1" $size voice
    Invoke-CheckPython "$base/monitor.py" $size voice
    & "./$base/collect.ps1" $size
    if((Get-Content "$base/voice$size.jsonl").Count -lt 6){throw "Review voice $size"}
    & "./$base/stack.ps1" $size down
}
foreach($size in 4,3) {
    & "./$base/validate.ps1" $size
    if((Get-Content "$base/barge$size.db.jsonl").Count -lt 2){throw "Review interruption $size"}
    & "./$base/stack.ps1" $size down
}
Invoke-CheckPython "$base/stop.py"
Invoke-CheckPython "$base/summarize.py"
Invoke-CheckPython "$base/review.py"
Invoke-CheckPython "$base/verify.py"
Invoke-CheckPython "$base/compare_results.py"
