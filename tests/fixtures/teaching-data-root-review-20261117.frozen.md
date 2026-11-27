# Teaching catalog root review: correction required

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

Status at this root note: rework queued for the original Luna worker when a
slot becomes available. Current data hash7e457e23... is pre-correction only.
