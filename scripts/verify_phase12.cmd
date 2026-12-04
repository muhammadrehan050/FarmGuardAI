@echo off
setlocal
cd /d %~dp0\..
echo === FarmGuardAI Phase 1+2 verification ===
docker compose ps
if errorlevel 1 exit /b 1

echo.
echo === API health ===
curl -f http://localhost:5000/api/health
if errorlevel 1 exit /b 1

echo.
echo === Model status ===
curl -f http://localhost:5000/api/model-status
if errorlevel 1 exit /b 1

echo.
echo === Core validation inside backend ===
docker compose exec backend python tests/run_core_validation.py
if errorlevel 1 exit /b 1

echo.
echo PHASE 1+2 CORE VERIFICATION PASSED
endlocal
