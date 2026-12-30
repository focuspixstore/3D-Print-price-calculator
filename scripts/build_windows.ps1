<#
.SYNOPSIS
    Build, package, and Authenticode-sign PrintQuote 3D for Windows 10 & 11
    (Inno Setup .exe installer, optional .msix package, and portable .zip).

.DESCRIPTION
    Runs `flet build windows` using the workspace virtual environment (or global flet CLI),
    packages the Windows desktop app into an Inno Setup wizard installer, optional MSIX
    package, and portable ZIP archive under `dist\`, and signs executables and installer
    artifacts using Windows SDK `signtool.exe`.

    Supports:
      1. Standard OV/Code-Signing `.pfx` file via WINDOWS_PFX_PATH + WINDOWS_PFX_PASSWORD
      2. Hardware EV USB Token / Windows Certificate Store via WINDOWS_CERT_THUMBPRINT
      3. Unsigned local developer build via -SkipSigning

.EXAMPLE
    .\scripts\build_windows.ps1 -SkipSigning -BuildInstaller -BuildMsix
.EXAMPLE
    $env:WINDOWS_PFX_PATH = "C:\certs\company_codesign.pfx"
    $env:WINDOWS_PFX_PASSWORD = "your-secret-password"
    .\scripts\build_windows.ps1 -BuildInstaller -BuildMsix
.EXAMPLE
    $env:WINDOWS_CERT_THUMBPRINT = "A1B2C3D4E5F6..."
    .\scripts\build_windows.ps1 -BuildMsix
#>

[CmdletBinding()]
param(
    [switch]$SkipSigning,
    [switch]$BuildMsix,
    [switch]$BuildInstaller,
    [switch]$SkipInstaller,
    [switch]$BuildPortableZip,
    [switch]$SkipPortableZip,
    [switch]$SkipFletBuild,
    [string]$TimestampServer = "http://timestamp.digicert.com",
    [string]$PublisherName = "CN=6BD80EB5-C61E-4925-87D2-F4DD2A89D41C"
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $RepoRoot

function Get-ProjectMetadata {
    $pyprojectPath = Join-Path $RepoRoot "pyproject.toml"
    $ver = "1.0.1"
    $product = "Print Quote 3D - Price Estimate"
    if (Test-Path $pyprojectPath) {
        $content = Get-Content -Path $pyprojectPath -Raw -Encoding UTF8
        if ($content -match '(?ms)\[project\].*?^\s*version\s*=\s*"([^"]+)"') {
            $ver = $Matches[1].Trim()
        }
        if ($content -match '(?ms)\[tool\.flet\].*?^\s*product\s*=\s*"([^"]+)"') {
            $product = $Matches[1].Trim()
        }
    }
    # Sanitize product name for Windows filenames just in case
    $safeProduct = ($product -replace '[<>:"/\\|?*]', '').Trim()
    if (-not $safeProduct) {
        $safeProduct = "Print Quote 3D - Price Estimate"
    }
    $parts = $ver.Split(".")
    if ($parts.Count -eq 3) {
        $msixVer = "$ver.0"
    } elseif ($parts.Count -eq 2) {
        $msixVer = "$ver.0.0"
    } elseif ($parts.Count -ge 4) {
        $msixVer = ($parts[0..3] -join ".")
    } else {
        $msixVer = "1.0.0.0"
    }
    return @{
        ProductName = $safeProduct
        Version     = $ver
        MsixVersion = $msixVer
    }
}

function Resolve-PythonCommand {
    $venvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        return $venvPython
    }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    throw "Python executable not found. Create .venv with: uv venv --python 3.13 .venv"
}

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

function Resolve-WindowsSdkTool {
    param([Parameter(Mandatory = $true)][string]$ToolName)

    $cmd = Get-Command $ToolName -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    $sdkRoots = @(
        "${env:ProgramFiles(x86)}\Windows Kits\10\bin",
        "${env:ProgramFiles}\Windows Kits\10\bin"
    )
    foreach ($root in $sdkRoots) {
        if (Test-Path $root) {
            $found = Get-ChildItem -Path $root -Filter $ToolName -Recurse -ErrorAction SilentlyContinue |
                Where-Object { $_.FullName -match "\\x64\\" } |
                Sort-Object FullName -Descending |
                Select-Object -First 1
            if ($found) {
                return $found.FullName
            }
        }
    }
    return $null
}

function Resolve-SignTool {
    $found = Resolve-WindowsSdkTool -ToolName "signtool.exe"
    if ($found) {
        return $found
    }
    throw "signtool.exe not found. Install the Windows 10/11 SDK (Signing Tools for Desktop Apps)."
}

function Resolve-MakeAppx {
    $found = Resolve-WindowsSdkTool -ToolName "makeappx.exe"
    if ($found) {
        return $found
    }
    throw "makeappx.exe not found. Install the Windows 10/11 SDK to build .msix packages."
}

function Resolve-InnoSetup {
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) {
        return $cmd.Source
    }
    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe",
        (Join-Path $env:USERPROFILE "scoop\apps\innosetup\current\ISCC.exe"),
        "C:\ProgramData\chocolatey\bin\ISCC.exe"
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) {
            return $candidate
        }
    }
    return $null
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

$projectMeta = Get-ProjectMetadata
$appProduct = $projectMeta.ProductName
$appVersion = $projectMeta.Version
$msixVersion = $projectMeta.MsixVersion

# 1. Ensure Windows packaging icons and MSIX visual assets exist
$iconIcoPath = Join-Path $RepoRoot "assets\windows\icon.ico"
$storeLogoPath = Join-Path $RepoRoot "assets\windows\msix\StoreLogo.png"
if (-not (Test-Path $iconIcoPath) -or -not (Test-Path $storeLogoPath)) {
    $pythonExe = Resolve-PythonCommand
    $genScript = Join-Path $RepoRoot "scripts\generate_assets.py"
    Write-Host "==> Generating Windows icon & MSIX visual assets via $genScript ..." -ForegroundColor Cyan
    & $pythonExe $genScript
    if ($LASTEXITCODE -ne 0) {
        throw "scripts\generate_assets.py failed with exit code $LASTEXITCODE"
    }
}

# 2. Build Windows desktop app via Flet
$buildWinDir = (Join-Path $RepoRoot "build\windows").TrimEnd('\')
if (-not $SkipFletBuild) {
    $fletExe = Resolve-FletCommand
    Write-Host "==> Building Windows desktop application (v$appVersion) with $fletExe ..." -ForegroundColor Green
    & $fletExe build windows --yes --no-rich-output --verbose
    if ($LASTEXITCODE -ne 0) {
        throw "flet build windows failed with exit code $LASTEXITCODE"
    }
} else {
    Write-Host "==> Reusing existing build output in $buildWinDir (-SkipFletBuild)." -ForegroundColor Yellow
}

if (-not (Test-Path $buildWinDir)) {
    throw "Windows build directory not found: $buildWinDir"
}

$rootExes = Get-ChildItem -Path $buildWinDir -Filter "*.exe" -File -ErrorAction SilentlyContinue
$mainExe = $rootExes | Where-Object { $_.Name -ieq "printquote_3d.exe" } | Select-Object -First 1
if (-not $mainExe) {
    $mainExe = $rootExes | Select-Object -First 1
}
if (-not $mainExe) {
    throw "No .exe build output found in $buildWinDir"
}

$allExes = Get-ChildItem -Path $buildWinDir -Filter "*.exe" -Recurse -File -ErrorAction SilentlyContinue
$signTool = $null
if (-not $SkipSigning) {
    $signTool = Resolve-SignTool
    foreach ($exe in $allExes) {
        Invoke-AuthenticodeSign -SignToolPath $signTool -TargetFile $exe.FullName
    }
} else {
    Write-Host "==> Skipping Authenticode code signing (-SkipSigning)." -ForegroundColor Yellow
}

$distDir = (Join-Path $RepoRoot "dist").TrimEnd('\')
New-Item -ItemType Directory -Force -Path $distDir | Out-Null
$generatedArtifacts = New-Object System.Collections.Generic.List[string]
$generatedArtifacts.Add($mainExe.FullName)

# 3. Build Inno Setup (.exe) Windows Installer
$shouldBuildInstaller = $BuildInstaller -or (-not $SkipInstaller)
if ($shouldBuildInstaller) {
    $isccExe = Resolve-InnoSetup
    if (-not $isccExe) {
        if ($BuildInstaller) {
            throw "Inno Setup 6 (ISCC.exe) not found. Install it via: winget install --id JRSoftware.InnoSetup --scope user"
        } else {
            Write-Warning "Inno Setup 6 (ISCC.exe) not found; skipping Setup.exe creation. Install via: winget install --id JRSoftware.InnoSetup --scope user"
        }
    } else {
        $issPath = Join-Path $RepoRoot "assets\windows\installer.iss"
        if (-not (Test-Path $issPath)) {
            throw "Inno Setup script not found: $issPath"
        }
        Write-Host "==> Compiling Inno Setup installer with $isccExe ..." -ForegroundColor Cyan
        & $isccExe `
            "/DMyAppName=$appProduct" `
            "/DMyAppVersion=$appVersion" `
            "/DMyAppExeName=$($mainExe.Name)" `
            "/DSourceBuildDir=$buildWinDir" `
            "/DOutputDistDir=$distDir" `
            $issPath
        if ($LASTEXITCODE -ne 0) {
            throw "ISCC.exe failed with exit code $LASTEXITCODE"
        }
        $installerOut = Join-Path $distDir "${appProduct}_${appVersion}_Setup_x64.exe"
        if (-not (Test-Path $installerOut)) {
            throw "Expected Inno Setup installer not found: $installerOut"
        }
        if (-not $SkipSigning) {
            Invoke-AuthenticodeSign -SignToolPath $signTool -TargetFile $installerOut
        }
        $generatedArtifacts.Add($installerOut)
    }
}

# 4. Build Portable ZIP Archive
$shouldBuildZip = $BuildPortableZip -or (-not $SkipPortableZip)
if ($shouldBuildZip) {
    $zipOut = Join-Path $distDir "${appProduct}_${appVersion}_Portable_x64.zip"
    if (Test-Path $zipOut) {
        Remove-Item -Path $zipOut -Force
    }
    Write-Host "==> Packaging portable ZIP: $zipOut ..." -ForegroundColor Cyan
    Compress-Archive -Path (Join-Path $buildWinDir "*") -DestinationPath $zipOut -CompressionLevel Optimal
    if (-not (Test-Path $zipOut)) {
        throw "Failed to create portable ZIP archive: $zipOut"
    }
    $generatedArtifacts.Add($zipOut)
}

# 5. Build MSIX Package
if ($BuildMsix) {
    $makeAppx = Resolve-MakeAppx
    $manifestTemplate = Join-Path $RepoRoot "assets\windows\AppxManifest.xml"
    $msixAssetsSrc = Join-Path $RepoRoot "assets\windows\msix"
    if (-not (Test-Path $manifestTemplate)) {
        throw "MSIX manifest template not found: $manifestTemplate"
    }
    if (-not (Test-Path $msixAssetsSrc)) {
        throw "MSIX visual assets directory not found: $msixAssetsSrc"
    }

    $msixStageDir = (Join-Path $RepoRoot "build\msix_stage").TrimEnd('\')
    if (Test-Path $msixStageDir) {
        Remove-Item -Path $msixStageDir -Recurse -Force
    }
    New-Item -ItemType Directory -Force -Path $msixStageDir | Out-Null
    $stageAssetsDir = Join-Path $msixStageDir "Assets"
    New-Item -ItemType Directory -Force -Path $stageAssetsDir | Out-Null

    try {
        Write-Host "==> Staging MSIX package in $msixStageDir ..." -ForegroundColor Cyan
        Copy-Item -Path (Join-Path $buildWinDir "*") -Destination $msixStageDir -Recurse -Force
        Copy-Item -Path (Join-Path $msixAssetsSrc "*.png") -Destination $stageAssetsDir -Force

        [xml]$manifestXml = Get-Content -Path $manifestTemplate -Raw -Encoding UTF8
        $manifestXml.Package.Identity.Publisher = $PublisherName
        $manifestXml.Package.Identity.Version = $msixVersion
        $manifestXml.Package.Applications.Application.Executable = $mainExe.Name

        $stagedManifest = Join-Path $msixStageDir "AppxManifest.xml"
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        $writerSettings = New-Object System.Xml.XmlWriterSettings
        $writerSettings.Encoding = $utf8NoBom
        $writerSettings.Indent = $true
        $xmlWriter = [System.Xml.XmlWriter]::Create($stagedManifest, $writerSettings)
        try {
            $manifestXml.Save($xmlWriter)
        } finally {
            $xmlWriter.Close()
        }

        $msixOut = Join-Path $distDir "${appProduct}_${msixVersion}_x64.msix"
        Write-Host "==> Packing MSIX with $makeAppx ..." -ForegroundColor Cyan
        & $makeAppx pack /d $msixStageDir /p $msixOut /o
        if ($LASTEXITCODE -ne 0) {
            throw "makeappx.exe failed with exit code $LASTEXITCODE"
        }
        if (-not (Test-Path $msixOut)) {
            throw "Expected MSIX package not found: $msixOut"
        }
        if (-not $SkipSigning) {
            Invoke-AuthenticodeSign -SignToolPath $signTool -TargetFile $msixOut
        }
        $generatedArtifacts.Add($msixOut)
    } finally {
        if (Test-Path $msixStageDir) {
            Remove-Item -Path $msixStageDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
}

Write-Host ""
Write-Host "==> Windows build complete! Generated artifacts:" -ForegroundColor Green
foreach ($artifact in $generatedArtifacts) {
    if (Test-Path $artifact) {
        $item = Get-Item $artifact
        $sizeMB = [Math]::Round($item.Length / 1MB, 2)
        Write-Host ("  - {0} ({1} MB)" -f $item.FullName, $sizeMB) -ForegroundColor White
    }
}
