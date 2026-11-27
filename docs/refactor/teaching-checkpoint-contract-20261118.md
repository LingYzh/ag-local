# Teaching checkpoint contract (2026-11-18)

## Schema 11 change

Schema 11 extends only the existing `v5_server.business.h08_hero_trial.Projector` checkpoint DTO. Its required `_provider` field remains `None` or a dictionary. The optional `_base_provider` field accepts `None` or a dictionary and may be absent when restoring checkpoints written before schema 11.

The schema 10 owner remains frozen with only the required `_provider` field. Its fingerprint is `f05707bc81b1fa5442af40bcd8bab8c9a454baef5edb2d4087c28259f2bdf571`. Schema 11 has fingerprint `54a4573cf268101eb2b8ff9a48156be9e37a8cbbbd65bb7e55d3e342097b8dfa`. A schema 10 document that injects `_base_provider`, including a null value, is invalid. Historical readers retain their exact recorded contracts and class sets.

The optional base provider keeps the teaching owner able to carry the current command 47001 base-stage provider alongside command 47003 hero teaching state. Omitting the field remains valid for older owners; `_provider` stays required.

## Modern teaching stock facts

The modern stock-fact set includes exactly the newly registered teaching rows:

- Condition 406, parameter `[0]`: task 160160, need 2; task 160225, need 6.
- Condition 405, parameter `[402]`: task 160173, need 5.

These rows read current providers 47001 and 47003 through the original teaching owner. Missing providers do not manufacture progress. Unknown raw stage 6020304 is not a registered chapter and contributes no condition 405 progress. Hero teaching stages count only under their native hero owner. Other condition 405 parameters and unregistered legacy teaching tasks remain outside the modern stock-fact set.

## Verification

Focused contract and fact coverage lives in `tests/network/test_h09_teaching_state_codec.py` and `tests/network/test_h09_newbie_v3_facts.py`. The teaching task helper's provider-level edge cases remain covered by `tests/network/test_h09_teaching_tasks.py`.
