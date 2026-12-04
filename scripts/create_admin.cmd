@echo off
setlocal
cd /d %~dp0\..
set /p FG_ADMIN_EMAIL=Admin email: 
set /p FG_ADMIN_PASSWORD=Admin password (12+ chars): 
docker compose exec backend python -m training.create_admin --email "%FG_ADMIN_EMAIL%" --password "%FG_ADMIN_PASSWORD%"
endlocal
