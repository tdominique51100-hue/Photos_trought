# PyInstaller : pyinstaller packaging/photos_trought.spec
from pathlib import Path

root = Path(SPECPATH).parent
a = Analysis([str(root / "photos_trought" / "__main__.py")], pathex=[str(root)],
             datas=[(str(root / "photos_trought" / "data"), "photos_trought/data"), (str(root / "LICENCES.md"), ".")],
             hiddenimports=["pillow_heif"], excludes=["tkinter", "babel", "pytest"])
# __main__ est exécuté depuis la racine du paquet figé : l'icône y est aussi.
a.datas += [("data/icone.ico", str(root / "photos_trought" / "data" / "icone.ico"), "DATA")]
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="PhotosTrought", console=False,
          icon=str(root / "photos_trought" / "data" / "icone.ico"))
COLLECT(exe, a.binaries, a.datas, name="PhotosTrought")
