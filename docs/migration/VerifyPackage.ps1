$ErrorActionPreference = 'Stop'
$dehazePackageRoot = $PSScriptRoot
$dehazeManifest = Get-Content -LiteralPath (Join-Path $dehazePackageRoot 'TRANSFER_MANIFEST.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$dehazeCount = 0
foreach ($dehazeRecord in $dehazeManifest.files) {
    if ([System.IO.Path]::IsPathRooted($dehazeRecord.path) -or ($dehazeRecord.path -split '[\\/]' -contains '..')) { throw 'Unsafe manifest path' }
    $dehazeFile = Join-Path $dehazePackageRoot $dehazeRecord.path
    if (!(Test-Path -LiteralPath $dehazeFile -PathType Leaf)) { throw "Missing: $($dehazeRecord.path)" }
    if ((Get-Item -LiteralPath $dehazeFile).Length -ne $dehazeRecord.bytes) { throw "Size mismatch: $($dehazeRecord.path)" }
    $dehazeActual = (Get-FileHash -LiteralPath $dehazeFile -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($dehazeActual -ne $dehazeRecord.sha256) { throw "SHA mismatch: $($dehazeRecord.path)" }
    $dehazeCount++
    Write-Host "OK $($dehazeRecord.path)"
}
Write-Host "Verified $dehazeCount files. Target application execution has not been verified by this checksum script."
