"""Remove only NETS routing from the archived R2 buffered DEF. Retain all terminals."""
import gzip,sys,re
from pathlib import Path
src,dst=map(Path,sys.argv[1:])
with gzip.open(src,"rb") as f:
    data=f.read()
body,nets=data.split(b'\nNETS ',1)
section,tail=nets.split(b'\nEND NETS',1)
if section.count(b'\n    - ')!=152955:raise ValueError("unexpected R2 source")
stripped,n=re.subn(rb'\n +\+ ROUTED [^;]*;',b' ;',section)
if n!=152955 or b' ROUTED ' in stripped:raise ValueError(f"removed {n} routes")
dst.write_bytes(body+b'\nNETS '+stripped+b'\nEND NETS'+tail)
