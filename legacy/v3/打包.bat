@echo off
chcp 65001 >nul
cls

echo =============================================
echo        日麻分析器 - 一键打包脚本
echo =============================================
echo.
echo 本脚本将所有必要文件打包为 ZIP 压缩包，
echo 方便分享给朋友使用。
echo.

REM ---- 检查 Python ----
python --version >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 Python，无法打包！
    echo 请先安装 Python 3.6+: https://www.python.org/downloads/
    pause
    exit /b 1
)

REM ---- 检查 PowerShell ----
where powershell >nul 2>&1
if errorlevel 1 (
    echo [错误] 未检测到 PowerShell，无法打包！
    pause
    exit /b 1
)

REM ---- 生成带日期的压缩包名 ----
for /f %%i in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd"') do set "YMD=%%i"
set "ZIP_NAME=日麻分析器_v3.7.1安装包_%YMD%.zip"

echo 正在打包，输出文件: %ZIP_NAME%
echo.

REM ---- 用 PowerShell 打包 ----
powershell -NoProfile -Command ^
  "$files = @(" ^
  "  '日麻记牌器增强版.py'," ^
  "  '工作版日麻分析器_备份.py'," ^
  "  'mahjong_analyzer_complete.py'," ^
  "  'wind_analyzer.py'," ^
  "  '增强版出牌分析器.py'," ^
  "  '启动器.bat'," ^
  "  '使用说明.txt'" ^
  ");" ^
  "$missing = @();" ^
  "foreach ($f in $files) { if (-not (Test-Path $f)) { $missing += $f } };" ^
  "if ($missing.Count -gt 0) {" ^
  "  Write-Host '[警告] 以下文件缺失，将跳过:';" ^
  "  $missing | ForEach-Object { Write-Host '  - ' $_ };" ^
  "}" ^
  "$existing = $files | Where-Object { Test-Path $_ };" ^
  "if ($existing.Count -eq 0) {" ^
  "  Write-Host '[错误] 没有找到任何文件，打包中止！';" ^
  "  exit 1" ^
  "}" ^
  "if (Test-Path '%ZIP_NAME%') { Remove-Item '%ZIP_NAME%' };" ^
  "Compress-Archive -Path $existing -DestinationPath '%ZIP_NAME%' -Force;" ^
  "Write-Host '';" ^
  "Write-Host '=============================================';" ^
  "Write-Host '打包完成！';" ^
  "Write-Host '';" ^
  "Write-Host ('压缩包: ' + (Resolve-Path '%ZIP_NAME%').Path);" ^
  "Write-Host ('包含文件数: ' + $existing.Count + ' 个');" ^
  "Write-Host '=============================================';"

echo.
echo 打包流程结束。
echo.
pause
