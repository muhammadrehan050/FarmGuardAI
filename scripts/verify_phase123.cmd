@echo off
setlocal
cd /d %~dp0\..
set PROJECT=farmguard-ai

echo === FarmGuardAI Phase 1+2+3 verification ===
docker compose -p %PROJECT% ps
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
echo === Phase 1+2 core validation ===
docker compose -p %PROJECT% exec -T backend python tests/run_core_validation.py
if errorlevel 1 exit /b 1

echo.
echo === Phase 3 dependency-light geo validation ===
docker compose -p %PROJECT% exec -T backend python tests/run_phase3_validation.py
if errorlevel 1 exit /b 1

echo.
echo === External OSM veterinary discovery validation ===
docker compose -p %PROJECT% exec -T backend python tests/run_external_vets_validation.py
if errorlevel 1 exit /b 1

echo.
echo === PDF report generation validation ===
docker compose -p %PROJECT% exec -T -e PYTHONPATH=/app backend python tests/run_pdf_report_validation.py
if errorlevel 1 exit /b 1

echo.
echo === Phase 3 live Flask + MongoDB integration ===
docker compose -p %PROJECT% exec -T -e PYTHONPATH=/app backend python tests/run_live_phase3_integration.py
if errorlevel 1 exit /b 1

echo.
echo PHASE 1+2+3 AUTOMATED VERIFICATION PASSED
echo NOTE: Physical browser/device location permission must still be accepted once on the real test device.
endlocal
