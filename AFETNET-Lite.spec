# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_data_files

datas = [('data/raw', 'data/raw'), ('data/models', 'data/models'), ('data/processed/mahalle_sentetik.csv', 'data/processed')]
datas += collect_data_files('customtkinter')


a = Analysis(
    ['run_afetnet.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=['sklearn.ensemble._forest', 'sklearn.tree._tree', 'sklearn.neighbors._typedefs', 'sklearn.utils._typedefs', 'scipy._lib.messagestream', 'matplotlib.backends.backend_tkagg'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='AFETNET-Lite',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='AFETNET-Lite',
)
