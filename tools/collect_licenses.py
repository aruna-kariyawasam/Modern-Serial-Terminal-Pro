"""Copy the licence texts of the libraries inside the packaged app to a folder. PyQt5's GPL requires this."""
import shutil
import sys
from importlib import metadata
from pathlib import Path

PACKAGES = ("PyQt5", "PyQt5-Qt5", "PyQt5-sip", "pyserial", "psutil", "pyqtgraph", "numpy")

target = Path(sys.argv[1])
target.mkdir(parents=True, exist_ok=True)
summary = []
for name in PACKAGES:
    package = metadata.distribution(name)
    info = package.metadata
    summary.append(f"{name} {package.version}: {info.get('License-Expression') or (info.get('License') or 'see below').splitlines()[0]}"
                   f"  {info.get('Home-page') or ''}")
    for file in package.files or []:
        if ".dist-info" in str(file) and any(word in file.name.upper() for word in ("LICENSE", "LICENCE", "COPYING")):
            source = Path(file.locate())
            if source.is_file():
                shutil.copy(source, target / f"{name} - {source.name}{'' if source.suffix else '.txt'}")
(target / "README.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
print("\n".join(summary))
