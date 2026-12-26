@echo off
rem Runs Disk View from source, for development. Normal use: dist\Disk View\Disk View.exe
cd /d "%~dp0"
py -3.15 -c "import webview" >nul 2>&1
if errorlevel 1 (
  echo Needs Python 3.15 and pywebview:  py -3.15 -m pip install pywebview
  pause
  exit /b 1
)
start "" pyw -3.15 "%~dp0DiskView.pyw"
