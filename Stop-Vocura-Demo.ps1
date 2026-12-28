$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
# Stop only services that belong to this checkout and Compose project.
$ids=docker ps -q --filter 'label=com.docker.compose.project=vocura'
if ($LASTEXITCODE) {throw 'Docker not available'}
foreach($id in $ids){
    $root=docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' $id
    if ($LASTEXITCODE -or $root -ne $PSScriptRoot) { throw 'Check project ownership before stopping' }
}
if ($ids) {docker stop --time 30 @ids}
if ($LASTEXITCODE) { throw 'Verify service status' }
