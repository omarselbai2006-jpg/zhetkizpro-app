# PyInstaller: сборка ЖеткізПро в папку dist/ZhetkizPro (ZhetkizPro.exe + _internal).
# Запуск из корня проекта: .venv\Scripts\pyinstaller packaging\zhetkizpro.spec --noconfirm
from pathlib import Path

ROOT = Path(SPECPATH).parent  # noqa: F821 — SPECPATH задаёт PyInstaller

datas = [
    (str(ROOT / "app/db/schema.sql"), "app/db"),
    (str(ROOT / "app/ui/theme.qss"), "app/ui"),
    (str(ROOT / "app/ui/icons"), "app/ui/icons"),
    (str(ROOT / "app/ui/assets"), "app/ui/assets"),
]

analysis = Analysis(  # noqa: F821
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    datas=datas,
    hiddenimports=["sklearn.ensemble._forest", "sklearn.ensemble._gb", "sklearn.ensemble._iforest"],
    excludes=["tkinter", "matplotlib", "IPython", "pytest", "pytestqt", "ruff", "notebook"],
    noarchive=False,
)
pyz = PYZ(analysis.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="ZhetkizPro",
    icon=str(ROOT / "packaging/zhetkizpro.ico"),
    version=str(ROOT / "packaging/version_info.txt"),
    console=False,
    upx=False,
)
COLLECT(  # noqa: F821
    exe,
    analysis.binaries,
    analysis.datas,
    name="ZhetkizPro",
    upx=False,
)
