@echo off
cd /d "%~dp0"
echo Building the GitHub Pages website package and current Windows desktop installer...
py -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :error
py tools\build_release.py %*
if errorlevel 1 goto :error
echo.
echo Release files are in dist\release.
pause
exit /b 0
:error
echo.
echo Release build failed. Review the messages above.
pause
exit /b 1
