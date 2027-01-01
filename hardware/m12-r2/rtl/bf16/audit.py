"""Offline archive check. Use verify.py for live execution."""
import json
import sys

sys.dont_write_bytecode = True
import verify

if __name__ == "__main__":
    report = json.loads((verify.ROOT/"results.json").read_text(encoding="ascii"))
    _, ref = verify.reference()
    verify.check(report,ref)
    print("PASS BF16 archive,",report["checked"],"results, 3 negative controls")
