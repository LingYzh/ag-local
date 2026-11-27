# Teaching catalog root review: correction accepted

The initial generated teaching catalog passed its five checks but root rejected
its template method and cost interpretations after reading the actual bytecode
bindings. Counts/raw configs/NPC/Chapter membership remain separate evidence;
those five checks do not establish that the generated method mapping is right.

LuaJIT assigns FNEW to a register BEFORE TSETS registers that same register
under a method name. The initial evidence/catalog incorrectly paired a method
with the NEXT FNEW, shifting methods by one. Use the trace's already resolved
child_prototype_index, not instruction.d as a prototype number.

Root reproducible binding evidence is
qa/resume-20261117/teaching-root-method-bindings.json. It reads the inert
capture-4 traces only, never executes Lua. Both teaching template parent9:

| Method | FNEW pc -> TSETS pc | Child | Actual body |
| --- | --- | --- | --- |
| GetDest | 8 -> 9 | 2 | self.id |
| GetStageId | 10 -> 11 | 3 | self.id |
| GetType | 12 -> 13 | 4 | corresponding BattleConst teaching enum |
| GetMap | 14 -> 15 | 5 | cfg.map, plus false return value |
| GetAILevel | 16 -> 17 | 6 | cfg.ai_level |
| GetEnemyLevel | 18 -> 19 | 7 | cfg.monster_level |

BaseStageTemplate parent59: GetCost is FNEW49 -> TSETS50 -> child23,
whose body KSHORT0/RET1 returns0. The following FNEW51 -> TSETS52 -> child24
is GetAttributeFactor, which reads attribute_factor and constructs Vector3.
The original catalog/contract cost account incorrectly attributed this next
method to GetCost. Raw teaching rows still have no cost field; preserve that
fact separately from the inherited template getter's proven static zero.

Correction must update the NEW catalog/test/contract/QA only, retain old raw
QA artifacts and h08 captured skill35 compatibility, and add a real
FNEW/register/TSETS/child binding regression rather than mirror the old evidence.
No runtime registration or teaching gameplay acceptance until reviewed again.

Rework was subsequently reviewed and accepted. The corrected catalog hash is
fa21fe2629c300ad429979c5a2d69a3f59b38c3d3b2c7228a68a4dc1624d133c.
Its five checks now bind preceding FNEW/register/TSETS/child correctly. Root
also verified the pure player:95 Chapter members pass real request and response
Codec round trips. Empty repeated request `opts` is allowed to be absent after
decode; no other required field is relaxed. The captured4031170 path still uses
the original35-level skill fixture, independently of native skill25.

The old7e457e23... catalog is rejected evidence. Corrected static and pure
Codec acceptance does not establish runtime teaching ownership, SQL rewards,
task progress or native victories; those remain separate implementation work.
