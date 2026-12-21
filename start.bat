@echo off
rem Windows: double-click. Needs Docker Desktop. Stop: docker compose down
cd /d "%~dp0"
docker info >nul 2>&1
if errorlevel 1 (
  echo Docker is not installed or not running.
  echo Install and open Docker Desktop: https://www.docker.com/products/docker-desktop/
  echo Then double-click start.bat again.
  pause
  exit /b 1
)
if "%APP_PORT%"=="" if exist .env for /f "tokens=2 delims==" %%p in ('findstr /b "APP_PORT=" .env') do set APP_PORT=%%p
if "%APP_PORT%"=="" set APP_PORT=8000
echo Starting on port %APP_PORT%. The first start can take a few minutes...
docker compose up -d --build
if errorlevel 1 (
  echo Port %APP_PORT% did not work, trying 8010...
  set APP_PORT=8010
  docker compose up -d
)
if errorlevel 1 (
  echo Could not start. The error text is above.
  pause
  exit /b 1
)
rem Remember the port for later "docker compose" commands.
> .env echo APP_PORT=%APP_PORT%
echo Ready: http://localhost:%APP_PORT%
start "" http://localhost:%APP_PORT%
pause
