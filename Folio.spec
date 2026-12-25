# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.building.osx import BUNDLE
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas = [
    ('folio/web', 'folio/web'),
    ('prompts', 'prompts'),
    ('glossary.yaml', '.'),
    ('config.example.toml', '.'),
    ('.env.example', '.'),
]
binaries = []
# pypdfium2 / rapidocr 这些库会按名字动态找编解码器（utf-16-le、utf-8-sig 等），
# PyInstaller 静态分析扫不到，打包后会报 unknown encoding，所以把 encodings 整个带上
hiddenimports = ['folio'] + collect_submodules('encodings')
tmp_ret = collect_all('rapidocr_onnxruntime')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pypdfium2')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['pack_entry.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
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
    name='Folio',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='assets/Folio.icns',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Folio',
)

# 双击图标就能用：没有参数时自动打开界面（见 pack_entry.py）
app = BUNDLE(
    coll,
    name='Folio.app',
    icon='assets/Folio.icns',
    bundle_identifier='com.folio.reader',
    info_plist={
        'CFBundleName': 'Folio',
        'CFBundleDisplayName': 'Folio',
        'CFBundleShortVersionString': '0.3.4',
        'CFBundleVersion': '0.3.4',
        'NSHumanReadableCopyright': 'MIT License',
        'LSMinimumSystemVersion': '11.0',
        'NSHighResolutionCapable': True,
        'LSApplicationCategoryType': 'public.app-category.productivity',
    },
)
