# -*- mode: python -*-
# Build with: pyinstaller modern_serial_terminal_pro.spec --noconfirm

analysis = Analysis(
    ['main.py'],
    pathex=[SPECPATH],
    datas=[('LICENSE', '.'), ('resources', 'resources'), ('styles/*.qss', 'styles'), ('styles/*.json', 'styles')],
    hiddenimports=['PyQt5.QtSvg'],
    excludes=['tkinter', 'matplotlib', 'scipy', 'PyQt5.QtWebEngineWidgets', 'PyQt5.QtQml', 'PyQt5.QtQuick'],
)

pyz = PYZ(analysis.pure)

exe = EXE(
    pyz,
    analysis.scripts,
    exclude_binaries=True,
    name='Modern Serial Terminal Pro',
    icon='resources/appLogo/app_logo.ico',
    console=False,
    upx=False,
)

COLLECT(exe, analysis.binaries, analysis.datas, name='ModernSerialTerminalPro', upx=False)
