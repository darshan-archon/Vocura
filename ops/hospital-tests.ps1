# Disposable database only. No web ports, cloud speech, or live hospital.
$ErrorActionPreference = 'Stop'
$project = 'vqisolated' + [guid]::NewGuid().ToString('N').Substring(0,12)
$env:VOCURA_MEDIA_IP = '127.0.0.1'
$env:VOCURA_TEST_SECRET = 'isolated-' + [guid]::NewGuid().ToString('N')
$env:ARM = 'qwen2.5:3b'
function Invoke-HospitalTests {
    docker compose -p $project --env-file tests/context_eval/isolated.conf -f tests/browser/recovery.compose.yaml -f tests/browser/offline.compose.yaml -f tests/browser/direct.compose.yaml -f tests/context_eval/overlay.yaml @args
    if ($LASTEXITCODE) {throw 'Synthetic hospital test command failed'}
}
try {
    Invoke-HospitalTests up --no-build --pull never -d --wait db
    Invoke-HospitalTests exec -T db createdb -U postgres hospital
    Invoke-HospitalTests run --no-deps --rm --pull never -T hospital python -B -m unittest discover
} finally {
    Invoke-HospitalTests down
}
