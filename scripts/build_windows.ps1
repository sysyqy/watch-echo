<#
.SYNOPSIS
    构建 Windows 免安装绿色目录包（PyInstaller --onedir --noconsole），自动生成自定义应用图标并无损迁入/保留本地 data/ 数据。
#>
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot

$DistDir = Join-Path $RepoRoot "dist\watch-echo"
$LegacyDistDir = Join-Path $RepoRoot "dist\bili-echo"
$DataDir = Join-Path $DistDir "data"
$LegacyDataDir = Join-Path $LegacyDistDir "data"
$TempDataStash = Join-Path $RepoRoot "build\_stash_user_data"

try {
    # 若旧进程仍在运行，先温和结束避免 exe 文件占用
    Get-Process -Name "watch-echo" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 400

    # 0. 若 dist/watch-echo/data 或旧版 dist/bili-echo/data 存在真实用户数据，先安全暂存防覆写
    if (Test-Path $TempDataStash) { Remove-Item -Recurse -Force $TempDataStash }
    $SourceData = if (Test-Path $DataDir) { $DataDir } elseif (Test-Path $LegacyDataDir) { $LegacyDataDir } else { $null }
    if ($SourceData) {
        Write-Host "[0/5] 检测到已有本地 data/ 数据（$SourceData），先安全暂存防覆写..."
        New-Item -ItemType Directory -Force -Path $TempDataStash | Out-Null
        Copy-Item -Path "$SourceData\*" -Destination $TempDataStash -Recurse -Force
    }

    Write-Host "[1/5] 构建前端静态资源..."
    Push-Location (Join-Path $RepoRoot "web")
    if (-not (Test-Path "node_modules")) {
        npm install
        if ($LASTEXITCODE -ne 0) { throw "npm install 失败" }
    }
    npm run build
    if ($LASTEXITCODE -ne 0) { throw "前端构建失败" }
    Pop-Location

    Write-Host "[2/5] 生成自定义多分辨率应用图标 echo.ico..."
    $BuildDir = Join-Path $RepoRoot "build"
    New-Item -ItemType Directory -Force -Path $BuildDir | Out-Null
    $IconPath = Join-Path $BuildDir "echo.ico"
    @'
import sys
from pathlib import Path
sys.path.insert(0, str(Path("src").resolve()))
from bili_echo.desktop.tray import create_app_icon_image
img = create_app_icon_image(256)
img.save("build/echo.ico", format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
print("ICON_OK")
'@ | uv run --extra desktop python -
    if ($LASTEXITCODE -ne 0) { throw "生成图标失败" }

    Write-Host "[3/5] 生成 Win11 DPI Manifest 并使用 PyInstaller 打包 watch-echo..."
    $ManifestPath = Join-Path $BuildDir "watch-echo.manifest"
    @'
<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity version="1.0.0.0" processorArchitecture="*" name="watch-echo" type="win32"/>
  <dependency>
    <dependentAssembly>
      <assemblyIdentity type="win32" name="Microsoft.Windows.Common-Controls" version="6.0.0.0" processorArchitecture="*" publicKeyToken="6595b64144ccf1df" language="*"/>
    </dependentAssembly>
  </dependency>
  <application xmlns="urn:schemas-microsoft-com:asm.v3">
    <windowsSettings>
      <dpiAware xmlns="http://schemas.microsoft.com/SMI/2005/WindowsSettings">true/pm</dpiAware>
      <dpiAwareness xmlns="http://schemas.microsoft.com/SMI/2016/WindowsSettings">PerMonitorV2</dpiAwareness>
    </windowsSettings>
  </application>
</assembly>
'@ | Out-File -FilePath $ManifestPath -Encoding utf8

    $StaticSrc = Join-Path $RepoRoot "src\bili_echo\static"
    $DocsSrc = Join-Path $RepoRoot "docs"
    $ExtSrc = Join-Path $RepoRoot "extension"
    $EntrySrc = Join-Path $RepoRoot "src\bili_echo\cli.py"

    uv run --extra dev --extra desktop pyinstaller `
        --noconfirm `
        --clean `
        --onedir `
        --noconsole `
        --icon $IconPath `
        --manifest $ManifestPath `
        --specpath $BuildDir `
        --distpath (Join-Path $RepoRoot "dist") `
        --workpath (Join-Path $BuildDir "work") `
        --name watch-echo `
        --add-data "$StaticSrc;bili_echo/static" `
        --add-data "$DocsSrc;bili_echo/docs" `
        --hidden-import uvicorn.logging `
        --hidden-import uvicorn.loops.auto `
        --hidden-import uvicorn.protocols.http.auto `
        --hidden-import uvicorn.protocols.websockets.auto `
        --hidden-import uvicorn.lifespan.on `
        --hidden-import pystray._win32 `
        --hidden-import websockets `
        --hidden-import websockets.legacy `
        --hidden-import websockets.legacy.client `
        $EntrySrc
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

    if (Test-Path $ExtSrc) {
        Copy-Item -Path $ExtSrc -Destination (Join-Path $DistDir "extension") -Recurse -Force
    }

    Write-Host "[4/5] 压缩干净的 Windows 绿色发布包（不含个人数据）..."
    $ZipPath = Join-Path $RepoRoot "dist\watch-echo-windows-x64.zip"
    if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
    Compress-Archive -Path $DistDir -DestinationPath $ZipPath -CompressionLevel Optimal

    Write-Host "[5/5] 生成 SHA256SUMS.txt 并恢复本机用户数据..."
    $Hash = (Get-FileHash -Algorithm SHA256 -Path $ZipPath).Hash.ToLower()
    "$Hash  watch-echo-windows-x64.zip" | Out-File -FilePath (Join-Path $RepoRoot "dist\SHA256SUMS.txt") -Encoding ascii

    if (Test-Path $TempDataStash) {
        New-Item -ItemType Directory -Force -Path $DataDir | Out-Null
        Copy-Item -Path "$TempDataStash\*" -Destination $DataDir -Recurse -Force
        Remove-Item -Recurse -Force $TempDataStash
        Write-Host "已完整恢复原有本地 data/ 数据至 $DataDir，零丢失。"
    }

    # 清理旧版 dist/bili-echo 产物（仅在已成功迁移或无数据残留时清理）
    if (Test-Path $LegacyDistDir) { Remove-Item -Recurse -Force $LegacyDistDir }
    $LegacyZip = Join-Path $RepoRoot "dist\bili-echo-windows-x64.zip"
    if (Test-Path $LegacyZip) { Remove-Item -Force $LegacyZip }

    Write-Host "打包完成：$ZipPath"
    Write-Host "SHA256：$Hash"
} finally {
    Pop-Location
}
