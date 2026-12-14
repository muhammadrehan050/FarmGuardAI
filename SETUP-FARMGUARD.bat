@echo off
setlocal
cd /d "%~dp0"
echo FarmGuardAI First-Time Setup
python setup_env.py || goto fail
wsl -d Ubuntu-24.04 -- bash -c "(test -x ~/.farmguard-ai-venv/bin/python || python3 -m venv ~/.farmguard-ai-venv) && ~/.farmguard-ai-venv/bin/python -m pip install -r <(grep -v ^tensorflow== backend/requirements.txt) tensorflow-cpu==2.18.0 pytest==8.3.5 mongomock==4.3.0 && ~/.farmguard-ai-venv/bin/python -m pip check" || goto fail
cd frontend
call npm ci || goto fail
set VITE_API_URL=/api
call npm run build || goto fail
cd ..
echo SETUP COMPLETED SUCCESSFULLY
echo Run START-FARMGUARD.bat to launch the application.
pause
exit /b 0
:fail
echo SETUP FAILED. Review the error above.
pause
exit /b 1
