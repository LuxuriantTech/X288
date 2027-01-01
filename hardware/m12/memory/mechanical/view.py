"""Embed the checked part locations into the self-contained offline viewer."""

import json
from pathlib import Path
from dataclasses import asdict
if __package__:
    from .geometry import build, SPECS, test
else:
    from geometry import build, SPECS, test

HERE = Path(__file__).resolve().parent
HTML = HERE.parent / "Explore-X288.html"


def update(check=False):
    data = {}
    for model in SPECS:
        parts = build(model)
        test(model, parts)
        data[model] = [asdict(p) for p in parts]
    html = HTML.read_text(encoding="utf-8")
    a, b = html.split('<script id="geometry" type="application/json">')
    current, c = b.split("</script>", 1)
    payload = json.dumps(data, sort_keys=True, separators=(",", ":"))
    if check:
        assert current == payload
    else:
        HTML.write_text(
            a + '<script id="geometry" type="application/json">' + payload + "</script>" + c,
            encoding="utf-8",
            newline="\n",
        )


if __name__ == "__main__":
    import sys

    update("--check" in sys.argv)
