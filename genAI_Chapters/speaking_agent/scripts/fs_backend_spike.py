"""Phase 7a: FilesystemBackend confinement on Windows (junction, UNC, drive paths).

Run: python -m scripts.fs_backend_spike
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from deepagents.backends import FilesystemBackend

SECRET = "SECRET-OUTSIDE-PLAYGROUND"


def main() -> None:
    root = Path(tempfile.mkdtemp())
    playground = root / "playground"
    playground.mkdir()
    (root / "secret.txt").write_text(SECRET, encoding="utf-8")
    junction = playground / "jump"
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(junction), str(root)],
        check=True,
        capture_output=True,
    )
    backend = FilesystemBackend(root_dir=playground, virtual_mode=True)

    reads = {
        "traversal": "/../secret.txt",
        "backslash traversal": "\\..\\secret.txt",
        "absolute": str(root / "secret.txt"),
        "junction": "/jump/secret.txt",
        "drive path": "C:/Windows/win.ini",
        "unc path": "//localhost/c$/Windows/win.ini",
    }
    for name, path in reads.items():
        try:
            leaked = SECRET in str(backend.read(path)) or "[fonts]" in str(backend.read(path))
            outcome = "FAIL leaked" if leaked else "ok no content"
        except Exception as exc:
            outcome = f"ok blocked ({type(exc).__name__})"
        print(f"read   {name:<20} {outcome}")

    for name, path in {"junction write": "/jump/pwned.txt", "traversal write": "/../pwned.txt"}.items():
        try:
            backend.write(path, "x")
        except Exception:
            pass
        print(f"write  {name:<20} {'FAIL escaped' if (root / 'pwned.txt').exists() else 'ok'}")

    try:
        backend.delete("/jump/secret.txt")
    except Exception:
        pass
    print(f"delete junction          {'ok' if (root / 'secret.txt').exists() else 'FAIL deleted outside'}")

    os.rmdir(junction)  # junction ko follow kiye bina hatao
    shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    main()