@echo off
setlocal EnableExtensions
set "CHROME_EXE=C:\Program Files\Google\Chrome\Application\chrome.exe"
set "CHROME_USER_DATA=%~dp0chrome-cdp-profile"
set "CDP_URL=http://127.0.0.1:9222/json/version"

echo Checking Chrome CDP endpoint...
powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing '%CDP_URL%' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
if %ERRORLEVEL%==0 (
  echo CDP is already available at http://127.0.0.1:9222
  pause
  exit /b 0
)

echo Starting Chrome with CDP on http://127.0.0.1:9222
echo Chrome executable: %CHROME_EXE%
echo Chrome user data : %CHROME_USER_DATA%
echo.
echo Note: Chrome 136+ blocks CDP on the default Chrome user data directory.
echo This script uses a dedicated local profile: chrome-cdp-profile
echo Log in to JD once in this Chrome window; later runs will reuse it.
echo.

start "" "%CHROME_EXE%" ^
  --remote-debugging-port=9222 ^
  --remote-allow-origins=* ^
  --user-data-dir="%CHROME_USER_DATA%" ^
  --profile-directory="Default" ^
  --no-first-run ^
  --no-default-browser-check

echo Waiting for CDP endpoint...
for /L %%i in (1,1,10) do (
  powershell -NoProfile -Command "try { Invoke-WebRequest -UseBasicParsing '%CDP_URL%' -TimeoutSec 2 | Out-Null; exit 0 } catch { exit 1 }"
  if not errorlevel 1 goto cdp_ok
  timeout /t 1 /nobreak >NUL
)

echo.
echo Failed to detect CDP at http://127.0.0.1:9222
echo Open this URL in a browser to verify: %CDP_URL%
pause
exit /b 1

:cdp_ok
echo.
echo CDP is ready: http://127.0.0.1:9222
echo Now run: python jd_milk_reviews.py --login-wait 0
pause
