<#
.SYNOPSIS
Compiles opt-in live native Word note discovery, editing and undo checks.
.DESCRIPTION
Creates only a new Word process and disposable document beneath out/. No resident,
installation, clipboard, physical input or installed settings are changed.
#>
param([switch]$AllowDesktop)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path $PSScriptRoot -Parent
. (Join-Path $projectRoot 'windows/build-common.ps1')
$run = Join-Path $projectRoot ('out/word-notes-live/' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $run -Force | Out-Null
$runner = Join-Path $run 'WordNotesLiveTests.exe'
$arguments = @('/nologo','/optimize+','/platform:x64','/codepage:65001','/langversion:5','/r:System.Web.Extensions.dll','/main:KeyJaya.WordNotesLiveTests',('/out:' + $runner)) + $references + $runtime + (Join-Path $projectRoot 'tests/integration/WordNotesLiveTests.cs')
& $compiler @arguments
if ($LASTEXITCODE -ne 0) { throw 'Native Word notes test compilation failed.' }
if (!$AllowDesktop) { Write-Output ('Compiled only; Word not started: ' + $runner); return }
$child = Start-Process -FilePath $runner -ArgumentList @('--desktop',('"' + $projectRoot + '"'),('"' + (Join-Path $run 'scratch') + '"')) -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $run 'stdout.txt') -RedirectStandardError (Join-Path $run 'stderr.txt')
$null = $child.Handle
Write-Output ('Running owned Word notes checks. Evidence: ' + $run)
if (!$child.WaitForExit(600000)) { $child.Kill(); throw ('Word notes test timed out; inspect its recorded owned Word PID before cleanup: ' + $run) }
Get-Content -LiteralPath (Join-Path $run 'stdout.txt')
if ($child.ExitCode -ne 0) { throw ('Word notes live test failed; retain evidence: ' + $run) }
Write-Output ('Passed native Word notes matrix. Evidence: ' + $run)
