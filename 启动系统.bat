@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
call ".venv\Scripts\activate.bat"
echo ============================================
echo   智慧停车管理系统
echo   地址：http://127.0.0.1:8000
echo   管理员 admin/admin123   收费员 cashier/user123
echo ============================================
start "" http://127.0.0.1:8000
python manage.py runserver 127.0.0.1:8000
pause