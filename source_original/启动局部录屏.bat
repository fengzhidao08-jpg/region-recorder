@echo off
chcp 65001 >nul
cd /d "%~dp0"
where python >nul 2>nul
if errorlevel 1 (
  echo 没有检测到 Python。请先安装 Python 3.9 或更高版本，安装时勾选 "Add Python to PATH"。
  echo 下载地址: https://www.python.org/downloads/
  pause
  exit /b
)
python -c "import mss, numpy, imageio_ffmpeg" >nul 2>nul
if errorlevel 1 (
  echo 第一次运行，正在安装需要的组件，请稍等...
  python -m pip install mss numpy imageio-ffmpeg -i https://pypi.tuna.tsinghua.edu.cn/simple
)
python region_recorder.py
if errorlevel 1 pause
