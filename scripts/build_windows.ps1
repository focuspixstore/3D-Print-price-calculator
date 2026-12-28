<#
.SYNOPSIS
    Build and Authenticode-sign PrintQuote 3D for Windows 10 & 11 (.exe and optional .msix).

.DESCRIPTION
    Runs `flet build windows` using the workspace virtual environment (or global flet CLI),
    and signs the resulting executable(s) and optional MSIX bundle using Windows SDK `signtool.exe`.
    Supports:
      1. Standard OV/Code-Signing `.pfx` file via WINDOWS_PFX_PATH + WINDOWS_PFX_PASSWORD
      2. Hardware EV USB Token / Windows Certificate Store via WINDOWS_CERT_THUMBPRINT
      3. Unsigned local developer build via -SkipSigning

.EXAMPLE
    .\scripts\build_windows.ps1 -SkipSigning
.EXAMPLE
    $env:WINDOWS_PFX_PATH = "C:\certs\company_codesign.pfx"
    $env:WINDOWS_PFX_PASSWORD = "your-secret-password"
    .\scripts\build_windows.ps1
.EXAMPLE
    $env:WINDOWS_CERT_THUMBPRINT = "A1B2C3D4E5F6..."
    .\scripts\build_windows.ps1 -BuildMsix
#>

[CmdletBinding()]
param(
    [switch]$SkipSigning,
    [switch]$BuildMsix,
    [string]$TimestampServer = "http://timestamp.digicert.com",
    [string]$PublisherName = "CN=Precision 3D Labs, O=Precision 3D Labs, C=IN"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $RepoRoot

function Resolve-FletCommand {
    $venvFlet = Join-Path $RepoRoot ".venv\Scripts\flet.exe"
    if (Test-Path $venvFlet) {
        return $venvFlet
    }
    $cmd = Get-Command flet -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    throw "Flet CLI not found. Activate .venv or install with: uv pip install -r requirements.txt"
}

function Resolve-SignTool {
    $cmd = Get-Command signtool.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    $sdkRoots = @(
        "${env:ProgramFiles(x86)}\Windows Kits\10\bin",
        "${env:ProgramFiles}\Windows Kits\10\bin"
    )
    foreach ($root in $sdkRoots) {
        if (Test-Path $root) {
            $found = Get-ChildItem -Path $root -Filter "signtool.exe" -Recurse -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match "\\x64\\" } |
                Sort-Object FullName -Descending |
                Select-Object -First 1
            if ($found) {
                return $found.FullName
            }
        }
    }
    throw "signtool.exe not found. Install the Windows 10/11 SDK (Signing Tools for Desktop Apps)."
}

function Invoke-AuthenticodeSign {
    param(
        [Parameter(Mandatory = $true)][string]$SignToolPath,
        [Parameter(Mandatory = $true)][string]$TargetFile
    )
    Write-Host "==> Signing: $TargetFile" -ForegroundColor Cyan

    if ($env:WINDOWS_CERT_THUMBPRINT) {
        & $SignToolPath sign /sha1 $env:WINDOWS_CERT_THUMBPRINT /fd SHA256 /tr $TimestampServer /td SHA256 /v $TargetFile
    } elseif ($env:WINDOWS_PFX_PATH) {
        if (-not (Test-Path $env:WINDOWS_PFX_PATH)) {
            throw "WINDOWS_PFX_PATH file does not exist: $($env:WINDOWS_PFX_PATH)"
        }
        if (-not $env:WINDOWS_PFX_PASSWORD) {
            throw "WINDOWS_PFX_PASSWORD environment variable must be set when using WINDOWS_PFX_PATH."
        }
        & $SignToolPath sign /f $env:WINDOWS_PFX_PATH /p $env:WINDOWS_PFX_PASSWORD /fd SHA256 /tr $TimestampServer /td SHA256 /v $TargetFile
    } else {
        throw "No signing credentials configured. Set WINDOWS_PFX_PATH + WINDOWS_PFX_PASSWORD, or WINDOWS_CERT_THUMBPRINT, or pass -SkipSigning."
    }

    if ($LASTEXITCODE -ne 0) {
        throw "signtool.exe failed while signing $TargetFile (exit code $LASTEXITCODE)."
    }

    & $SignToolPath verify /pa /v $TargetFile
    if ($LASTEXITCODE -ne 0) {
        throw "Authenticode signature verification failed for $TargetFile."
    }
}

$fletExe = Resolve-FletCommand
Write-Host "==> Building Windows desktop application with $fletExe ..." -ForegroundColor Green
& $fletExe build windows --verbose
if ($LASTEXITCODE -ne 0) {
    throw "flet build windows failed with exit code $LASTEXITCODE"
}

$buildWinDir = Join-Path $RepoRoot "build\windows"
$exeFiles = Get-ChildItem -Path $buildWinDir -Filter "*.exe" -Recurse -ErrorAction SilentlyContinue
if (-not $exeFiles) {
    throw "No .exe build output found under $buildWinDir"
}

if (-not $SkipSigning) {
    $signTool = Resolve-SignTool
    foreach ($exe in $exeFiles) {
        Invoke-AuthenticodeSign -SignToolPath $signTool -TargetFile $exe.FullName
    }
} else {
    Write-Host "==> Skipping Authenticode code signing (-SkipSigning)." -ForegroundColor Yellow
}

if ($BuildMsix) {
    Write-Host "==> Preparing MSIX package staging directory..." -ForegroundColor Cyan
    $makeAppx = Get-Command makeappx.exe -ErrorAction SilentlyContinue
    if (-not $makeAppx) {
        Write-Warning "makeappx.exe not found in PATH. Install Windows 10/11 SDK to pack .msix, or use Inno Setup / MSIX Packaging Tool."
    } else {
        $distDir = Join-Path $RepoRoot "dist"
        New-Item -ItemType Directory -Force -Path $distDir | Out-Null
        $msixOut = Join-Path $distDir "PrintQuote3D_1.0.0_x64.msix"
        Write-Host "Use AppxManifest.xml with Publisher='$PublisherName' and run:" -ForegroundColor DarkGray
        Write-Host "  makeappx.exe pack /d build\windows /p `"$msixOut`" /o" -ForegroundColor DarkGray
        if (-not $SkipSigning -and (Test-Path $msixOut)) {
            $signTool = Resolve-SignTool
            Invoke-AuthenticodeSign -SignToolPath $signTool -TargetFile $msixOut
        }
    }
}

Write-Host "==> Windows build complete! Output located in: $buildWinDir" -ForegroundColor Green
