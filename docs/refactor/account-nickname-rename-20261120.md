# 2026-11-20 Account nickname change (`23012`)

## Evidence and gap

The latest APC formal release is `v5.0.5`, commit
`9702320e9e33bae80e06d411d55520b2bdec2584`, dated November 18, 2026. The
fixed 307/321 client schema defines `p23_pb.cs_23012.nick`, the `23009` account
provider's optional `is_changed_nick` and `system_change_nick_times` fields,
and the `23013` response fields `result`, `cost_item_list`,
`is_changed_nick`, and `system_change_nick_times`.

APC's `peripheral_service.py` in that release provides a bounded compatibility
reference: account-name setup and one subsequent name change advance the
`is_changed_nick` state without charge; later changes consume an existing
system allowance or one item-6 rename card. The name is trimmed, must be
non-empty, and is limited to 16 code points. The pinned client ItemCfg marks
item 6 as type 1 currency. These are APC and client compatibility references,
not claims about the official server.

The November 19 PC wiring audit listed `23012` as a candidate with no local
RPC owner or persistent account-name state. Before this change, `h08_profile`
owned only the `32009` profile fields and the local service had no `23012`
specification or authentication route.

## Implementation

`23012` now uses the existing profile role-transaction owner. It validates the
request and computes the `23013` response from the current `23009` account
provider. Name, rename state, and remaining free changes replay through the
existing role ledger and provider projection. A paid change can debit item 6
only when the live inventory source is `15009.currency_list`; it cannot consume
an item-6 row from another namespace. A same-name retry after setup is a
successful no-op and does not spend a card.

The local initialization and candidate-core bindings include `23012` as a
separate latest business addition. The published 151-module/205-handler
baseline and earlier profile-stage migration tuple remain unchanged. The
existing rule fingerprint changes because the role now accepts and projects a
new business transaction; exact old-save compatibility remains under review.
Final fingerprints are `h08_profile.RULES_SHA256` =
`422daa7e939b1da5bf49ca3e6884abcd88eddd132abb42dd91b51e7a9d69d728` and
`h07_role_transactions.RULES_SHA256` =
`58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433`.

## Verification and limits

Focused tests use synthetic account and inventory fixtures. They cover schema
encoding, name limits, two free state advances, item-6 charge from the pinned
currency provider, same-name retry, insufficient balance, and cold replay
through both the disposable role ledger and a temporary SQLite account. The
related profile-expiry, service-binding, initialization-runner, and local login
checks also pass. No game or packaged local service was started, and no formal
save was read or changed. Network tests used only temporary loopback fixtures.
This does not establish native-client acceptance.
