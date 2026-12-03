<#
.SYNOPSIS
    Build vpkmerge (used for the camera fix) from source at a pinned commit.

.DESCRIPTION
    vpkmerge is an open-source (MIT) Rust tool by Slush97:
    https://github.com/Slush97/vpkmerge

    This script never downloads a prebuilt .exe. It:
      1. clones the repository at the pinned tag,
      2. refuses to continue unless HEAD is exactly the pinned commit,
      3. builds only the CLI with `cargo build --release --locked`
         (dependencies come from crates.io at the versions in Cargo.lock),
      4. copies vpkmerge.exe to %LOCALAPPDATA%\simple-deadlock-mod-manager\tools\.

    To move to a newer vpkmerge: read what changed between the two commits,
    then update $Tag and $Commit below.

    Needs: git and Rust (https://rustup.rs).
#>

$ErrorActionPreference = 'Stop'

$Repo   = 'https://github.com/Slush97/vpkmerge.git'
$Tag    = 'v0.22.1'
$Commit = '34ae9139f1028ee5144218e8b0e08bfb13f696cf'

$DataDir  = Join-Path $env:LOCALAPPDATA 'simple-deadlock-mod-manager'
$BuildDir = Join-Path $DataDir "build\vpkmerge-$Tag"
$OutExe   = Join-Path $DataDir 'tools\vpkmerge.exe'

foreach ($tool in 'git', 'cargo') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool isn't installed. Install Git and Rust (https://rustup.rs), then run this again."
    }
}

if (-not (Test-Path $BuildDir)) {
    Write-Host "Cloning $Repo at $Tag..."
    git -c advice.detachedHead=false clone --quiet --depth 1 --branch $Tag $Repo $BuildDir
    if ($LASTEXITCODE -ne 0) { throw 'git clone failed.' }
}

$head = (git -C $BuildDir rev-parse HEAD).Trim()
if ($head -ne $Commit) {
    throw "Checked-out commit is $head, expected $Commit. Not building. Delete $BuildDir and try again."
}
Write-Host "Commit verified: $Commit"

Write-Host 'Building (takes a minute or two the first time)...'
cargo build --release --locked -p vpkmerge-cli --manifest-path (Join-Path $BuildDir 'Cargo.toml')
if ($LASTEXITCODE -ne 0) { throw 'cargo build failed.' }

New-Item -ItemType Directory -Force (Split-Path $OutExe) | Out-Null
Copy-Item (Join-Path $BuildDir 'target\release\vpkmerge.exe') $OutExe -Force
$hash = (Get-FileHash $OutExe -Algorithm SHA256).Hash.ToLower()
Write-Host "Done: $OutExe"
Write-Host "SHA-256: $hash"
