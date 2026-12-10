@echo off
rem Build single-file exe into dist\DT快翻.exe
rem If "python" is not on PATH, set PYTHON_EXE to your Python interpreter.
set "PY=python"
if defined PYTHON_EXE set "PY=%PYTHON_EXE%"
"%PY%" -m PyInstaller --noconfirm --onefile --noconsole --name DTFastTranslate ^
  --collect-all sherpa_onnx --collect-all sounddevice --collect-all dearpygui --collect-all PIL ^
  --add-data "%~dp0icon.png;." --add-data "%~dp0icon.ico;." ^
  "%~dp0main.py"
copy /Y "%~dp0dist\DTFastTranslate.exe" "%~dp0dist\DT快翻.exe" >nul
copy /Y "%~dp0config.json" "%~dp0dist\config.json" >nul
echo.
echo 构建完成：dist\DT快翻.exe（config.json 已拷贝到同目录，可改热键）
