"""Embed the routed trace and contact model in a standalone viewer."""
from pathlib import Path
import argparse
import json
import layout

p=Path(__file__).resolve().parent


def generate():
    data=layout.build()
    for part in data["components"]:
        del part["pins"]
    data.pop("vias")
    template=(p/"viewer.template").read_text(encoding="utf-8")
    return template.replace("@@BOARD@@",json.dumps(data,separators=(",",":")))


if __name__=="__main__":
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--check",action="store_true")
    path=p.parent/"Explore-M12.html"
    if a.parse_args().check:
        if path.read_text(encoding="utf-8")!=generate():
            raise SystemExit("Viewer differs from layout")
    else:
        path.write_text(generate(),encoding="utf-8",newline="\n")
