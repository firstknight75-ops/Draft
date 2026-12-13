"""Package only working-tree source files and verify every manifest member."""
from hashlib import sha256
from pathlib import Path, PurePosixPath
import sys
from zipfile import ZIP_DEFLATED, ZipFile

root=Path(sys.argv[1]).resolve()
out=Path(sys.argv[2]).resolve()
destination=Path(sys.argv[3]).resolve()
prefix=out.stem
paths=[]
for file in sorted(root.rglob("*")):
    path=file.relative_to(root)
    if (not file.is_file() or any(part in {".git","__pycache__"} for part in path.parts)
        or path.name=="SHA256SUMS" or file.suffix in {".pyc",".sqlite",".key",".pem"}):
        continue
    paths.append(file)
manifest=root/"SHA256SUMS"
manifest.write_text("".join(f"{sha256(p.read_bytes()).hexdigest()}  {p.relative_to(root).as_posix()}\n" for p in paths))
with ZipFile(out,"w",ZIP_DEFLATED,compresslevel=9) as zipfile:
    for file in sorted([*paths,manifest]):
        zipfile.write(file,PurePosixPath(prefix,file.relative_to(root).as_posix()))
with ZipFile(out) as zipfile:
    assert zipfile.testzip() is None
    assert len(zipfile.namelist())==len(paths)+1
    for line in zipfile.read(prefix+"/SHA256SUMS").decode().splitlines():
        expected,path=line.split("  ",1)
        assert expected==sha256(zipfile.read(prefix+"/"+path)).hexdigest()
    zipfile.extractall(destination)
print(f"manifest_entries={len(paths)} zip_bytes={out.stat().st_size} sha256={sha256(out.read_bytes()).hexdigest()}")
