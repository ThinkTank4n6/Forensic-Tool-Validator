"""A signed record verifies, and any change to it does not.

Also: a protected key needs its passphrase, the wrong one is refused,
a replaced key is kept rather than deleted, and the passphrase and the
private key appear nowhere in a record.
"""

import copy
import json
import os

from _util import check, done, workdir

from ftv import signing

tmp = workdir("ftv-sign")
print("test_signing: signatures hold and tampering shows")

info = signing.generate("Det. Test", passphrase="correct horse")
check("a key is made, protected", info["protected"] and len(info["fingerprint"].split()) == 16)
rec = {"format": "ftv-record/1", "record_id": "x", "outcome": "criteria met",
       "results": {"totals": {"recovered": 20}}, "note": "naïve café ✓"}
try:
    signing.sign(rec)
    check("a protected key will not sign without its passphrase", False)
except signing.SigningError:
    check("a protected key will not sign without its passphrase", True)
try:
    signing.sign(rec, "wrong")
    check("the wrong passphrase is refused", False)
except signing.SigningError as exc:
    check("the wrong passphrase is refused", "passphrase" in str(exc))

signed = signing.sign(rec, "correct horse")
v = signing.verify(signed)
check("a signed record verifies", v["valid"] is True, v["reason"])
check("it is this machine's key", v["this_machines_key"] is True)
check("the fingerprint in the block is the key's", v["claimed_fingerprint_matches"])
check("signing did not change the record passed in", "signature" not in rec)

roundtrip = json.loads(json.dumps(signed, indent=2, sort_keys=True))
check("it still verifies after being written and read back", signing.verify(roundtrip)["valid"])

for what, change in [
    ("a number changed", lambda r: r["results"]["totals"].__setitem__("recovered", 21)),
    ("the outcome changed", lambda r: r.__setitem__("outcome", "criteria not met")),
    ("a field added", lambda r: r.__setitem__("extra", 1)),
    ("a non-ASCII character changed", lambda r: r.__setitem__("note", "naive cafe ✓")),
    ("the signature value changed", lambda r: r["signature"].__setitem__(
        "value", r["signature"]["value"][:-4] + "AAA=")),
]:
    bad = copy.deepcopy(signed)
    change(bad)
    check(f"tampering is caught: {what}", signing.verify(bad)["valid"] is False)

old_fp = info["fingerprint"]
signing.generate("Det. Test", passphrase="", replace=True)
check("a replaced key is kept, renamed",
      any(n.startswith("signing_key.pem.retired-") for n in os.listdir(os.path.dirname(
          signing.key_files()["private"]))))
v_old = signing.verify(signed)
check("a record signed by the old key still verifies", v_old["valid"])
check("and is no longer this machine's key", v_old["this_machines_key"] is False)
new = signing.sign(rec)
check("an unprotected key signs without a passphrase", signing.verify(new)["valid"])
check("the new key has a different fingerprint", new["signature"]["fingerprint"] != old_fp)

blob = json.dumps(signed)
with open(signing.key_files()["private"]) as fh:
    pem_body = "".join(fh.read().splitlines()[1:-1])
check("the passphrase is not in a record", "correct horse" not in blob)
check("the private key is not in a record", pem_body[:40] not in blob)
check("an unsigned record says so", signing.verify(rec)["valid"] is False)
done()
