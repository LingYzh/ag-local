# Modern newbie v3 state codec contract (2026-11-16)

Schema 8 adds exactly one DTO: `v5_server.business.h09_newbie_v3_projector.Projector`.
All six attributes are required and use exact runtime types:

| Attribute | Accepted runtime types |
| --- | --- |
| `_provider` | `NoneType`, `dict` |
| `_fresh` | `bool` |
| `_state` | `NoneType`, `dict` |
| `_provider_updates` | `dict` |
| `_effects` | `dict` |
| `_changed` | `bool` |

Schema 7 is frozen before adding the Newbie DTO. Its exact fingerprint remains
`2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268`, and its
reader does not contain the new class. Schema 8's current fingerprint is
`7f845e74a5d297f7b14d123f3281194fc0d5baa8374c20a64848315673769956`.
Versions 1 through 6 retain their existing contracts and fingerprints. The
codec accepts only exact reviewed version/fingerprint pairs for versions 1
through 8; it does not infer compatibility from version ordering or admit an
arbitrary hash.

The DTO is the production projector and must round-trip cold with its exact
class and fields. The graph codec also preserves aliases and exact primitive
key types, while rejecting cycles and object fields outside the selected
version's closed contract. Its responsibility ends at the DTO/schema graph:
it does not establish nested Newbie state semantics by itself. Call
`Projector.validate_current()` after decoding to validate state, effects,
provider ownership, typed provider keys, and receipt ordinal semantics.

The focused fixture exercises actual activation, first sign, and level-60
claims. It preserves the paid marker, returned servant UID, and the original
ownership boundary where hero inventory is stored in `own` while servant
records remain in their source provider. It also verifies a schema-7 packet
still reads while schema 7 rejects the schema-8 class and fields outside its
frozen contract.
