<#
.SYNOPSIS
Prepares an isolated Word notes keyboard-check host and private resident profile.
.DESCRIPTION
Preparation only: no resident is stopped/started, no Word document is opened,
and no installed preferences are read or changed. The host requires separate
explicit --keyboard-desktop arguments and a verified original resident PID.
#>
param([switch]$UseQueueGate, [string[]]$Role = @())
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
. (Join-Path $projectRoot 'windows/build-common.ps1')
. (Join-Path $projectRoot 'tools/workspace.ps1')
foreach ($item in $Role) {
    if ($item -notin @('unicode','balaram','plain','itrans','devanagari','bengali','letter','unicode-tracked')) { throw ('Unknown keyboard test role: ' + $item) }
}
$run = Assert-KjOutputPath $projectRoot (Join-Path $projectRoot ('out/word-notes-keyboard/' + [guid]::NewGuid().ToString('N')))
$profileRoot = Join-Path $run 'profile'
New-Item -ItemType Directory -Path $run,$profileRoot -Force | Out-Null
foreach ($folder in @('assets','data','config')) {
    Copy-Item -LiteralPath (Join-Path $projectRoot ('out/app/' + $folder)) -Destination $profileRoot -Recurse
}
$settings = Join-Path $profileRoot 'config/settings.ini'
$text = [IO.File]::ReadAllText($settings).Replace('start_with_windows=true','start_with_windows=false').Replace('encoding_override=auto','encoding_override=unicode')
[IO.File]::WriteAllText($settings,$text,(New-Object Text.UTF8Encoding($false)))
$runner = Join-Path $run 'WordNotesKeyboardTests.exe'
$sources = @($runtime) + @('tests/integration/WordNotesLiveTests.cs','tests/integration/WordNotesKeyboardTests.cs' | ForEach-Object { Join-Path $projectRoot $_ })
$arguments = @('/nologo','/optimize+','/platform:x64','/codepage:65001','/langversion:5','/r:System.Web.Extensions.dll','/main:KeyJaya.WordNotesKeyboardEntry',('/out:' + $runner)) + $references + $sources
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw 'Keyboard test host compilation failed.' }
$sources | ForEach-Object { @{path=$_.Substring($projectRoot.Length+1); sha256=(Get-FileHash -LiteralPath $_ -Algorithm SHA256).Hash} } | ConvertTo-Json -Depth 3 | Set-Content -LiteralPath (Join-Path $run 'inputs.json') -Encoding utf8
Write-KjJson (Join-Path $run 'preparation.json') @{candidate_sha256=(Get-FileHash -LiteralPath (Join-Path $projectRoot 'out/app/engine/keyjaya-app.exe') -Algorithm SHA256).Hash; use_queue_gate=[bool]$UseQueueGate; roles=@($Role)}
Write-KjJson (Join-Path $projectRoot 'out/word-notes-keyboard/latest.json') @{run=$run; runner=$runner; profile=$profileRoot}
Write-Output ('Prepared only. Host and private profile: ' + $run)
