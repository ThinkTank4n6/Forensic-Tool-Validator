# PyInstaller spec for Forensic Tool Validator: one folder that runs by
# double-clicking ForensicToolValidator.exe. Built by build_exe.py. There is
# one spec; FME found that a second one drifts.
import os

ROOT = os.path.dirname(SPECPATH)

datas = [
    (os.path.join(ROOT, "ftv", "VERSION"), "ftv"),
    # The manual and the method, opened from File > Help.
    (os.path.join(ROOT, "MANUAL.md"), "ftv"),
    (os.path.join(ROOT, "docs", "METHOD.md"), "ftv"),
    (os.path.join(ROOT, "ftv", "web", "ui"), os.path.join("ftv", "web", "ui")),
]

a = Analysis(
    [os.path.join(ROOT, "launch.py")],
    pathex=[ROOT],
    datas=datas,
    hiddenimports=["ftv.web.app", "waitress", "pypdf", "cryptography.hazmat.primitives.asymmetric.ed25519"],
    excludes=["tkinter", "matplotlib", "numpy", "pytest"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="ForensicToolValidator",
          console=True, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="ForensicToolValidator")
