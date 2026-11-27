# Osiris state codec contract (2026-11-14)

Schema 7 adds exactly one checkpoint DTO: `v5_server.business.h09_osiris_projector.Projector`.
Its closed contract has seven exact attributes:

| Attribute | Accepted runtime types | Required |
| --- | --- | --- |
| `_provider` | `NoneType`, `dict` | yes |
| `_points_provider` | `NoneType`, `dict` | yes |
| `_fresh` | `bool` | yes |
| `_state` | `NoneType`, `dict` | yes |
| `_provider_updates` | `dict` | yes |
| `_effects` | `dict` | yes |
| `_changed` | `bool` | yes |

The DTO is the production Osiris projector, not a substitute object. Checkpoint
coverage must serialize real nonempty `begin`, `settle`, and `point_claim`
transitions, along with an untouched nullable projector. A cold decode must
preserve the exact class, field values, repeated projector identity, and aliases
between projector fields and objects shared in the encoded graph.

Schema headers are admitted only as exact version/fingerprint pairs. Historical
versions 1 through 5 retain their reviewed contracts and hashes. Schema 6 is
frozen as `CONTRACTS_V6` with fingerprint
`7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5`; it retains
Skuld and predates Osiris. Schema 7 has fingerprint
`2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268`.
Version 8 is unknown. A version 6 header cannot name Osiris or acquire any
post-freeze field, and a version 7 header paired with the schema 6 hash is
invalid.

Compatibility fixtures must remain exact historical inputs. The schema 6
Skuld fixture uses its frozen schema 6 contract and header directly. Schema 5
must continue restoring its Ash and Weekly projectors, while schema 5 and 6
readers reject the Osiris class. Existing schema 1 through 6 fixtures and
reader semantics remain unchanged.
