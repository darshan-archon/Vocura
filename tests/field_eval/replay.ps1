param([ValidateSet("paired","holdout","fresh")][string]$InputSet="paired",
      [Parameter(Mandatory=$true)][string]$Out)
$ErrorActionPreference="Stop"
$OutputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=$OutputEncoding
if(Test-Path -LiteralPath $Out){throw 'Use a fresh output file'}
$name="run"+[guid]::NewGuid().ToString("N").Substring(0,12)
$cases=Get-Content "tests/field_eval/$InputSet.json" -Raw -Encoding utf8 | ConvertFrom-Json
$data=foreach ($g in $cases.PSObject.Properties){
  foreach($text in $g.Value){@{($g.Name)=$text}}
  @{($g.Name)=$null}
}
$data|ConvertTo-Json -Compress|docker exec -i vqbench3-api-1 python -B /bench/adaptive.py $name
if($LASTEXITCODE){throw 'Synthetic replay failed'}
docker exec vqbench3-api-1 python -B /bench/adaptive.py $name export | ConvertFrom-Json | ForEach-Object {
    $_|Select-Object case,text,answer,ms,stage,staff,urgent,booked,engine,author,dispatch,language,topics |
        ConvertTo-Json -Depth 8 -Compress
} | Out-File $Out -NoClobber -Encoding utf8
if($LASTEXITCODE){throw 'Export failed'}
