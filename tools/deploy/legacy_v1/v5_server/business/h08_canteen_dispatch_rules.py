"""Pinned bounded dispatch policy and audited skill type table."""
import hashlib
import json

_SKILL_JSON = '{"audit_sha256":"6ec414d55d63a1b42b2d194db377a03f25bf10d59bd40e5befc60a28a660b172","bundle_sha256":"d39fcc02eb38d4966d3732d9008d75cb41913194942a4800ad5a7585104a0019","lua_sha256":"b1bf3816e8ab970c4855c0a1490d869392e5f5c2ec669ff1397860fef2204ff7","types":{"1001":2,"1002":2,"1003":4,"1004":4,"1005":4,"101":1,"102":1,"103":1,"104":1,"105":1,"106":1,"107":1,"108":1,"109":1,"110":1,"111":1,"112":1,"113":2,"114":2,"115":2,"116":2,"117":2,"118":2,"119":2,"120":2,"121":2,"122":2,"123":2,"124":2,"125":3,"126":3,"127":3,"128":4,"129":4,"130":4,"131":5,"132":6,"134":8,"135":9,"136":10,"2001":1,"2002":1,"2003":1,"30001":2,"30002":2,"30003":2,"40001":2,"40002":2,"40003":2,"50001":2,"50002":2,"50003":2,"60001":2,"60002":2,"60003":2}}'
SKILL_SHA256 = hashlib.sha256(_SKILL_JSON.encode("ascii")).hexdigest()
if SKILL_SHA256 != "dde6c82075a07249bd19410d302240c439a0f0ed0764fd5cc33a225b8b2bbb3b":
    raise RuntimeError("canteen-dispatch-skills-hash-mismatch")
SKILL_TYPES = json.loads(_SKILL_JSON)["types"]
POLICY = {
    "version": 1, "cost": "configured 120 divided evenly per member",
    "members": [1, 3], "durations": [480, 720, 1200],
    "skill_types_rejected": [7, 10], "refund": "exact replayed reserve only",
    "native_evidence": "480 minute one and two members only; other cases local compatibility",
    "claim_rules_sha256": "def77ea61d91680c806536f1a9ceb9ff30eb682c1dd905ce4e368866a42e280a",
    "skill_types_sha256": SKILL_SHA256,
    "batch": "58100 one atomic transaction, 1..4 distinct idle positions, no repeated heroes, same timestamp; ordinary policy, single full fatigue push; local compatibility without native success capture",
}
POLICY_SHA256 = hashlib.sha256(json.dumps(POLICY, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")).hexdigest()
if POLICY_SHA256 != "4f4ccbebd4a341f16d80c3c09395a1fc34746c5c98d0df2f53fa3f68080c30de":
    raise RuntimeError("canteen-dispatch-policy-hash-mismatch")
