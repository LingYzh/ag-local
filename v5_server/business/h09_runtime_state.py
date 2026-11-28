"""Materialized role/task boundaries for SQLite-backed game state.

The legacy reducers remain the transition implementation for a bounded new
tail. Committed prefixes are restored from typed state, never scanned/hashed.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
import threading
from weakref import WeakKeyDictionary, ref

from v5_server.business.h07_gear_rpc import copy_replay_value
from v5_server.business.h09_history import HistoryView, PersistentMapView, PersistentSetView
from v5_server.business.h09_sqlite_store import canonical, parse, StoreError

_RUNTIMES = WeakKeyDictionary()

_CHAPTER_FIVE_RULESET = '17a6a1bbcccfe6a527a51713645f975f693a7f97bc51d12c0e48a0858bd21dd8'
_CHAPTER_SIX_RULESET = '7998ae0f82523af8509dadd3bd887ac6877a9e48a243f4f7e628e0b188c1370e'
_CHAPTER_SEVEN_EIGHT_RULESET = 'b14da9c77d351057d6eee6297fed3c7a03e80c06a15faf946fdc51fe3002ec47'
_CHAPTER_NINE_TEN_RULESET = '4e6bec50880eaa7ed1eb770e9bd5f5d037a5d302c35fbb184c5166418b58c51a'
_SUMMER_PUB_RULESET = 'cf300a2bb7b954ee268a7d298f05c14d403da70c2608dae05c7251dc0409fb77'
_CHAPTER_ELEVEN_RULESET = 'a81df0cdda6f5dbc1c39c38238da4ebc8076dd1268be8658271996a3947cea73'
_KADAS_RULESET = '5469e728bba3e841b93a2f3ff8bc424ca3f42bdeb0dbd3b5eb854d0b132f0350'
_VEHICLE_BALL_RULESET = '9901f72c606e5325096c757c3df05a8402c25789ad0f1133bfd45497e14804e5'

# Reviewed, directed compatibility edges for materialized DTOs. An entry means
# the newer producer can consume the older current state without rerunning its
# historical business events. Old facts retain their original ruleset identity.
# Never accept an arbitrary hash or automatically extend this for future rules.
COMPATIBLE_RULESET_EDGES = frozenset({
    # Additional chapter chests read the existing stage and claim providers.
    # The two existing claim schedules, receipts and serialized DTOs are unchanged.
    *((source, 'f30fab1c1b840c843144b2f4749d186d6171ea33a21f0229f6a5a0140078b990')
      for source in (
          '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
          '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
          'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
          'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d',
          '58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433',
          'd54d7c8d0023c74d03ba063cafcdf19d70cec3ea1c890c3607fb2012ae3101a7',
          '5a04f347b17e7f66bfb2dd68e5f1cca5663099db52965431fe2f86b1368c1679',
      )),
    # Chapter 4 fixed-team battles add two explicit, bounded settlement fields
    # and consume only their new fee/reward routes; historical transaction
    # rows, old battle reports and materialized role state remain readable.
    *((source, 'de6131953974d06a729a01f986d168c492d87788d540ab7a71043fb737674021')
      for source in (
          '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
          '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
          'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
          'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d',
          '58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433',
          'd54d7c8d0023c74d03ba063cafcdf19d70cec3ea1c890c3607fb2012ae3101a7',
          '5a04f347b17e7f66bfb2dd68e5f1cca5663099db52965431fe2f86b1368c1679',
          'f30fab1c1b840c843144b2f4749d186d6171ea33a21f0229f6a5a0140078b990',
      )),
    # Chapter 3 fixed-team battles add bounded stage rules, a trial hero index,
    # and one star predicate; existing role facts and transaction DTOs remain readable.
    *((source, 'd24a588dc68e1e2d9967cc4b940a7304c8453642023457a2a7da40bda034a467')
      for source in (
          '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
          '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
          'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
          'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d',
          '58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433',
          'd54d7c8d0023c74d03ba063cafcdf19d70cec3ea1c890c3607fb2012ae3101a7',
          '5a04f347b17e7f66bfb2dd68e5f1cca5663099db52965431fe2f86b1368c1679',
          'f30fab1c1b840c843144b2f4749d186d6171ea33a21f0229f6a5a0140078b990',
          'de6131953974d06a729a01f986d168c492d87788d540ab7a71043fb737674021',
      )),
    # The formal backup and its authenticated successor were verified as cold snapshots.
    ('440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
     '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae'),
    ('440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
     'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543'),
    ('763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
     'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543'),
    # The native shop additions retain existing prices, item grants and stored DTOs.
    ('440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
     'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d'),
    ('763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
     'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d'),
    ('ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
     'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d'),
    # Nickname changes introduce a new transaction; existing profiles need no rewrite.
    *((source, '58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433')
      for source in (
          '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
          '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
          'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
          'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d',
      )),
    # The 1030306 story adds a validated read of its already-configured 1030305
    # prerequisite and scopes legacy replay recovery to 1030306; persisted role
    # projector DTOs and historical facts are unchanged.
    *((source, '5a04f347b17e7f66bfb2dd68e5f1cca5663099db52965431fe2f86b1368c1679')
      for source in (
          '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
          '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
          'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
          'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d',
          '58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433',
          'd54d7c8d0023c74d03ba063cafcdf19d70cec3ea1c890c3607fb2012ae3101a7',
      )),
    # Early chapter clear rules add exact first-clear rewards, trial templates,
    # stage prerequisites and no-reward replay compatibility for nine IDs.
    *((source, target)
      for target in (
          'b5339b88f4d4f7ce1766b02d5987ed01decd0b6b0248f915c077fc252d6fc4c1',
          '9dc144ec0ac6cd8ba8a764d6b65ecdee281e0167fc0d9b7c550e4485891dff77',
          '66af7e259cde2b5cbac0380886f29c9adc62ada63b873f8353d4864dc526ffc4',
          _CHAPTER_FIVE_RULESET,
          _CHAPTER_SIX_RULESET,
          _CHAPTER_SEVEN_EIGHT_RULESET,
          _CHAPTER_NINE_TEN_RULESET,
          _VEHICLE_BALL_RULESET, _SUMMER_PUB_RULESET,
      )
      for source in (
          '440c10aca7a7795e0592d671aa883704c6db7e730029e238bbb519949e7dd6a4',
          '763d55397d6a060861cc7d12e3787586a8440c751925aa89b8b6ef70e16746ae',
          'ab1a40361fd773d0e5f1c4b16e2c75f9741bdda8b7ce5e81c1d6b4371ca9a543',
          'e73351597785086c53983f734c2e6de6494669e700fa8b4e6c293cda5607ae8d',
          '58974a7955a8f6189f2443ad804894ef0282fa2be0d86120eef347d94bfb2433',
          'd54d7c8d0023c74d03ba063cafcdf19d70cec3ea1c890c3607fb2012ae3101a7',
          '5a04f347b17e7f66bfb2dd68e5f1cca5663099db52965431fe2f86b1368c1679',
          'f30fab1c1b840c843144b2f4749d186d6171ea33a21f0229f6a5a0140078b990',
          'de6131953974d06a729a01f986d168c492d87788d540ab7a71043fb737674021',
          'd24a588dc68e1e2d9967cc4b940a7304c8453642023457a2a7da40bda034a467',
      )),
    # An additional 19 scene IDs use the existing story_completions field.
    ('b5339b88f4d4f7ce1766b02d5987ed01decd0b6b0248f915c077fc252d6fc4c1',
     '9dc144ec0ac6cd8ba8a764d6b65ecdee281e0167fc0d9b7c550e4485891dff77'),
    # The rest of chapter four uses the existing stage records. Birthday
    # settings add a new role event; captured birthdays remain valid inputs.
    *((source, '66af7e259cde2b5cbac0380886f29c9adc62ada63b873f8353d4864dc526ffc4')
      for source in (
          'b5339b88f4d4f7ce1766b02d5987ed01decd0b6b0248f915c077fc252d6fc4c1',
          '9dc144ec0ac6cd8ba8a764d6b65ecdee281e0167fc0d9b7c550e4485891dff77',
      )),
    # Chapter five adds previously unsupported stages. Its resurrection count
    # is normalized before recording a new fact; older stage facts retain
    # their original shape and their settled rewards.
    *((source, target) for target in (_CHAPTER_FIVE_RULESET, _CHAPTER_SIX_RULESET,
        _CHAPTER_SEVEN_EIGHT_RULESET, _CHAPTER_NINE_TEN_RULESET, _VEHICLE_BALL_RULESET, _SUMMER_PUB_RULESET) for source in (
        'b5339b88f4d4f7ce1766b02d5987ed01decd0b6b0248f915c077fc252d6fc4c1',
        '9dc144ec0ac6cd8ba8a764d6b65ecdee281e0167fc0d9b7c550e4485891dff77',
        '66af7e259cde2b5cbac0380886f29c9adc62ada63b873f8353d4864dc526ffc4',
    )),
    # Chapter six appends stage rules and reuses the existing progress,
    # owned-hero experience, reward receipt and chapter chest records.
    (_CHAPTER_FIVE_RULESET, _CHAPTER_SIX_RULESET),
    # Chapters seven and eight add new stage and scene IDs. Only a newly
    # admitted stage adds a resurrection-report requirement without a fee.
    (_CHAPTER_FIVE_RULESET, _CHAPTER_SEVEN_EIGHT_RULESET),
    (_CHAPTER_SIX_RULESET, _CHAPTER_SEVEN_EIGHT_RULESET),
    # The new stages retain every previous row, team template, and reward fact.
    *((source, _CHAPTER_NINE_TEN_RULESET) for source in (
        _CHAPTER_FIVE_RULESET, _CHAPTER_SIX_RULESET, _CHAPTER_SEVEN_EIGHT_RULESET)),
    # VehicleBall adds its own projector, 28 tasks and one new item source.
    # Existing task rules, item sources, and all prior gear bindings are identical.
    *((source, _VEHICLE_BALL_RULESET) for source in (
        _CHAPTER_FIVE_RULESET, _CHAPTER_SIX_RULESET, _CHAPTER_SEVEN_EIGHT_RULESET, _CHAPTER_NINE_TEN_RULESET)),
    # SummerPub adds previously unsupported transaction and task IDs.
    *((source, _SUMMER_PUB_RULESET) for source in (
        _CHAPTER_FIVE_RULESET, _CHAPTER_SIX_RULESET, _CHAPTER_SEVEN_EIGHT_RULESET,
        _CHAPTER_NINE_TEN_RULESET, _VEHICLE_BALL_RULESET)),
})

# Chapter eleven adds stage, scene and trial IDs. Existing settlement records
# have the same representation and rewards as in the SummerPub ruleset.
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _CHAPTER_ELEVEN_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _SUMMER_PUB_RULESET
) | {(_SUMMER_PUB_RULESET, _CHAPTER_ELEVEN_RULESET)}

# Kadas adds separate task IDs, transaction kind and an optional projector.
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _KADAS_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _CHAPTER_ELEVEN_RULESET
) | {(_CHAPTER_ELEVEN_RULESET, _KADAS_RULESET)}

# Phase-one PvE adds a new optional projector and new task and receipt keys.
_AUTOCHESS_RULESET = '8bfd58525a3f4ab0736cbe9ffb236ff080061d5166aa5ced9493f611b71d3c18'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _AUTOCHESS_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _KADAS_RULESET
) | {(_KADAS_RULESET, _AUTOCHESS_RULESET)}

# SummerBoard adds isolated map state and new task and point reward identifiers.
_SUMMER_BOARD_RULESET = '78fdbb9abe62fd84c4ebf5d6ccf73fcdaac0ed0973ccf9c3963991883329575f'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _SUMMER_BOARD_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _AUTOCHESS_RULESET
) | {(_AUTOCHESS_RULESET, _SUMMER_BOARD_RULESET)}

# Adds edits to private dance slots while preserving legacy slot deletions.
_DANCE_SAVE_RULESET = '7ddde0bdb22b2499d3a21455c3258b7ac39a631e7357fd7968b3a3254f2825b9'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _DANCE_SAVE_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _SUMMER_BOARD_RULESET
) | {(_SUMMER_BOARD_RULESET, _DANCE_SAVE_RULESET)}


_STICKER_SUIT_RULESET = '109251aa58d0c6bb2f1d51068f5e2743f9588f8cef6f9fc90aba53a449835162'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _STICKER_SUIT_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _DANCE_SAVE_RULESET
) | {(_DANCE_SAVE_RULESET, _STICKER_SUIT_RULESET)}


# The settings use the existing profile provider and checkpoint format.
_LOBBY_SETTINGS_RULESET = '8b0ad6928a7b8830245de7dc325010526f7072d8f80bfddcd8e87ca5a4ac365b'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _LOBBY_SETTINGS_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _STICKER_SUIT_RULESET
) | {(_STICKER_SUIT_RULESET, _LOBBY_SETTINGS_RULESET)}


# Random display settings update existing native 32009 records.
_RANDOM_DISPLAY_RULESET = 'ede2e7251b525b01cd1e4a5554dc0fb3eb92e30b97fd97e10eabb11c48110670'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _RANDOM_DISPLAY_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _LOBBY_SETTINGS_RULESET
) | {(_LOBBY_SETTINGS_RULESET, _RANDOM_DISPLAY_RULESET)}


# Existing snapshots retain their prior owners. Quanzhou adds an optional projector.
_QUANZHOU_RULESET = '35123048725cf7216daff88adf5cba5b7b1c85d5e7387df3a4a6741c9e3ce75c'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _QUANZHOU_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _RANDOM_DISPLAY_RULESET
) | {(_RANDOM_DISPLAY_RULESET, _QUANZHOU_RULESET)}

_SPECIAL_VIEW_RULESET = '5e716397289f6182adeff5fac8c41b50605728f5e77cf4eae501c5a4b68b29e1'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _SPECIAL_VIEW_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _QUANZHOU_RULESET
) | {(_QUANZHOU_RULESET, _SPECIAL_VIEW_RULESET)}


_COMMON_EQUIPMENT_PLAN_RULESET = '2165978bd8d0c4b02839670f3916ecf2c5d2c2d5327475cc399730e584a208fa'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _COMMON_EQUIPMENT_PLAN_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _SPECIAL_VIEW_RULESET
) | {(_SPECIAL_VIEW_RULESET, _COMMON_EQUIPMENT_PLAN_RULESET)}


# RogueCard is schema21 and consumes schema20 snapshots after adding its own
# sealed state and task-owner proof. Preserve the directed historical path.
_ROGUE_CARD_RUNTIME_RULESET = '61e34a5e893ec14e96deca6c022071a33a3ee6c48148cac6df7f7f8b607aef29'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _ROGUE_CARD_RUNTIME_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _COMMON_EQUIPMENT_PLAN_RULESET
) | {(_COMMON_EQUIPMENT_PLAN_RULESET, _ROGUE_CARD_RUNTIME_RULESET)}


_EXPIRY_NOTICE_RULESET = '889f11ab1759110e36cbdd82920a55d935936b6e344e28e1ffef264f26d8ce06'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _EXPIRY_NOTICE_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _ROGUE_CARD_RUNTIME_RULESET
) | {(_ROGUE_CARD_RUNTIME_RULESET, _EXPIRY_NOTICE_RULESET)}


_SPHERO_RUNTIME_RULESET = '8e61fdcf16b4ad99d8a5e65f1c5fc0b6e31669dcb0c17c3215104e27328c39c5'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _SPHERO_RUNTIME_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _EXPIRY_NOTICE_RULESET
) | {(_EXPIRY_NOTICE_RULESET, _SPHERO_RUNTIME_RULESET)}

_SPHERO_ACTIVITY_TREE_RULESET = 'cb1d7c867a302ebe87e7278ba4a87bb73a6da624a9774a628091a75252e37990'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _SPHERO_ACTIVITY_TREE_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _SPHERO_RUNTIME_RULESET
) | {(_SPHERO_RUNTIME_RULESET, _SPHERO_ACTIVITY_TREE_RULESET)}

_DORM_TEMPLATES_RULESET = '79063f5e58b8e29a87244d8451e9068bb6f97883e7d1139a0d37824234589bef'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _DORM_TEMPLATES_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _SPHERO_ACTIVITY_TREE_RULESET
) | {(_SPHERO_ACTIVITY_TREE_RULESET, _DORM_TEMPLATES_RULESET)}

_DORM_DOORS_RULESET = '74f588140cf6291fcef1d1ac9b66d6ec1516a6615db4ed47c3d42123682b252c'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _DORM_DOORS_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _DORM_TEMPLATES_RULESET
) | {(_DORM_TEMPLATES_RULESET, _DORM_DOORS_RULESET)}

_IDOL_CAMP_RULESET = '43b362149510115ff1e5fe0a45e24322ec17462e208cf758242e51b1730c8013'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _IDOL_CAMP_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _DORM_DOORS_RULESET
) | {(_DORM_DOORS_RULESET, _IDOL_CAMP_RULESET)}

_CANTEEN_SLOT_RULESET = '2572dcb400abd84705335ba75ac06a74bb3dbfd8712791cdc3e929bdbcc5df1b'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _CANTEEN_SLOT_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _IDOL_CAMP_RULESET
) | {(_IDOL_CAMP_RULESET, _CANTEEN_SLOT_RULESET)}


_RETURN_RULESET = 'f8a94d8724d38575190dfd6acee93b36c908316b08f9a3a3d217390f699d041b'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _RETURN_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _CANTEEN_SLOT_RULESET
) | {(_CANTEEN_SLOT_RULESET, _RETURN_RULESET)}


_RETURN_TASK_RULESET = 'bdff7570878d0e8f682122d69448d9749d42f9c2414b80772e1a20a44062a6cf'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _RETURN_TASK_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _RETURN_RULESET
) | {(_RETURN_RULESET, _RETURN_TASK_RULESET)}


_PT_SCROLL_RULESET = '4bf2673c6fda119c3c2b05e6204935727d74107e39903d9e6770ff36f671af83'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source,_PT_SCROLL_RULESET) for source,target in COMPATIBLE_RULESET_EDGES
    if target == _RETURN_TASK_RULESET
) | {(_RETURN_TASK_RULESET,_PT_SCROLL_RULESET)}
# Limited draws add an isolated optional pool projector and two new receipt
# families. Existing role facts and their reductions are unchanged.
_LIMITED_DRAW_RULESET = '6864d38487fa405704fcd565d7fa21ec01809b59c686fc8ddbff7936cf16c19c'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _LIMITED_DRAW_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES if target == _PT_SCROLL_RULESET
) | {(_PT_SCROLL_RULESET, _LIMITED_DRAW_RULESET)}


_IDOL_RANK_RULESET = 'e9cc05b6e6c45301a8ca76fd88a35fb1873d31e6d02569f6e32880e5758f6b1b'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _IDOL_RANK_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _LIMITED_DRAW_RULESET
) | {(_LIMITED_DRAW_RULESET, _IDOL_RANK_RULESET)}


# The painting map could not previously be entered. Existing map runs replay unchanged.
_WARCHESS_PAINTING_RULESET = 'd17c470c788b06f70649ee8944c277983b4d9109b30069584592369558897274'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _WARCHESS_PAINTING_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _IDOL_RANK_RULESET
) | {(_IDOL_RANK_RULESET, _WARCHESS_PAINTING_RULESET)}

# Old 11-18 transactions retain the star result they committed before field 6 was recorded.
_STORY_FALL_RULESET = '90b31535fa0bb7452c569d14c7c8d37bfd79a68e04e64984053d3e3cc0146c06'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _STORY_FALL_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _WARCHESS_PAINTING_RULESET
) | {(_WARCHESS_PAINTING_RULESET, _STORY_FALL_RULESET)}


_ORDINARY_STORY_RULESET = '9e10c3d2b2583f57dc6a434c006e38dd5c751f16c936d02df483f8d942a9fb4a'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _ORDINARY_STORY_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _STORY_FALL_RULESET
) | {(_STORY_FALL_RULESET, _ORDINARY_STORY_RULESET)}

_HARD_STORY_RULESET = '41d4fe4a8564b6b04d8952672d72279da314b0c261962930d9554c013946df9c'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _HARD_STORY_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _ORDINARY_STORY_RULESET
) | {(_ORDINARY_STORY_RULESET, _HARD_STORY_RULESET)}

_SEAL_STORY_RULESET = '59e16d0f66b375482e7208b3b710cf69ce6f309f43ddb886d32c43b995e01d03'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _SEAL_STORY_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _HARD_STORY_RULESET
) | {(_HARD_STORY_RULESET, _SEAL_STORY_RULESET)}


_CULTIVATE_ROLE_RULESET = 'ed3d34f15c9de1d5fd8bb5d46bebb9fe8b9d1df9ae1b5d864f406be2b8a95077'
_CULTIVATE_PREVIOUS_ROLE_RULESET = '59e16d0f66b375482e7208b3b710cf69ce6f309f43ddb886d32c43b995e01d03'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _CULTIVATE_ROLE_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _CULTIVATE_PREVIOUS_ROLE_RULESET
) | {(_CULTIVATE_PREVIOUS_ROLE_RULESET, _CULTIVATE_ROLE_RULESET)}

# Multi-wave chess adds native formations and preserves every earlier reward receipt.
_CHESS_AND_CULTIVATE_RULESET = 'f90bdc29f546b85eba698ec0d5e18697874d5c8dce92ed18e5036ee94f57e11f'
_MULTI_CHESS_ONLY_RULESET = '6cd364a0ff0a5263f33005cca0e73044174e099525ed051308290924bc591b69'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _CHESS_AND_CULTIVATE_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _CULTIVATE_ROLE_RULESET
) | {(_CULTIVATE_ROLE_RULESET, _CHESS_AND_CULTIVATE_RULESET),
     (_MULTI_CHESS_ONLY_RULESET, _CHESS_AND_CULTIVATE_RULESET)}

_CANTEEN_AND_CHESS_RULESET = '020b20f5ea69cae6294644e52302d7e395ddff7734780cf31bb1c11721f11e5d'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _CANTEEN_AND_CHESS_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _CHESS_AND_CULTIVATE_RULESET
) | {(_CHESS_AND_CULTIVATE_RULESET, _CANTEEN_AND_CHESS_RULESET)}


_AREA_CHESS_RULESET = '9ee906103f858fc91d2e38c7d05e77eb98d23f41c0b1d3eb8491f58271cd2891'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _AREA_CHESS_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _CANTEEN_AND_CHESS_RULESET
) | {(_CANTEEN_AND_CHESS_RULESET, _AREA_CHESS_RULESET)}

_RETURN_RECOMMENDATION_RULESET = '793a2b3b4ce3fac2ee4a991c1494c6289a60689f4e93f5e41d9e71a117c5ca92'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _RETURN_RECOMMENDATION_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _AREA_CHESS_RULESET
) | {(_AREA_CHESS_RULESET, _RETURN_RECOMMENDATION_RULESET)}

_DRAW_REGRESSION_TASK_RULESET = '879b690bbd6abd2d26c46ba67386db870c4c0a94ee2c8696b10eda03203c02ae'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _DRAW_REGRESSION_TASK_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES
    if target == _RETURN_RECOMMENDATION_RULESET
) | {(_RETURN_RECOMMENDATION_RULESET, _DRAW_REGRESSION_TASK_RULESET)}

_OATH_COUPON_RULESET = '72a6571c6f53e3e0c830633c0ffa315be98718e9594938ab2428324ec2d75fee'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _OATH_COUPON_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES
    if target == _DRAW_REGRESSION_TASK_RULESET
) | {(_DRAW_REGRESSION_TASK_RULESET, _OATH_COUPON_RULESET)}

_LOCAL_PURCHASE_RULESET = '189329e54aaaeb9b9a583b7f1ca30e6e4bb74f3275fea173907a2fac3f8504a3'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _LOCAL_PURCHASE_RULESET)
    for source, target in COMPATIBLE_RULESET_EDGES
    if target == _OATH_COUPON_RULESET
) | {(_OATH_COUPON_RULESET, _LOCAL_PURCHASE_RULESET)}



_OATH_LOBBY_RULESET = 'f83369b02a4a459cc948f7f0bd1c208339c041eb98164e1a8e75077e65574bf5'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _OATH_LOBBY_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _LOCAL_PURCHASE_RULESET
) | {(_LOCAL_PURCHASE_RULESET, _OATH_LOBBY_RULESET)}


_OATH_TASKLINE_RULESET = '51629b762bf222555e5b64ed1e70a5d13c0ab9b04a62ed93efc697e724680be4'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _OATH_TASKLINE_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _OATH_LOBBY_RULESET
) | {(_OATH_LOBBY_RULESET, _OATH_TASKLINE_RULESET)}

# Passport's default free advanced track is an explicit additive fact. Older
# role ledgers and materialized DTOs remain valid under the new replay rules.
_PASSPORT_FREE_TRACK_RULESET = 'e2369134b6e0f909ac148a75f5086bbe81fbf7db8b4f0ee3d7f9b6a9a7e98510'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _PASSPORT_FREE_TRACK_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _OATH_TASKLINE_RULESET
) | {(_OATH_TASKLINE_RULESET, _PASSPORT_FREE_TRACK_RULESET)}

# The 91001/91002 role-gift additions retain the existing task and role state
# shape. Accept the immediately prior taskline graph, including every reviewed
# ancestor already admitted by that graph, when loading its settings binding
# and materialized SQLite domains.
_ROLE_GIFT_TASKS_RULESET = '2c6a364ee86204ecc2db25cfaee4a92ae14d7be908d4fe4d4f8e54c6d2fe5c94'
COMPATIBLE_RULESET_EDGES |= frozenset(
    (source, _ROLE_GIFT_TASKS_RULESET) for source, target in COMPATIBLE_RULESET_EDGES
    if target == _PASSPORT_FREE_TRACK_RULESET
) | {(_PASSPORT_FREE_TRACK_RULESET, _ROLE_GIFT_TASKS_RULESET)}


def compatible_ruleset(source,target):
    return (type(source) is str and type(target) is str
            and (source == target or (source,target) in COMPATIBLE_RULESET_EDGES))


def lookup_runtime(history):
    owner = getattr(getattr(history, '_reader', None), '__self__', None)
    value = _RUNTIMES.get(owner)
    return None if value is None else value()


class RewardRows:
    """Indexed committed reward rows plus at most one RPC's candidate tail."""
    def __init__(self,index,count,*,namespace='role.rewards',tail=()):
        if type(count) is not int or count < 0 or namespace != 'role.rewards':
            raise ValueError('reward-rows-invalid')
        self._index = index
        self._count = count
        self.namespace = namespace
        self._tail = list(tail)

    @classmethod
    def from_store(cls,store,count,*,namespace='role.rewards'):
        index = store.index_map(namespace)
        if len(index) != count:
            raise ValueError('reward-rows-count-invalid')
        return cls(index,count,namespace=namespace)

    @property
    def logical_count(self):
        return len(self)

    @property
    def pending(self):
        return deepcopy(self._tail)

    def __len__(self):
        return self._count + len(self._tail)

    def __getitem__(self,key):
        if isinstance(key,slice):
            start,stop,step = key.indices(len(self))
            if stop - start > 128:
                raise ValueError('reward-history-page-too-large')
            return [self[i] for i in range(start,stop,step)]
        index = key + len(self) if key < 0 else key
        if not 0 <= index < len(self):
            raise IndexError('reward row index out of range')
        if index >= self._count:
            return deepcopy(self._tail[index - self._count])
        if self._index is None:
            raise ValueError('reward-rows-not-bound')
        return self._index[index + 1]

    def append(self,value):
        if len(self._tail) >= 128:
            raise ValueError('reward-candidate-too-large')
        self._tail.append(deepcopy(value))

    def __deepcopy__(self,memo):
        result = type(self)(self._index,self._count,namespace=self.namespace)
        memo[id(self)] = result
        result._tail = deepcopy(self._tail,memo)
        return result


def copy_index(value):
    return deepcopy(value) if isinstance(value,(PersistentMapView,PersistentSetView)) else type(value)(value)


def mutation_receipts(rows):
    """Adapt validated extraction provenance to the closed writer contract."""
    if type(rows) is not list:
        raise ValueError('sqlite-receipt-transition-invalid')
    result = []
    for row in rows:
        if (type(row) is not dict or set(row) != {'key','family','input_sha256','source','result','origin'}
                or row['origin'] != 'mutation'):
            raise ValueError('sqlite-receipt-transition-invalid')
        result.append({key:value for key,value in row.items() if key != 'origin'})
    return result


def _field_values(settings):
    return {key:value for key,value in settings.items()
            if key not in {'revision','format_version','binding','role_transactions',
                           'daily_sign_claims','seven_day_sign_claims','monthly_card_claims',
                           'skins','battle_skins'}}


def _small_key(settings):
    histories = []
    for field in ('role_transactions','daily_sign_claims','seven_day_sign_claims','monthly_card_claims'):
        history = settings[field]
        if not isinstance(history,HistoryView):
            raise ValueError('sqlite-history-required')
        histories.append((history.token,history.pending))
    return sha256(canonical([histories,_field_values(settings)])).hexdigest()


class RuntimeCheckpoint:
    strict = True
    def __init__(self,runtime,kind):
        self.runtime,self.kind = runtime,kind
        self._entries = {}
        self._entry = None
        self._request_base = None

    @property
    def prior_time(self):
        return self.runtime.role_state['prior_time']

    @staticmethod
    def _readonly_memo(state):
        from v5_server.business.h07_gear_rpc import ReplayCheckpoint
        from v5_server.business.h07_station_shop import ShopProjector
        memo = ReplayCheckpoint._readonly_memo(state)
        shop = state.get('shop_projector')
        if type(shop) is ShopProjector:
            # apply() and advance() modify a private trial, then replace its shelf.
            # The currency seed is read-only and public rendering copies the shelf.
            for provider in (shop._shop_provider, shop._currency_provider):
                if type(provider) is dict:
                    memo[id(provider)] = provider
        return memo

    @classmethod
    def _copy_memo(cls, state):
        memo = cls._readonly_memo(state)
        for name in ('task_projector', 'projector'):
            rows = getattr(state.get(name), 'tasks', None)
            if type(rows) is not dict or id(rows) in memo:
                continue
            for row in rows.values():
                # A normal task row has only string field names and integer
                # values. Its shallow copy is already a complete private copy.
                # Register it in the same memo so other references stay aliases.
                if (type(row) is dict and id(row) not in memo
                        and all(type(k) is str and type(v) is int for k, v in row.items())):
                    memo[id(row)] = row.copy()
        return memo

    def _committed_settings(self):
        # Maintenance and business previews share the locked request's original
        # fields. The writer still reads and checks the store before committing.
        store = getattr(getattr(self.runtime, 'plan', None), '_settings_store', None)
        token = getattr(store, '_request_token', None)
        if (token is not None and 'baseline' in token and token['owner'] == threading.get_ident()
                and not token['committed'] and token['commit_id'] == self.runtime.store.commit_id):
            return token['baseline']
        return self.runtime.store.snapshot()

    def restore(self,context,ledger,now,*,read_only=False,private_candidate=False,skip_completed=False):
        if not isinstance(ledger,HistoryView):
            raise ValueError('sqlite-history-required')
        committed = self._committed_settings()
        settings = dict(committed,**context.get('settings',{}))
        settings['role_transactions'] = ledger
        from v5_server.business.h08_weekly_mode_rules import period_bounds
        periods = (period_bounds('dream',now)[0],period_bounds('mythic',now)[0])
        context['_sqlite_periods'] = periods
        key = (_small_key(settings),periods)
        entry = self._entries.get(key)
        owned = False
        if entry is None:
            # The preflight and commit project the same durable prefix. Only GM
            # mail affects its catalog before pending role events are applied.
            plan = getattr(self.runtime, 'plan', None)
            token = getattr(getattr(plan, '_settings_store', None), '_request_token', None)
            cacheable = (token is not None and token['owner'] == threading.get_ident()
                         and getattr(self.runtime, '_actual_login_candidate', None) is None
                         and ledger.head == committed['role_transactions'].head
                         and all(type(row) is dict and row.get('kind') != 'gm_mail' for row in ledger.pending))
            base_key = None
            if cacheable:
                base_key = (_small_key(dict(settings, role_transactions=committed['role_transactions'])), now)
            if (base_key is not None and self._request_base is not None
                    and self._request_base[0] is token and self._request_base[1] == base_key):
                state = self._request_base[2]
            else:
                state = self.runtime.base_state(self.kind,settings,now)
                owned = private_candidate and bool(ledger.pending)
                if base_key is not None and not owned:
                    self._request_base = (token, base_key, state)
            count = ledger.head.count
            entry = (state,count,{}, {})
            if not owned:
                self._entries[key] = entry
        state,count,indexes,proofs = entry
        if self.kind == 'role':
            # Each preview branch owns its uncommitted index/proof overlays.
            # A failed or abandoned branch must never affect another request.
            self.runtime._candidate_indexes = deepcopy(indexes)
            self.runtime.event_proofs = deepcopy(proofs)
        if ledger.head.commit_id != self.runtime.store.commit_id or count > len(ledger):
            raise ValueError('sqlite-checkpoint-lineage-invalid')
        if state.get('prior_time',0) > now:
            raise ValueError('sqlite-checkpoint-future')
        self._entry = (key,None,None,state,None)
        # A preview already reduced this exact pending tail. The commit-only
        # caller consumes _entry and has no use for a second writable graph.
        if skip_completed and ledger.pending and count == len(ledger):
            return None, count
        return (state if owned or read_only else copy_replay_value(state,self._copy_memo(state))),count

    def remember(self,context,ledger,state,*,take_ownership=False):
        settings = dict(self._committed_settings(),**context.get('settings',{}))
        settings['role_transactions'] = ledger
        periods = context.get('_sqlite_periods')
        if periods is None and self._entry is not None and self._entry[0][0] == _small_key(settings):
            periods = self._entry[0][1]
        if type(periods) is not tuple or len(periods) != 2:
            raise ValueError('sqlite-checkpoint-period-context-missing')
        key = (_small_key(settings),periods)
        memo = self._readonly_memo(state) if take_ownership else self._copy_memo(state)
        if take_ownership:
            # The commit-only reducer drops its private candidate immediately.
            memo[id(state)] = state
        frozen,indexes,proofs = deepcopy((state,
            self.runtime._candidate_indexes if self.kind == 'role' else {},
            self.runtime.event_proofs if self.kind == 'role' else {}),memo)
        self._entries[key] = (frozen,len(ledger),indexes,proofs)
        self._entry = (key,None,None,frozen,None)
        while len(self._entries) > 4:
            self._entries.pop(next(iter(self._entries)))

    def clear(self):
        self._entries.clear()
        self._entry = None
        self._request_base = None

    def mark_role_preview(self, settings, now):
        """Keep the validated, pre-clock ledger boundary for this request's writer."""
        token = getattr(self.runtime.plan._settings_store, '_request_token', None)
        if token is None or token['owner'] != threading.get_ident() or self._entry is None:
            return
        key = self._entry[0]
        entry = self._entries.get(key)
        ledger = settings['role_transactions']
        if (entry is not None and ledger.pending and entry[1] == len(ledger)
                and entry[0] is self._entry[3] and key[0] == _small_key(settings)):
            token['role_preview'] = (now, key, entry)

    def reuse_role_preview(self, settings, now):
        token = getattr(self.runtime.plan._settings_store, '_request_token', None)
        if token is None or token['owner'] != threading.get_ident() or 'role_preview' not in token:
            return False
        observed, key, entry = token['role_preview']
        if (now != observed or self._entries.get(key) is not entry
                or settings['role_transactions'].head.commit_id != self.runtime.store.commit_id
                or key[0] != _small_key(settings)):
            return False
        state, _, indexes, proofs = entry
        self.runtime._candidate_indexes = deepcopy(indexes)
        self.runtime.event_proofs = deepcopy(proofs)
        self._entry = (key, None, None, state, None)
        return True


class SQLiteRuntimeState:
    def projection_time(self, now):
        """Bound read views by persisted watermarks without creating events."""
        from datetime import datetime, time
        from v5_server.business.h07_task_rewards import UTC8, DAILY_REFRESH_HOUR, WEEKLY_REFRESH_HOUR
        if type(now) is not int or not 1 <= now <= 0xffffffff:
            raise ValueError('sqlite-projection-time-invalid')
        lower = max(self.role_state.get('prior_time', 0),
                    self.plan._claim_day_start(self.plan._daily_sign_seed_day))
        from v5_server.business.h07_account_snapshot import configured_fresh_policy
        if configured_fresh_policy(self.plan._seed) is not None:
            home = next((row['values'] for row in self.plan._seed['records']
                         if row['command'] == 58001), {})
            created = home.get('last_fatigue_update_time') if type(home) is dict else None
            if type(created) is not int or not 1 <= created <= 0xffffffff:
                raise ValueError('sqlite-projection-seed-clock-invalid')
            lower = max(lower, created)
        for projector in (self.role_state.get('task_projector'), self.task_state.get('projector')):
            if projector is None:
                continue
            lower = max(lower, getattr(projector, 'anchor', None) or 0)
            for field, hour in (('current_epoch', DAILY_REFRESH_HOUR),
                                ('current_week_epoch', WEEKLY_REFRESH_HOUR)):
                day = getattr(projector, field, None)
                if day is not None:
                    lower = max(lower, int(datetime.combine(day, time(hour=hour), tzinfo=UTC8).timestamp()))
        from v5_server.business import h08_weekly_mode_rules as weekly
        from v5_server.business.h07_gear_rpc import projector_key
        weekly_projector = self.role_state.get('gear_projectors', {}).get(projector_key(weekly))
        for watermark in getattr(weekly_projector, '_period_state', {}).values():
            if type(watermark) is not int or not 1 <= watermark <= 0xffffffff:
                raise ValueError('sqlite-projection-watermark-invalid')
            lower = max(lower, watermark)
        if not 0 <= lower <= 0xffffffff:
            raise ValueError('sqlite-projection-watermark-invalid')
        return max(now, lower)

    def __init__(self,plan,store):
        from v5_server.business.h09_state_codec import StateCodec, compatible_schema_context
        from v5_server.business.h09_state_parts import StateParts
        from v5_server.business.h07_role_transactions import RULES_SHA256
        self.plan,self.store = plan,store
        externals = {'protocol_codec':plan._codec}
        externals.update({f'seed:{i}:{row["command"]}':row['values']
                         for i,row in enumerate(plan._seed['records'])})
        self.codec = StateCodec(externals=externals,store=store)
        header = store.initial_checkpoint_header()
        if header is None or not compatible_schema_context(header['context_sha256']):
            raise ValueError('sqlite-initial-checkpoint-missing-or-incompatible')
        self.parts = StateParts(self.codec)
        self.rules = RULES_SHA256
        self._active_settings = None
        self.event_proofs = {}
        self._candidate_indexes = {}
        self._actual_login_candidate = None
        self._actual_login_candidate_owner = None
        self.role_checkpoint = RuntimeCheckpoint(self,'role')
        self.task_checkpoint = RuntimeCheckpoint(self,'task')
        self.reload()
        _RUNTIMES[store] = ref(self)

    def reload(self):
        from v5_server.business.h09_state_codec import compatible_schema_context
        from v5_server.business.h09_confirmed_effects import _DomainDocumentCache
        self._legacy_upgrade_parts = None
        states = {}
        self.domain_payloads = {}
        self.domain_document_cache = _DomainDocumentCache()
        for domain in ('runtime-state','claims','fields'):
            saved = self.store.load_domain(domain,require_current=True)
            if (saved is None or saved['version'] != 1 or not compatible_ruleset(saved['ruleset_id'],self.rules)
                    or not compatible_schema_context(saved['context_sha256'])
                    or saved['frontier'] != {key:head.count for key,head in self.store.heads.items()}):
                raise ValueError('sqlite-domain-manifest-incompatible')
            states[domain] = saved['payload'] if domain == 'runtime-state' else json.loads(saved['payload'])
            self.domain_payloads[domain] = saved['payload']
        self.parts_hashes = {}
        def load_part(name):
            saved = self.store.load_domain('state:' + name)
            if (saved is None or saved['version'] != 1 or not compatible_ruleset(saved['ruleset_id'],self.rules)
                    or not compatible_schema_context(saved['context_sha256'])):
                raise ValueError('sqlite-state-part-incompatible')
            self.parts_hashes[name] = sha256(saved['payload']).hexdigest()
            self.domain_payloads['state:' + name] = saved['payload']
            return saved['payload']
        self.role_state,self.task_state = self.parts.decode(states['runtime-state'],load_part)
        self._needs_state_reencode = self._normalize_projector_keys()
        self._needs_state_reencode |= bind_battle_indexes(self.role_state,self.store)
        navigation = self.store.load_domain('navigation')
        if navigation is None:
            # Pre-activation candidates stored this immutable catalog inside
            # the mail projector. Production imports also store it explicitly,
            # including accounts which have never claimed a mail attachment.
            mail = self.role_state.get('mail_projector')
            if mail is None:
                raise ValueError('sqlite-navigation-state-missing')
            self.navigation_catalog = mail._catalog
        else:
            if (navigation['version'] != 1 or not compatible_ruleset(navigation['ruleset_id'],self.rules)
                    or not compatible_schema_context(navigation['context_sha256'])):
                raise ValueError('sqlite-navigation-state-incompatible')
            self.navigation_catalog = self.codec.decode(navigation['payload'],validate_root=False)
            self.domain_payloads['navigation'] = navigation['payload']
        from .h09_birthday_mail import restore_legacy_templates
        self.navigation_catalog = restore_legacy_templates(self.navigation_catalog, self.store)
        metadata = self.store.load_domain('metadata',require_current=True)
        if metadata is None:
            raise ValueError('sqlite-metadata-state-missing')
        self.domain_payloads['metadata'] = metadata['payload']
        self.manifest_hash = sha256(states['runtime-state']).hexdigest()
        self.manifest_payload = states['runtime-state']
        self.claims,self.fields = states['claims'],states['fields']
        self._bind_borrowed_trees(warm=True)
        self._reload_actual_login()
        self._engraving_index_ready = 'engraving-equipment-v1' in self.store.index_set('capability-upgrades')
        self._engraving_index_checked = self._engraving_index_ready
        self.legacy_engraving_ids = set()
        self.role_checkpoint.clear()
        self.task_checkpoint.clear()

    def _seed_actual_login_provider(self):
        return next((row['values'] for row in self.plan._seed['records']
                     if row['command'] == 17027), None)

    def _reload_actual_login(self):
        from v5_server.business import h09_actual_login as actual
        from v5_server.business.h09_state_codec import compatible_schema_context
        head = self.store.heads.get('login')
        if head is None:
            raise ValueError('sqlite-actual-login-head-missing')
        saved = self.store.load_domain('actual-login')
        if saved is None:
            if head.count:
                raise ValueError('sqlite-actual-login-domain-missing')
            self.actual_login_state = actual.initialize(
                self._seed_actual_login_provider(),
                self.plan._claim_day_start(self.plan._daily_sign_seed_day),
                self.plan._seed['format_version'] == 6)
            return
        if (saved['version'] != 1 or saved['ruleset_id'] != actual.RULES_SHA256
                or not compatible_schema_context(saved['context_sha256'])
                or type(saved['frontier']) is not dict
                or set(saved['frontier']) != set(self.store.heads)
                or any(type(value) is not int or not 0 <= value <= self.store.heads[key].count
                       for key,value in saved['frontier'].items())
                or saved['frontier'].get('login') != head.count):
            raise ValueError('sqlite-actual-login-domain-incompatible')
        decoded = parse(saved['payload'])
        if canonical(decoded) != saved['payload']:
            raise ValueError('sqlite-actual-login-domain-invalid')
        state = actual.validate(decoded)
        if head.count:
            row = next(self.store.read_history(head,head.count - 1,1))
            keys = {'kind','timestamp','logical_day','before','after','version'}
            if (type(row) is not dict or set(row) != keys or row['kind'] != 'actual_login'
                    or actual.logical_day(row['timestamp']) != row['logical_day']
                    or row['logical_day'] != state['last_observed_day']
                    or type(row['before']) is not int or type(row['after']) is not int
                    or row['before'] < 0 or row['after'] - row['before'] not in (0,1)
                    or row['after'] != state['login_days']
                    or type(row['version']) is not int or row['version'] != state['business_version']):
                raise ValueError('sqlite-actual-login-fact-invalid')
            key = canonical(actual.receipt_key(row['logical_day'])).decode('ascii')
            receipt = self.store.receipt(key)
            # Bind the receipt to the precise committed login fact.
            source = self.store.receipt_provenance(key)
            fact = {key:row[key] for key in ('logical_day','before','after','version')}
            if (source != {'origin':'mutation','source':('login',head.count)}
                    or receipt is None or receipt['family'] != 'actual_login'
                    or receipt['input_sha256'] != sha256(canonical(row)).hexdigest()
                    or canonical(receipt['result']) != canonical(fact)):
                raise ValueError('sqlite-actual-login-receipt-invalid')
        elif state['last_observed_day'] is not None:
            raise ValueError('sqlite-actual-login-fact-missing')
        self.actual_login_state = state
        self.domain_payloads['actual-login'] = saved['payload']

    def actual_login_provider(self,provider=None):
        from v5_server.business.h09_actual_login import overlay
        if provider is None:
            projector = self.role_state.get('gear_projectors',{}).get(17027)
            provider = getattr(projector,'_provider',None) if projector is not None else None
            if provider is None:
                provider = self._seed_actual_login_provider()
        state = (self._actual_login_candidate if self._actual_login_candidate is not None
                 and getattr(self,'_actual_login_candidate_owner',None) == threading.get_ident()
                 else self.actual_login_state)
        return overlay(state,provider)

    def activate(self,settings):
        self._active_settings = settings

    def observe_transition(self,position,transaction,before,after,values):
        from .h09_newbie_v3_events import MODE_COUNTER_KINDS
        relative = position - self.store.heads['role'].count
        self.event_proofs[('role',relative)] = {
            'before_projector':before,'after_projector':after,'values':values}
        if (transaction.get('kind', '').startswith('warchess_')
                or transaction.get('kind') in ('core_normal_v1', 'core_challenge_v1')
                or transaction.get('kind') in MODE_COUNTER_KINDS
                or transaction.get('kind') in ('polyhedron_v1', 'pinball_v1', 'vehicle_ball_v1', 'summer_pub_v1', 'summer_board_v1', 'autochess_pve_v1', 'quanzhou_v1', 'kadas_race_v1', 'rogue_card_v1', 'rogueteam_v1', 'ash_v1', 'skuld_v1', 'osiris_v1', 'hodur_v1', 'tower_v1', 'teaching_clear_v1', 'newbie_v3', 'canteen_human_claim', 'canteen_human_settlement',
                                                'canteen_business_claim', 'canteen_single_meal', 'canteen_group_meal', 'canteen_task_claim', 'rhythm_game_settlement', 'skin_limited_draw', 'oath_limited_draw')):
            self.event_proofs[('role',relative)]['transaction'] = deepcopy(transaction)

    def bind_projector(self,module,projector):
        if module.__name__.rsplit('.',1)[-1] == 'h08_draw_queries':
            if not hasattr(projector, '_draw_history'):
                projector._draw_history = {}
            from v5_server.business.h07_gear_rpc import projector_key
            self._bind_index('role.gear.' + str(projector_key(module)), projector,
                             '_draw_history', 'map', 'draw-history')
        if module.__name__.rsplit('.',1)[-1] == 'h08_accumulate_sign':
            projector._provider = self.actual_login_provider(getattr(projector,'_provider',None))
        domains = {'h08_story_replay':'story','h08_equip_battles':'equipment',
                   'h08_resource_battles':'resource','h08_joint_rotation':'joint',
                   'h08_seizure_rewards':'seizure_score'}
        domain = domains.get(module.__name__.rsplit('.',1)[-1])
        from v5_server.business.h07_gear_rpc import projector_key
        path = 'role.gear.' + str(projector_key(module))
        for field,kind in (('_settled_battles','map'),('_reserved_ids','set'),('_claimed','set'),('_deleted','set')):
            value = getattr(projector,field,None)
            if value is None:
                continue
            canonical = 'settled-battles:' + domain if field == '_settled_battles' and domain else None
            self._bind_index(path,projector,field,kind,canonical)

    def _bind_index(self,path,projector,field,kind,namespace=None):
        value = getattr(projector,field,None)
        if not isinstance(value,(PersistentMapView,PersistentSetView)) and type(value) is not (dict if kind == 'map' else set):
            return
        namespace = namespace or (value.namespace if isinstance(value,(PersistentMapView,PersistentSetView))
                                  else state_index_namespace(path,projector,field))
        if namespace in self._candidate_indexes:
            view = self._candidate_indexes[namespace]
        elif isinstance(value,(PersistentMapView,PersistentSetView)) and value.namespace == namespace:
            view = value
        else:
            view = self.store.index_map(namespace) if kind == 'map' else self.store.index_set(namespace)
            if type(value) is dict:
                for key,item in value.items():
                    view[key] = item
            elif type(value) is set:
                view.update(value)
        setattr(projector,field,view)
        self._candidate_indexes[namespace] = view

    def accept_projector(self,module,projector):
        for field in ('_settled_battles','_reserved_ids','_claimed','_deleted','_draw_history'):
            view = getattr(projector,field,None)
            if isinstance(view,(PersistentMapView,PersistentSetView)):
                self._candidate_indexes[view.namespace] = view

    def base_state(self,kind,settings,now):
        source = self.role_state if kind == 'role' else self.task_state
        memo = RuntimeCheckpoint._copy_memo(source)
        if kind == 'role' and not self._needs_state_reencode:
            self.parts.memoize_role_copies(source, self.parts_hashes, memo)
        state = copy_replay_value(source,memo)
        if kind == 'role':
            _summary,gains = self.claim_summary(settings,self.plan._logical_daily_sign_day(now))
            for item_id,amount in gains:
                provider,balance = self.plan._sign_reward_balance(
                    state['balances'],state['sources'],item_id,amount,'sqlite-sign-balance-invalid')
                state['balances'][item_id],state['sources'][item_id] = balance,provider
            self._own_with_fields(state['own'], settings, detached=True)
            if state.get('mail_projector') is not None:
                state['mail_projector']._catalog = self.catalog_for(settings)
        self._apply_observed_login_tasks(state,now)
        if kind == 'role':
            self._apply_newbie_activation(state)
            if (self._actual_login_candidate is not None
                    and self._actual_login_candidate_owner == threading.get_ident()):
                # This detached preview belongs to the current authenticated
                # login. Its matching adoption is persisted by prepare_login.
                self._prepare_modern_newbie_login(state, {'projector': None}, now)
            self._apply_weekly_periods(state,now)
        return state

    def newbie_activation_anchor(self, now):
        """Use the persisted anchor, or this thread's authenticated candidate."""
        from .h09_actual_login import logical_day
        anchors = {getattr(owner, 'anchor', None) for owner in (
            self.role_state.get('task_projector'), self.task_state.get('projector'))}
        anchors.discard(None)
        if len(anchors) > 1 or any(type(value) is not int or not 0 < value <= 0xffffffff for value in anchors):
            raise ValueError('newbie-activation-anchor-inconsistent')
        if anchors:
            return next(iter(anchors))
        candidate = self._actual_login_candidate
        if (candidate is not None and getattr(self, '_actual_login_candidate_owner', None) == threading.get_ident()
                and candidate['last_observed_day'] == logical_day(now)):
            return now
        return None

    def _apply_newbie_activation(self, role):
        """Derive legacy59001 activation from the durable actual-login anchor."""
        from .h07_account_snapshot import FRESH_POLICY_V10, configured_fresh_policy
        from .h07_gear_rpc import _GrantedProvider, replay_provider_values
        from .h08_newbie_level_rewards import REPLAY_KEY as level_key
        from .h09_newbie_lifecycle import activation_overlay
        if configured_fresh_policy(self.plan._seed) is not FRESH_POLICY_V10:
            return False
        task = role.get('task_projector')
        anchor = getattr(task, 'anchor', None)
        if anchor is None:
            return False
        raw = next((row['values'] for row in self.plan._seed['records'] if row['command'] == 59001), None)
        if raw is None:
            return False
        projectors = role['gear_projectors']
        # Only the actual legacy59001 owner and its field owner participate;
        # no unrelated provider, wallet or history is rendered here.
        selected = {key: projectors[key] for key in (59001, level_key) if key in projectors}
        values = replay_provider_values({59001: raw}, selected)
        current = values[59001]
        projected = activation_overlay(current, anchor, fresh=True)
        if projected == current:
            return False
        projectors[59001] = _GrantedProvider(59001, projected)
        return True

    def _prepare_modern_newbie_login(self, role, task, now):
        """Authenticated adoption only; ordinary base-state reads cannot activate."""
        from .h07_account_snapshot import configured_fresh_policy, MODERN_FRESH_POLICIES
        from . import h09_newbie_v3_projector as mode
        from .h09_newbie_v3_adapter import context_for_owner
        raw = next((row['values'] for row in self.plan._seed['records'] if row['command'] == 59011), None)
        if type(raw) is not dict or type(raw.get('version_id')) is not int or raw['version_id'] != 3:
            return False
        if role.get('task_projector') is None:
            # A pristine generated save has no role transactions yet. Reuse the
            # already validated published task boundary rather than replaying
            # the seed or fabricating task progress during authentication.
            source = task.get('projector') or self.task_state.get('projector')
            if source is None:
                raise ValueError('newbie-v3-task-owner-missing')
            role['task_projector'] = deepcopy(source)
            self._apply_observed_login_tasks(role, now)
        owners = (role.get('task_projector'), task.get('projector'))
        for owner in owners:
            if owner is not None:
                owner._growth_values = dict(owner._growth_values)
                owner._growth_values[-74] = {'save_id': self.store.save_id}
        owner = owners[0]
        if owner is None:
            raise ValueError('newbie-v3-task-owner-missing')
        existing = role['gear_projectors'].get(mode.REPLAY_KEY)
        if existing is not None:
            if type(existing) is not mode.Projector:
                raise ValueError('newbie-v3-projector-invalid')
            existing.validate_current()
            if existing._state is not None:
                for task_owner in owners:
                    if task_owner is not None and mode.REPLAY_KEY not in task_owner._gear_projectors:
                        if existing._effects.get('action') != 'activate':
                            raise ValueError('newbie-v3-published-current-state-missing')
                        task_owner.adopt_modern_newbie(existing, role['own'],
                            existing._state['last_time'], task_owner.user_level)
                # Only an authenticated adoption may close a fully claimed
                # imported activity. Ordinary reads never retime current state.
                if (self._actual_login_candidate is not None and
                        self._actual_login_candidate_owner == threading.get_ident()):
                    from .h09_newbie_v3_adapter import complete_authenticated_role
                    return complete_authenticated_role(self, role, task, now)
                return False
        if configured_fresh_policy(self.plan._seed) not in MODERN_FRESH_POLICIES:
            return False
        cleared = any(type(row) is dict and row.get('id') == 1030007
                      and type(row.get('clear_times')) is int and row['clear_times'] > 0
                      for record in self.plan._seed['records'] if record['command'] == 24009
                      for row in record['values'].get('user_chapter_list', []))
        # Only the immutable, validated skip-prologue baseline can use login
        # adoption. Ordinary play activates at its accepted clear transition.
        if not cleared:
            return False
        anchor = getattr(owner, 'anchor', None)
        if type(anchor) is not int or not 0 < anchor <= now:
            raise ValueError('newbie-v3-activation-anchor-missing')
        values = {row['command']: row['values'] for row in self.plan._seed['records']}
        values[-72] = {'version': 1, 'fresh': True}
        values[-74] = {'save_id': self.store.save_id}
        values[-73] = context_for_owner(self, owner, activation_stage=1030007, receipts=False)
        projected = mode.Projector(values) if existing is None else deepcopy(existing)
        tx = mode.make_intent(projected, 'activate', {'stage_id': 1030007}, anchor,
                              role['own'], values, role['balances'], role['sources'])
        if projected.apply(tx, role['own'], values, role['balances'], role['sources']):
            raise ValueError('newbie-v3-activation-unexpected-reward')
        role['gear_projectors'][mode.REPLAY_KEY] = projected
        for task_owner in owners:
            if task_owner is not None:
                task_owner.adopt_modern_newbie(projected, role['own'], anchor,
                                               values[-73]['user_level'])
        return True

    def _apply_weekly_periods(self,role,now):
        from v5_server.business import h08_weekly_mode_rules as weekly
        from v5_server.business.h07_gear_rpc import (
            replay_provider_values,projector_key,accept_provider_updates)
        records = getattr(self.plan, '_provider_records', self.plan._seed['records'])
        commands = {weekly.PROVIDER_COMMAND, *weekly.EXTRA_PROVIDER_COMMANDS, *weekly.DEPENDENCY_PROVIDER_COMMANDS}
        values = {row['command']: row['values'] for row in records if row['command'] in commands}
        owners = {key: owner for key, owner in role['gear_projectors'].items()
                  if getattr(owner, 'PROVIDER_COMMAND', key) in commands}
        values = replay_provider_values(values, owners)
        if 45201 not in values:
            values[45201] = {'mode':0, 'next_refresh_time':weekly.period_bounds('dream', now)[1],
                            'difficulty_list':list(weekly.DIFFICULTY_LIST)}
        if not any(command in values for command in (44019,44023,45201)):
            return []
        key = projector_key(weekly)
        projector = role['gear_projectors'].get(key)
        if not isinstance(projector,weekly.Projector):
            projector = weekly.Projector(values)
            if 45101 in values:
                projector._provider = weekly.validate_mode_provider(values[45101])
                if projector._provider['advance_id'] == 101:
                    projector._paid_points_101 = set(projector._provider['receive_point_list'])
                else:
                    projector._paid_points = set(projector._provider['receive_point_list'])
            role['gear_projectors'][key] = projector
        previous = getattr(projector, '_period_state', {}).get('dream')
        current = weekly.period_bounds('dream', now)[0]
        legacy_dream_period = None
        if previous is None and self.plan._seed['format_version'] != 6:
            deadline = next((row['values'].get('next_refresh_time') for row in self.plan._seed['records']
                             if row['command'] == 45201), None)
            legacy_dream_period = weekly.inherited_dream_period(deadline, self.role_state['prior_time'])
            if legacy_dream_period is not None and legacy_dream_period < current:
                previous = legacy_dream_period
        has_101 = ((type(projector._provider) is dict and projector._provider.get('advance_id') == 101)
                   or 101 in getattr(projector, '_advance_states', {}))
        roster, hold = None, False
        normal_rosters, hold_normal = None, False
        normal = getattr(projector, '_dream_normal_state', None)
        if normal is not None and current > normal['period_id']:
            token = getattr(self.plan._settings_store, '_request_token', None)
            if type(token) is not dict or token.get('owner') != threading.get_ident():
                hold_normal = True
            else:
                cache = token.setdefault('dream_normal_rosters', {})
                if current not in cache:
                    cache[current] = weekly.prepare_dream_normal_rosters(current)
                normal_rosters = cache[current]
        if has_101 and previous is not None and current > previous:
            token = getattr(self.plan._settings_store, '_request_token', None)
            if type(token) is not dict or token.get('owner') != threading.get_ident():
                hold = True
            else:
                cache = token.setdefault('weekly_rosters', {})
                if current not in cache:
                    from random import Random
                    cache[current] = Random(current * 10007 + 45101).sample(sorted(weekly.ALL_BOSS_RULES), 3)
                roster = cache[current]
        transitions = projector.advance_periods(now,values,roster_101=roster,hold_101=hold,
                                               normal_rosters=normal_rosters,hold_normal=hold_normal,
                                               legacy_dream_period=legacy_dream_period)
        accept_provider_updates(weekly,projector,role['gear_projectors'])
        projector._provider_updates = {}
        return transitions

    def _apply_observed_login_tasks(self,state,now):
        """Derive login task progress from the authenticated day, never elapsed days.

        The login fact is the durable producer. This also supplies the candidate
        initialization frames before that fact and the task DTOs commit together.
        Existing claimed flags remain authoritative.
        """
        from v5_server.business.h09_actual_login import logical_day
        observed = (self._actual_login_candidate if self._actual_login_candidate is not None
                    and getattr(self,'_actual_login_candidate_owner',None) == threading.get_ident()
                    else self.actual_login_state)
        if observed['last_observed_day'] != logical_day(now):
            return False
        changed = False
        for name in ('task_projector','projector'):
            projector = state.get(name)
            if projector is None or not any(ident in projector.tasks for ident in (6001,71001)):
                continue
            if projector.anchor is None:
                from v5_server.business.h07_account_snapshot import configured_fresh_policy
                from v5_server.business.h07_task_rewards import _daily_epoch, _weekly_epoch
                if configured_fresh_policy(self.plan._seed) is not None:
                    projector.anchor = now
                    projector.current_epoch = _daily_epoch(now)
                    projector.current_week_epoch = _weekly_epoch(now)
                    changed = True
            # The same day/week transition as ordinary task events; no inventory,
            # claim, experience, or missing task rows are produced here.
            projector.advance(now)
            for ident in (6001,71001):
                row = projector.tasks.get(ident)
                if row is not None and row['progress'] == 0:
                    row['progress'] = 1
                    changed = True
        return changed

    def _check_modern_newbie_tasks(self, role, task, *, required=False):
        from .h07_role_transactions import _newbie_task_rows
        role_owner, published_owner = role.get('task_projector'), task.get('projector')
        left = _newbie_task_rows(role_owner) if role_owner is not None else []
        right = _newbie_task_rows(published_owner) if published_owner is not None else []
        if left != right or (required and (role_owner is None or published_owner is None)):
            raise ValueError('newbie-v3-published-task-owner-mismatch')
        return role_owner, published_owner

    def prepare_login(self,settings,now,prepared=None):
        """Persist authenticated task DTOs with the single login fact/effect."""
        if prepared is None:
            prepared = self._prepare_fields(settings)
        candidate = self._actual_login_candidate
        if candidate is not None and self.actual_login_state.get('last_observed_day') != candidate.get('last_observed_day'):
            self._apply_oath_observations(prepared, settings, now, login_day=candidate['last_observed_day'])
        # Some old accounts have no supported login tasks. Do not create tasks
        # or rewrite their other domains as a side effect of upgrading runtime.
        projectors = (prepared['role'].get('task_projector'),prepared['task'].get('projector'))
        has_login_tasks = any(p is not None and any(ident in p.tasks for ident in (6001,71001))
                              for p in projectors)
        has_periods = any(row['command'] in (44019,44023,45201) for row in self.plan._seed['records']) or bool(
            prepared['role']['gear_projectors'].get(45101))
        has_modern_newbie = any(row['command'] == 59011 and row['values'].get('version_id') == 3
                               for row in self.plan._seed['records'])
        if not has_login_tasks and not has_periods and not has_modern_newbie:
            return prepared
        role = copy_replay_value(prepared['role'],RuntimeCheckpoint._copy_memo(prepared['role']))
        task = copy_replay_value(prepared['task'],RuntimeCheckpoint._copy_memo(prepared['task']))
        self._apply_observed_login_tasks(role,now)
        self._apply_observed_login_tasks(task,now)
        self._apply_newbie_activation(role)
        self._prepare_modern_newbie_login(role, task, now)
        if has_modern_newbie:
            self._check_modern_newbie_tasks(role, task)
        self._apply_weekly_periods(role,now)
        return self._reencode_roots(prepared,role,task)

    def attach_period_facts(self,prepared,appended,now):
        """Keep adoption/rollover watermarks and permanent receipts atomic."""
        from v5_server.business import h08_weekly_mode_rules as weekly
        key = weekly.PROVIDER_COMMAND
        before_projector = self.role_state['gear_projectors'].get(key)
        after_projector = prepared['role']['gear_projectors'].get(key)
        before = getattr(before_projector,'_period_state',{})
        after = getattr(after_projector,'_period_state',{})
        for family,start in sorted(after.items()):
            if before.get(family) == start:
                continue
            if family not in ('dream','mythic') or (family in before and start < before[family]):
                raise ValueError('sqlite-period-watermark-invalid')
            row = {'kind':'weekly_period_transition','timestamp':now,'family':family,
                   'previous_period':before.get(family),'period_id':start,'adopted':family not in before}
            token = getattr(self.plan._settings_store, '_request_token', None)
            roster = token.get('weekly_rosters', {}).get(start) if type(token) is dict and family == 'dream' else None
            if roster is not None:
                row.update(kind='weekly_period_v2', roster_101=list(roster), policy='period-roster-v1')
            normal_rosters = (token.get('dream_normal_rosters', {}).get(start)
                              if type(token) is dict and family == 'dream' else None)
            if normal_rosters is not None:
                row.update(kind='weekly_period_v3', normal_rosters=deepcopy(normal_rosters),
                           policy='dream-rosters-v2')
            rows = appended.setdefault('settings',[])
            rows.append(row)
            prepared['receipts'].append({
                'key':canonical(['weekly_period',family,start]).decode('ascii'),
                'family':'weekly_period','input_sha256':sha256(canonical(row)).hexdigest(),
                'source':('settings',len(rows)),'result':row})

    def _own_with_fields(self, own, settings, *, detached=False):
        """Apply changed account fields to a private owner, or reuse the current one."""
        previous = self.fields
        if (all(previous.get(key, {}) == settings.get(key, {}) for key in (
                'archive_text_reads', 'favorite_overrides', 'trust_unlocks', 'relation_unlocks'))
                and previous.get('story_completions', []) == settings.get('story_completions', [])):
            return own
        if not detached:
            own = deepcopy(own)
        archives = {row['archive_id']:row for row in own.get('archives',[])}
        for ident,slots in settings.get('archive_text_reads',{}).items():
            added = set(slots) - set(previous.get('archive_text_reads',{}).get(ident,[]))
            if added and int(ident) in archives:
                row = archives[int(ident)]
                row['text_list'] = sorted(set(row.get('text_list',[])) | added)
        if settings.get('favorite_overrides',{}) != previous.get('favorite_overrides',{}):
            favorites = set(self.plan._initial_favorites)
            for ident,enabled in settings.get('favorite_overrides',{}).items():
                favorites.add(int(ident)) if enabled else favorites.discard(int(ident))
            own['favorites'] = sorted(favorites)
        heroes = {row['hero_base_info']['id']:row for row in own.get('hero_info_list',[])}
        for ident,mood in settings.get('trust_unlocks',{}).items():
            if ident in previous.get('trust_unlocks',{}):
                continue
            hero = heroes.get(int(ident))
            if hero is None or hero.get('trust',{}).get('level',0) != 0:
                raise ValueError('sqlite-trust-unlock-invalid')
            trust = hero.setdefault('trust',{})
            trust.update(level=1,exp=0,mood=mood)
        catalog = self.plan._progression_catalog
        for ident,groups in settings.get('relation_unlocks',{}).items():
            added = set(groups) - set(previous.get('relation_unlocks',{}).get(ident,[]))
            if not added:
                continue
            row = catalog._relation_index.get(int(ident))
            if row is None or row['hero_id'] not in heroes:
                raise ValueError('sqlite-relation-unlock-invalid')
            tiers = heroes[row['hero_id']].setdefault('trust',{}).setdefault('relation',{}).setdefault('tier_list',[])
            tier = next((x for x in tiers if x['tier'] == row['tier']),None)
            if tier is None:
                tier = {'tier':row['tier'],'upgrade_complete_list':[]}
                tiers.append(tier)
            tier['upgrade_complete_list'] = sorted(set(tier.get('upgrade_complete_list',[])) | added)
        for ident in set(settings.get('story_completions',[])) - set(previous.get('story_completions',[])):
            story = catalog._story_index.get(ident)
            if story is not None and 'super_index' not in story and story['archive_id'] in archives:
                archive = archives[story['archive_id']]
                archive['video_list'] = sorted(set(archive.get('video_list',[])) | {ident})
        return own

    def claim_summary(self,settings,logical_day):
        from v5_server.business.h07_continuous_rewards import (
            SEVEN_DAY_ACTIVITY_ID,MONTHLY_CARD_REWARD,reward_for_cumulative_sign)
        from v5_server.business.h07_daily_sign_rewards import reward_for
        result = deepcopy(self.claims)
        gains = []
        for stream,field in (('daily','daily_sign_claims'),('seven','seven_day_sign_claims'),('monthly','monthly_card_claims')):
            for claim in settings[field].pending:
                day = date.fromisoformat(claim['day'])
                if (self.plan._claim_before_seed(day) or day > logical_day
                        or claim['day'] <= result.get(stream + '_latest','')):
                    raise ValueError('sqlite-sign-day-invalid')
                if stream == 'daily':
                    month = claim['day'][:7]
                    ordinal = result['daily_month_counts'].get(month,0) + 1
                    expected = reward_for(day.month,ordinal)
                    result['daily_month_counts'] = {month:ordinal}
                elif stream == 'seven':
                    if claim.get('activity_id') != SEVEN_DAY_ACTIVITY_ID:
                        raise ValueError('sqlite-seven-activity-invalid')
                    expected = reward_for_cumulative_sign(SEVEN_DAY_ACTIVITY_ID,result['seven_count'] + 1)
                    result['seven_count'] += 1
                    result['seven_last'] = self.plan._claim_day_start(day)
                else:
                    from .h08_recharge_rewards import local_month_card
                    seed = local_month_card(self.plan)
                    before_eligible = (day < self.plan._daily_sign_seed_day or
                                       (day == self.plan._daily_sign_seed_day and seed is self.plan._month_card_seed))
                    if (before_eligible or seed['monthly_card_num'] == 0
                            or seed['monthly_card_timestamp'] < self.plan._claim_day_start(day)):
                        raise ValueError('sqlite-monthly-rights-invalid')
                    expected = MONTHLY_CARD_REWARD
                if expected != (claim['reward_id'],claim['reward_num']):
                    raise ValueError('sqlite-sign-reward-invalid')
                result[stream + '_latest'] = claim['day']
                gains.append(expected)
        if any(value and value > logical_day.isoformat() for key,value in result.items() if key.endswith('_latest')):
            raise ValueError('sqlite-sign-clock-invalid')
        return result,gains

    def daily_wallet(self,now,settings):
        logical = self.plan._logical_daily_sign_day(now)
        if logical < self.plan._daily_sign_seed_day:
            raise ValueError('daily-sign-clock-before-seed')
        _,gains = self.claim_summary(settings,logical)
        balances,sources = dict(self.role_state['balances']),dict(self.role_state['sources'])
        for item,amount in gains:
            provider,balance = self.plan._sign_reward_balance(balances,sources,item,amount,'sqlite-sign-balance-invalid')
            balances[item],sources[item] = balance,provider
        return logical,balances,sources

    def daily_snapshot(self,now,settings,*,include_role_transactions=True):
        logical,balances,sources = self.daily_wallet(now,settings)
        prefix = logical.isoformat()[:7]
        keys = [f'{prefix}-{day:02}' for day in range(1,32)]
        stored = self.store.index_map('claims.daily').get_many(keys)
        signed = {int(key[-2:]) for key,value in zip(keys,stored,strict=True) if value is not None}
        if (logical.year,logical.month) == (self.plan._daily_sign_seed_day.year,self.plan._daily_sign_seed_day.month):
            signed.update(self.plan._daily_sign_seed_days)
        signed.update(int(row['day'][-2:]) for row in settings['daily_sign_claims'].pending if row['day'].startswith(prefix))
        if include_role_transactions:
            _own,balances,sources,_rewards = self.plan._role_projection(now,settings,balances,sources)
        return logical,sorted(signed),balances,sources

    def continuous_state(self,logical_day,settings):
        summary,_gains = self.claim_summary(settings,logical_day)
        month_signed = (self.plan._month_card_seed['is_sign'] if logical_day == self.plan._daily_sign_seed_day else 0)
        if self.store.index_map('claims.monthly').get(logical_day.isoformat()) is not None:
            month_signed = 1
        if any(row['day'] == logical_day.isoformat() for row in settings['monthly_card_claims'].pending):
            month_signed = 1
        return summary['seven_count'],summary['seven_last'],month_signed,[]

    def catalog_for(self,settings):
        from copy import copy
        source = self.navigation_catalog
        rows = [row for row in settings['role_transactions'].pending if row['kind'] == 'gm_mail']
        if not rows:
            return source
        result = copy(source)
        for field in ('_inbox','_details','_collect_details'):
            setattr(result,field,deepcopy(getattr(source,field)))
        for field in ('_mail_ids','_initial_mail_reads','_wire_perpetual_mail_ids'):
            setattr(result,field,frozenset(getattr(source,field)))
        for row in rows:
            result._append_gm_mail(row)
        return result

    def shop_read_ids(self,settings,candidates):
        index = self.store.index_set('shop-read-marks')
        return ({ident for ident in candidates if ident in index}
                | {row['target_id'] for row in settings['role_transactions'].pending
                   if row['kind'] == 'shop_read_mark'})

    def _domain(self,payload,frontier):
        return {'version':1,'ruleset_id':self.rules,'context_sha256':self.codec.manifest_sha256,
                'frontier':frontier,'payload':payload}

    def _prepare_fields(self,settings):
        """Closed scalar commands affect settings and, at most, the own DTO.

        No journal tail means no business clock advancement. An actual modern
        poster change may also update its one existing task row in this CAS.
        """
        previous_own = self.role_state['own']
        own = self._own_with_fields(previous_own, settings)
        role = dict(self.role_state,own=own)
        hashes = dict(self.parts_hashes)
        manifest, payload = self.manifest_payload, None
        if own is not previous_own and not self._needs_state_reencode and not self.parts.same_encoding(previous_own,own):
            payload = self.codec.encode(own,validate_root=False)
            hashes['role.own'] = sha256(payload).hexdigest()
            manifest_doc = json.loads(manifest)
            manifest_doc['parts']['role.own'] = hashes['role.own']
            manifest = canonical(manifest_doc)
        frontier = {stream:head.count for stream,head in self.store.heads.items()}
        fields = {key:value for key,value in settings.items() if key not in {
            'format_version','binding','revision','role_transactions','daily_sign_claims',
            'seven_day_sign_claims','monthly_card_claims'}}
        domains = {'runtime-state':self._domain(manifest,frontier),
                   'fields':self._domain(canonical(fields),frontier),
                   'claims':self._domain(canonical(self.claims),frontier),
                   'metadata':self._domain(canonical(self.metadata(role)),frontier)}
        if payload is not None and hashes['role.own'] != self.parts_hashes['role.own']:
            domains['state:role.own'] = self._domain(payload,frontier)
        prepared = {'fields':fields,'domains':domains,'receipts':[],'indexes':[],'effects':{},
                'role':role,'task':self.task_state,'claims':self.claims,
                'part_hashes':hashes,'manifest_hash':sha256(manifest).hexdigest(),
                'manifest_payload':manifest}
        if getattr(self,'_needs_state_reencode',False):
            self._reencode_roots(prepared,role,self.task_state, normalized=False)
        self._apply_oath_observations(prepared, settings, self.plan._now())
        self._apply_modern_newbie_fields(prepared, settings, self.plan._now())
        return prepared

    def _apply_modern_newbie_fields(self, prepared, settings, now):
        from .h09_newbie_v3_adapter import available
        if not available(self.plan):
            return []
        selected = settings.get('poster')
        poster_changed = selected is not None and selected != self.fields.get('poster')
        story_ids = set(settings.get('story_completions', [])) - set(self.fields.get('story_completions', []))
        catalog = getattr(self.plan, '_progression_catalog', None)
        archive_stories = [(ident, catalog._story_index[ident]['archive_id'])
            for ident in sorted(story_ids) if catalog is not None and ident in catalog._story_index
            and type(catalog._story_index[ident].get('archive_id')) is int
            and catalog._story_index[ident]['archive_id'] > 0]
        if not (poster_changed or archive_stories):
            return []
        from .h07_gear_rpc import replay_provider_values
        profile = next((row['values'] for row in self.plan._seed['records']
                        if row['command'] == 32009), {})
        owner = prepared['role']['gear_projectors'].get(32009)
        values = replay_provider_values({32009: profile}, {32009: owner} if owner is not None else {})
        previous = self.fields.get('poster')
        if previous is None:
            previous = values.get(32009, {}).get('poster_girl')
        poster_changed = poster_changed and selected != previous
        if not poster_changed and not archive_stories:
            return []
        role, task = dict(prepared['role']), dict(prepared['task'])
        changes_by_owner = []
        for state, key in ((role, 'task_projector'), (task, 'projector')):
            source = state.get(key)
            if source is None:
                changes_by_owner.append([])
                continue
            projected = deepcopy(source, RuntimeCheckpoint._copy_memo(state))
            changes = projected.observe_modern_poster_selection(selected, previous, now) if poster_changed else []
            for _story_id, archive_id in archive_stories:
                changes.extend(projected.observe_modern_archive_story(
                    archive_id, now, actual_own=prepared['role']['own']))
            changes_by_owner.append(changes)
            if changes:
                state[key] = projected
        if changes_by_owner[0] != changes_by_owner[1]:
            raise ValueError('newbie-v3-field-task-owner-mismatch')
        if changes_by_owner[0]:
            self._check_modern_newbie_tasks(role, task)
            self._reencode_roots(prepared, role, task)
        notifications = ([(28007, 'p28_pb.sc_28007', {'progress_list': changes_by_owner[0]})]
                         if changes_by_owner[0] else [])
        prepared.setdefault('newbie_notifications', []).extend(notifications)
        return notifications

    def preview_modern_newbie_poster(self, settings, now, selected):
        candidate = deepcopy(settings)
        candidate['poster'] = selected
        pending = candidate['role_transactions'].pending
        prepared = self.prepare(candidate, {'role': pending}) if pending else self._prepare_fields(candidate)
        return prepared.get('newbie_notifications', [])

    def _apply_oath_observations(self, prepared, settings, now, *, login_day=None, preview=False):
        from v5_server.business import h08_oath_story_reads as oath
        from v5_server.business.h07_gear_rpc import replay_provider_values, projector_key, accept_provider_updates
        stories = sorted(set(settings.get('story_completions', [])) - set(self.fields.get('story_completions', [])))
        if not stories and login_day is None:
            return []
        role = prepared['role']
        values = self.plan._role_replay_values(settings, now)
        values = replay_provider_values(values, role['gear_projectors'])
        values[14009] = role['own']
        if type(values.get(32009)) is dict and settings.get('poster') is not None:
            values[32009] = dict(values[32009], poster_girl=settings['poster'])
        key = projector_key(oath)
        old = role['gear_projectors'].get(key)
        projector = deepcopy(old) if isinstance(old, oath.Projector) else oath.Projector(values)
        notes = []
        for story_id in stories:
            notes.extend(oath.observe_story_completion(projector, story_id, role['own'], values))
        if login_day is not None:
            profile = values.get(32009, {})
            hero = settings.get('poster') if settings.get('poster') is not None else profile.get('poster_girl')
            if type(hero) is int:
                notes.extend(oath.observe_assistant_day(projector, hero, login_day, role['own'], values))
        if preview:
            return notes[-1:]
        if notes:
            role = dict(role, gear_projectors=dict(role['gear_projectors']))
            role['gear_projectors'][key] = projector
            accept_provider_updates(oath, projector, role['gear_projectors'])
            self._reencode_roots(prepared, role, prepared['task'])
        # Every observer returns a complete assignment provider; emit only
        # its final state for a multi-story or combined candidate.
        result = notes[-1:] if notes else []
        prepared.setdefault('oath_notifications', []).extend(result)
        return result

    def preview_oath_login(self, settings, now):
        candidate = self._actual_login_candidate
        if candidate is None or self.actual_login_state.get('last_observed_day') == candidate.get('last_observed_day'):
            return []
        if settings['role_transactions'].pending:
            _, balances, sources = self.daily_wallet(now, settings)
            self.plan._role_projection(now, settings, balances, sources, checkpoint_only=True)
            role = self.role_checkpoint._entry[3]
        else:
            role = dict(self.role_state, own=self._own_with_fields(self.role_state['own'], settings))
        # This preview emits only the final oath notification. Receipts,
        # partition encoding and authentication facts belong to the writer.
        return self._apply_oath_observations({'role': role}, settings, now,
            login_day=candidate['last_observed_day'], preview=True)

    def preview_oath_stories(self, settings, now, story_ids):
        candidate = deepcopy(settings)
        candidate['story_completions'] = sorted(set(candidate.get('story_completions', [])) | set(story_ids))
        pending = candidate['role_transactions'].pending
        prepared = self.prepare(candidate, {'role': pending}) if pending else self._prepare_fields(candidate)
        return prepared.get('oath_notifications', []) + prepared.get('newbie_notifications', [])

    def _bind_borrowed_trees(self, *, warm=False):
        self.parts.bind_borrowed_trees(RuntimeCheckpoint._readonly_memo(self.role_state)
                                       | RuntimeCheckpoint._readonly_memo(self.task_state), warm=warm)

    def warm_legacy_checkpoint(self):
        """Prepare upgraded part bytes before listening, without advancing the save."""
        if not self._needs_state_reencode or self._legacy_upgrade_parts is not None:
            return
        _, payloads, hashes = self.parts.encode_updates(self.role_state, self.task_state)
        changed = {name: raw for name, raw in payloads.items()
                   if hashes[name] != self.parts_hashes.get(name)}
        self._legacy_upgrade_parts = changed, hashes

    def _encode_state_parts(self,role,task):
        if self._legacy_upgrade_parts is not None:
            upgraded, upgraded_hashes = self._legacy_upgrade_parts
            manifest, changes, hashes = self.parts.encode_updates(
                role, task, baseline=(self.role_state, self.task_state), hashes=upgraded_hashes)
            # A first mutation can replace or remove a part prepared at startup.
            payloads = {name: raw for name, raw in upgraded.items()
                        if hashes.get(name) == upgraded_hashes[name]}
            payloads.update(changes)
            return manifest, payloads, hashes
        baseline = None if self._needs_state_reencode else (self.role_state,self.task_state)
        return self.parts.encode_updates(role,task,baseline=baseline,hashes=self.parts_hashes)

    def _reencode_roots(self,prepared,role,task,*,normalized=True):
        if normalized:
            # Earlier stages of this transaction already encoded these roots.
            # Retain their dirty payloads when applying another observation.
            manifest,parts,hashes = self.parts.encode_updates(role,task,
                baseline=(prepared['role'], prepared['task']), hashes=prepared['part_hashes'])
        else:
            manifest,parts,hashes = self._encode_state_parts(role,task)
        frontier = dict(prepared['domains']['runtime-state']['frontier'])
        domains = prepared['domains']
        for name in tuple(domains):
            if name.startswith('state:') and (name[6:] not in hashes
                    or hashes[name[6:]] == self.parts_hashes.get(name[6:])):
                del domains[name]
        prepared['domains']['runtime-state'] = self._domain(manifest,frontier)
        for name,payload in parts.items():
            if hashes[name] != self.parts_hashes.get(name):
                prepared['domains']['state:' + name] = self._domain(payload,frontier)
        prepared.update(role=role,task=task,part_hashes=hashes,
                        manifest_hash=sha256(manifest).hexdigest(),manifest_payload=manifest)
        return prepared

    def _prepare_due_weekly_periods(self,prepared,now):
        """Apply a due weekly boundary to a detached Role candidate only."""
        role = copy_replay_value(prepared['role'],RuntimeCheckpoint._copy_memo(prepared['role']))
        self._apply_weekly_periods(role,now)
        return self._reencode_roots(prepared,role,prepared['task'])

    def check_equipment_transaction_targets(self, transactions):
        if self._engraving_index_checked:
            return
        from .h07_settings_store import equipment_grant_targets
        from .h09_receipts import _requires_instance_highwater
        equipment_kinds = equipment_grant_targets()
        for row in transactions:
            if type(row) is dict and type(row.get('kind')) is str:
                if row['kind'] in equipment_kinds or _requires_instance_highwater(row):
                    self.check_legacy_engraving_equipment()
                    return

    def check_legacy_engraving_equipment(self):
        # A previous shop writer granted the item but omitted its capabilities.
        # Read verified acquisition facts by kind, including compressed rows and
        # consumed equipment. This never re-executes purchases or grants items.
        from . import h08_configured_shop as shop
        if self._engraving_index_checked:
            return
        acquired = set()
        cursor = 0
        equipment = self.store.index_set('role-target:equip_lock')
        maximum = self.store.index_map('role-instance-highwater').get('equipment', 0)
        while True:
            rows = self.store.query_facts('role', kind='configured_shop_purchase', after_seq=cursor, limit=128)
            for _, row in rows:
                if row['target_id'] == shop.rules.STATIC_ENGRAVING_SHOP_ID and row['request'].get('equipment_uids'):
                    shop.validate_intent(row)
                    acquired.update(uid for uid in row['request']['equipment_uids'] if uid > maximum or uid not in equipment)
            if len(rows) < 128:
                self.legacy_engraving_ids = acquired
                self._engraving_index_checked = True
                return
            cursor = rows[-1][0]

    def prepare(self,settings,appended):
        from v5_server.business.h07_task_rewards import project_task_state
        from v5_server.business.h09_receipts import extract_transaction_batch
        if not appended:
            return self._prepare_fields(settings)
        self.activate(settings)
        now = self.plan._now()
        # Preparing the persisted DTO needs the checkpoint, not every wire
        # provider; rendering them here turns each small mutation into a full
        # account projection and may touch unrelated indexed domains.
        if not self.role_checkpoint.reuse_role_preview(settings, now):
            _,balances,sources = self.daily_wallet(now,settings)
            self.plan._role_projection(now,settings,balances,sources,checkpoint_only=True)
        role = self.role_checkpoint._entry[3]
        from v5_server.business import h09_polyhedron_projector as polyhedron
        mode = role['gear_projectors'].get(polyhedron.REPLAY_KEY)
        if type(mode) is polyhedron.Projector:
            mode.reconcile_wallet(role['balances'], role['sources'])
        project_task_state(None,settings,now,checkpoint=self.task_checkpoint,checkpoint_only=True,
                           load_values=lambda: self.plan._role_replay_values(settings,now))
        task = self.task_checkpoint._entry[3]
        if any(row.get('kind') == 'core_normal_v1' and row['request']['action'] == 'result'
               for row in appended.get('role', ())):
            from .h07_role_transactions import core_normal_task_projection
            if core_normal_task_projection(role.get('task_projector')) != core_normal_task_projection(task.get('projector')):
                raise ValueError('core-normal-published-task-owner-mismatch')
        has_newbie_claim = any(row.get('kind') == 'newbie_v3' for row in appended.get('role', ()))
        authenticated_adoption = (self._actual_login_candidate is not None
            and self._actual_login_candidate_owner == threading.get_ident())
        if (has_newbie_claim or (appended.get('role') and not authenticated_adoption
                and any(row['command'] == 59011 and row['values'].get('version_id') == 3
                        for row in self.plan._seed['records']))):
            # Authenticated adoption first builds a detached Role preview;
            # prepare_login checks both final owners after publishing it.
            role_owner, published_owner = self._check_modern_newbie_tasks(
                role, task, required=has_newbie_claim)
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'newbie_v3':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('newbie-v3-task-owner-proof-missing')
                proof['values']['newbie_final_role_task_owner'] = role_owner
                proof['values']['newbie_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'teaching_clear_v1' for row in appended.get('role', ())):
            from .h07_role_transactions import _teaching_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if role_owner is None or published_owner is None or _teaching_task_rows(role_owner) != _teaching_task_rows(published_owner):
                raise ValueError('teaching-published-task-owner-mismatch')
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'teaching_clear_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('teaching-task-owner-proof-missing')
                proof['values']['teaching_final_role_task_owner'] = role_owner
                proof['values']['teaching_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'tower_v1' for row in appended.get('role', ())):
            from .h07_role_transactions import _tower_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if role_owner is None or published_owner is None or _tower_task_rows(role_owner) != _tower_task_rows(published_owner):
                raise ValueError('tower-published-task-owner-mismatch')
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'tower_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('tower-task-owner-proof-missing')
                proof['values']['tower_final_role_task_owner'] = role_owner
                proof['values']['tower_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'hodur_v1' for row in appended.get('role', ())):
            from .h07_role_transactions import _hodur_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if role_owner is None or published_owner is None or _hodur_task_rows(role_owner) != _hodur_task_rows(published_owner):
                raise ValueError('hodur-published-task-owner-mismatch')
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'hodur_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('hodur-task-owner-proof-missing')
                proof['values']['hodur_final_role_task_owner'] = role_owner
                proof['values']['hodur_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'osiris_v1' for row in appended.get('role', ())):
            from .h07_role_transactions import _osiris_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if role_owner is None or published_owner is None or _osiris_task_rows(role_owner) != _osiris_task_rows(published_owner):
                raise ValueError('osiris-published-task-owner-mismatch')
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'osiris_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('osiris-task-owner-proof-missing')
                proof['values']['osiris_final_role_task_owner'] = role_owner
                proof['values']['osiris_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'skuld_v1' for row in appended.get('role', ())):
            from .h07_role_transactions import _skuld_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if role_owner is None or published_owner is None or _skuld_task_rows(role_owner) != _skuld_task_rows(published_owner):
                raise ValueError('skuld-published-task-owner-mismatch')
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'skuld_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('skuld-task-owner-proof-missing')
                proof['values']['skuld_final_role_task_owner'] = role_owner
                proof['values']['skuld_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'ash_v1' for row in appended.get('role', ())):
            from .h07_role_transactions import _ash_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if role_owner is None or published_owner is None or _ash_task_rows(role_owner) != _ash_task_rows(published_owner):
                raise ValueError('ash-published-task-owner-mismatch')
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'ash_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('ash-task-owner-proof-missing')
                proof['values']['ash_final_role_task_owner'] = role_owner
                proof['values']['ash_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'rogueteam_v1' for row in appended.get('role', ())):
            from v5_server.business.h07_task_rewards import TaskProjector
            from v5_server.business.h07_role_transactions import _rogue_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if (type(role_owner) is not TaskProjector or type(published_owner) is not TaskProjector
                    or _rogue_task_rows(role_owner) != _rogue_task_rows(published_owner)):
                raise ValueError('rogueteam-published-task-owner-mismatch')
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'rogueteam_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('rogueteam-task-owner-proof-missing')
                # These are the real candidate owners about to be encoded in
                # this same CAS, attached after both preview caches have run.
                # Receipt checks read only the 77 fixed affected IDs.
                proof['values']['rogueteam_final_role_task_owner'] = role_owner
                proof['values']['rogueteam_final_published_task_owner'] = published_owner
        if any(row.get('kind') == 'rogue_card_v1' for row in appended.get('role', ())):
            from v5_server.business.h07_task_rewards import TaskProjector
            from v5_server.business.h07_role_transactions import _rogue_card_task_rows
            role_owner, published_owner = role.get('task_projector'), task.get('projector')
            if (type(role_owner) is not TaskProjector or type(published_owner) is not TaskProjector
                    or _rogue_card_task_rows(role_owner) != _rogue_card_task_rows(published_owner)):
                raise ValueError('rogue-card-published-task-owner-mismatch')
            final_rows = _rogue_card_task_rows(published_owner)
            for relative, transaction in enumerate(appended.get('role', ()), 1):
                if transaction.get('kind') != 'rogue_card_v1':
                    continue
                proof = self.event_proofs.get(('role', relative))
                if type(proof) is not dict or type(proof.get('values')) is not dict:
                    raise ValueError('rogue-card-task-owner-proof-missing')
                proof['values']['rogue_card_after_tasks'] = final_rows
                proof['values']['rogue_card_final_role_task_owner'] = final_rows
                proof['values']['rogue_card_final_published_task_owner'] = final_rows
        claims,_gains = self.claim_summary(settings,self.plan._logical_daily_sign_day(now))
        role_results = {('role',index):role['row_rewards'][settings['role_transactions'].head.count + index - 1]
                        for index in range(1,len(appended.get('role',[])) + 1)}
        domain_map = {'story':'h08_story_replay','equipment':'h08_equip_battles',
                      'resource':'h08_resource_battles','joint':'h08_joint_rotation',
                      'seizure_score':'h08_seizure_rewards'}
        battle_updates = {namespace.split(':',1)[1]:view for namespace,view in self._candidate_indexes.items()
                          if namespace.startswith('settled-battles:')}
        for domain,module in domain_map.items():
            projector = next((p for p in role['gear_projectors'].values()
                              if type(p).__module__.endswith('.' + module)),None)
            if projector is not None:
                battle_updates.setdefault(domain,getattr(projector,'_settled_battles',{}))
        highwater = self.store.index_map('role-instance-highwater')
        seed_values = {r['command']:r['values'] for r in self.plan._seed['records']}
        # Generated/legacy-missing seeds have no 17027. Reward identity must use
        # the same authoritative version supplied to the live projector.
        seed_values[17027] = self.actual_login_provider()
        report = extract_transaction_batch(appended,role_results=role_results,
            battle_index_updates=battle_updates,seed_values=seed_values,
            role_highwater={'servant':highwater.get('servant',0),
                            'equipment':max(highwater.get('equipment',0), max(self.legacy_engraving_ids, default=0))},
            event_proofs=self.event_proofs)
        if report['unsupported']:
            raise ValueError('sqlite-receipt-transition-unsupported')
        # The writer supplies mutation provenance; legacy imports retain the
        # extractor's explicit seed/state origin through their separate path.
        receipts = mutation_receipts(report['receipts'])
        indexes = {}
        for item in report['indexes']:
            view = (self.store.index_map(item['namespace']) if item['kind'] == 'map'
                    else self.store.index_set(item['namespace']))
            for key,value in item['entries']:
                if item['kind'] == 'map':
                    view[key] = value
                else:
                    view.add(key)
            indexes[view.namespace] = view
        order_rows = [row for row in appended.get('role', ())
                      if type(row) is dict and row.get('kind') == 'local_product_order']
        if order_rows:
            limits = self.store.index_map('local-order-limits')
            for row in order_rows:
                request = row['request']
                product_id, limit = request['product_id'], request['limit']
                if not limit:
                    continue
                purchased = limits.get(product_id, 0)
                if type(purchased) is not int or purchased >= limit:
                    raise ValueError('sqlite-local-order-limit-reached')
                limits[product_id] = purchased + 1
            if limits.pending:
                indexes[limits.namespace] = limits
            from v5_server.business.h08_recharge_rewards import extend_order_indexes
            extend_order_indexes(self.store, indexes, appended.get('role', ()), self.plan)
        if not self._engraving_index_ready and self._engraving_index_checked:
            from .h07_settings_store import equipment_grant_targets
            if self.legacy_engraving_ids:
                for kind in equipment_grant_targets():
                    name = 'role-target:' + kind
                    view = indexes.get(name)
                    if view is None:
                        view = self.store.index_set(name)
                    for uid in self.legacy_engraving_ids:
                        if uid not in view:
                            view.add(uid)
                    if view.pending:
                        indexes[name] = view
                name = 'role-instance-highwater'
                view = indexes.get(name, highwater)
                floor = max(self.legacy_engraving_ids)
                if floor > view.get('equipment', 0):
                    view['equipment'] = floor
                    indexes[name] = view
            marker = self.store.index_set('capability-upgrades')
            marker.add('engraving-equipment-v1')
            indexes[marker.namespace] = marker
        rewards = self.store.index_map('role.rewards')
        for index,value in enumerate(role['row_rewards'].pending,role['row_rewards']._count + 1):
            rewards[index] = value
        if rewards.pending:
            indexes[rewards.namespace] = rewards
        for stream,rows in appended.items():
            if stream in ('daily','seven','monthly'):
                view = self.store.index_map('claims.' + stream)
                for row in rows:
                    view[row['day']] = row
                indexes[view.namespace] = view
        shop_reads = self.store.index_set('shop-read-marks')
        for row in appended.get('role',[]):
            if row['kind'] == 'shop_read_mark':
                shop_reads.add(row['target_id'])
        if shop_reads.pending:
            indexes[shop_reads.namespace] = shop_reads
        gm_high = self.store.index_map('gm-highwater')
        gm_pending = self.store.index_map('gm-pending-messages')
        gm_order = self.store.index_map('gm-view-order')
        for row in appended.get('role',[]):
            if row['kind'] == 'gm_mail':
                from v5_server.business import h08_gm as gm
                expected = gm_high.get('mail',gm.GM_MAIL_ID_BASE - 1) + 1
                while expected in self.plan._settings_store._allowed_mail_ids:
                    expected += 1
                if row['mail_id'] != expected or row['mail_id'] in self.store.index_map('gm-mail-by-id'):
                    raise ValueError('sqlite-gm-mail-id-conflict')
                gm_high['mail'] = row['mail_id']
                gm_high['authored'] = gm_high.get('authored',0) + 1
            elif row['kind'] == 'gm_message':
                from v5_server.business import h08_gm as gm
                if (row['message_id'] != gm_high.get('message',gm.GM_MESSAGE_ID_BASE - 1) + 1
                        or row['message_id'] in self.store.index_map('gm-message-by-id')):
                    raise ValueError('sqlite-gm-message-id-conflict')
                gm_high['message'] = row['message_id']
                if row['origin'] == 'gm':
                    gm_high['authored'] = gm_high.get('authored',0) + 1
                gm_pending[f'{row["message_id"]:020}'] = row
            elif row['kind'] == 'gm_chat_read':
                key = f'{row["target_id"]:020}'
                if key not in gm_pending:
                    raise ValueError('sqlite-gm-ack-target-invalid')
                del gm_pending[key]
            if row['kind'] in ('gm_mail','gm_message'):
                from v5_server.business.h08_gm import gm_view_key
                gm_order[gm_view_key(row)] = row
        from v5_server.business.h08_gm import MAX_GM_AUTHORED_RECORDS
        if gm_high.get('authored',0) > MAX_GM_AUTHORED_RECORDS:
            raise ValueError('sqlite-gm-authored-limit')
        for view in (gm_high,gm_pending,gm_order):
            if view.pending:
                indexes[view.namespace] = view
        for _path,projector in state_projectors(role,task):
            if type(projector).__module__ == 'v5_server.business.h08_draw_queries':
                if not hasattr(projector, '_draw_history'):
                    projector._draw_history = {}
                self._bind_index(_path,projector,'_draw_history','map','draw-history')
            for field,kind in (('_settled_battles','map'),('_reserved_ids','set'),('_claimed','set'),('_deleted','set')):
                self._bind_index(_path,projector,field,kind)
        for view in self._candidate_indexes.values():
            if view.pending:
                indexes[view.namespace] = view
        frontier = {stream:head.count + len(appended.get(stream,[])) for stream,head in self.store.heads.items()}
        manifest,parts,part_hashes = self._encode_state_parts(role,task)
        fields = {key:value for key,value in settings.items() if key not in {
            'format_version','binding','revision','role_transactions','daily_sign_claims',
            'seven_day_sign_claims','monthly_card_claims'}}
        metadata = self.metadata(role)
        domains = {'runtime-state':self._domain(manifest,frontier),
                   'claims':self._domain(canonical(claims),frontier),
                   'fields':self._domain(canonical(fields),frontier),
                   'metadata':self._domain(canonical(metadata),frontier)}
        navigation = self.catalog_for(settings)
        if any(row['kind'] == 'gm_mail' for row in appended.get('role',[])):
            domains['navigation'] = self._domain(self.codec.encode(navigation,validate_root=False),frontier)
        for name,payload in parts.items():
            if part_hashes[name] != self.parts_hashes.get(name):
                domains['state:' + name] = self._domain(payload,frontier)
        transition = {'before':self.manifest_hash,'after':sha256(manifest).hexdigest()}
        effects = {(stream,i):{'transition':transition,'position':i,'records':len(rows),
                               'rewards':role_results.get((stream,i),[])}
                   for stream,rows in appended.items() for i in range(1,len(rows) + 1)}
        prepared = {'fields':fields,'domains':domains,'receipts':receipts,'indexes':list(indexes.values()),
                'effects':effects,'role':role,'task':task,'claims':claims,
                'part_hashes':part_hashes,'manifest_hash':transition['after'],'manifest_payload':manifest,
                'navigation':navigation}
        self._apply_oath_observations(prepared, settings, now)
        self._apply_modern_newbie_fields(prepared, settings, now)
        return prepared

    def metadata(self,role):
        task = role.get('task_projector')
        level = getattr(task,'user_level',None)
        if level is None:
            level = next(r['values']['user_level'] for r in self.plan._seed['records'] if r['command'] == 12009)
        nick = next(r['values']['nick'] for r in self.plan._seed['records'] if r['command'] == 23009)
        return {'nickname':nick,'level':level,
                'origin':'new' if self.plan._seed['format_version'] == 6 else 'inherited'}

    def confirm_effects(self,prepared,appended):
        from v5_server.business.h09_confirmed_effects import build_delta, _DomainDocumentCache
        missing = [name for name in prepared['domains'] if name not in self.domain_payloads]
        if missing:
            self.domain_payloads.update(self.store.load_previous_payloads(missing))
        prepared['appended'] = appended
        frontier = {stream:head.count + len(appended.get(stream,[]))
                    for stream,head in self.store.heads.items()}
        for value in prepared['domains'].values():
            value['frontier'] = frontier
        next_domain_cache = _DomainDocumentCache()
        delta = build_delta(self.domain_payloads,self.fields,prepared,self.store.heads,
                            previous_domain_cache=self.domain_document_cache,
                            next_domain_cache=next_domain_cache)
        prepared['_domain_document_cache'] = next_domain_cache
        first = next((stream,1) for stream,rows in appended.items() if rows)
        anchor = [first[0],self.store.heads[first[0]].count + 1]
        prepared['effects'] = {(stream,index):(
            {'format':'ag-local-effect-v1','delta':delta} if (stream,index) == first
            else {'format':'ag-local-effect-ref-v1','anchor':anchor})
            for stream,rows in appended.items() for index in range(1,len(rows) + 1)}

    def publish(self,prepared):
        self._legacy_upgrade_parts = None
        if any(view.namespace == 'capability-upgrades' for view in prepared['indexes']):
            self._engraving_index_ready = True
            self.legacy_engraving_ids.clear()
        self.role_state,self.task_state = prepared['role'],prepared['task']
        self.fields,self.claims = prepared['fields'],prepared['claims']
        self.parts_hashes,self.manifest_hash = prepared['part_hashes'],prepared['manifest_hash']
        self.manifest_payload = prepared['manifest_payload']
        self.navigation_catalog = prepared.get('navigation',self.navigation_catalog)
        self.domain_payloads.update({name:state['payload'] for name,state in prepared['domains'].items()})
        next_domain_cache = prepared.get('_domain_document_cache')
        if next_domain_cache is not None:
            self.domain_document_cache.update(next_domain_cache)
        rebound = bind_state_indexes(self.role_state,self.task_state,self.store)
        rewards = self.role_state['row_rewards']
        count = self.store.heads['role'].count
        self.role_state['row_rewards'] = RewardRows.from_store(self.store,count)
        self._bind_borrowed_trees()
        self.role_checkpoint.clear()
        self.task_checkpoint.clear()
        self._active_settings = None
        self.event_proofs.clear()
        self._candidate_indexes.clear()
        self._needs_state_reencode = (rebound or type(rewards) is not RewardRows
                                      or rewards.namespace != 'role.rewards' or len(rewards) != count)

    def _normalize_projector_keys(self):
        """Split old shared wire-provider caches using their last complete DTO.

        The old 50001 owner held both chip and proposal fields. Preserve that
        accepted complete state when assigning the now-independent owners.
        No intent, reward, or random result is re-executed here.
        """
        from v5_server.business import h07_chips,h07_mimir_plans,h08_item_use
        from v5_server.business.h07_gear_rpc import projector_key
        projectors = self.role_state['gear_projectors']
        changed = False
        prior = projectors.get(50001)
        split = (h07_chips,h07_mimir_plans)
        if (isinstance(prior,tuple(module.Projector for module in split))
                and all(projector_key(module) != 50001 for module in split)):
            if any(projector_key(module) in projectors for module in split):
                raise ValueError('sqlite-legacy-chip-projector-conflict')
            wire = getattr(prior,'_provider',None)
            values = {row['command']:row['values'] for row in self.plan._seed['records']}
            if type(wire) is dict:
                values[50001] = wire
            for module in split:
                converted = module.Projector(values)
                if module is h07_chips and hasattr(prior,'_mimir_loadouts'):
                    converted._mimir_loadouts = deepcopy(prior._mimir_loadouts)
                projectors[projector_key(module)] = converted
            del projectors[50001]
            changed = True
        prior = projectors.get(17009)
        key = projector_key(h08_item_use)
        if isinstance(prior,h08_item_use.Projector) and key != 17009:
            if key in projectors:
                raise ValueError('sqlite-legacy-item-projector-conflict')
            projectors[key] = projectors.pop(17009)
            changed = True
        return changed

    def discard_candidates(self):
        self.role_checkpoint.clear()
        self.task_checkpoint.clear()
        self._active_settings = None
        self.event_proofs.clear()
        self._candidate_indexes.clear()


def state_projectors(role,task):
    pending = []
    for key in ('task_projector','resource_projector','shop_projector','mail_projector','passport_projector'):
        if role.get(key) is not None:
            pending.append(('role.' + key,role[key]))
    pending.extend(('role.gear.' + str(key),value) for key,value in role.get('gear_projectors',{}).items())
    if task.get('projector') is not None:
        pending.append(('task.projector',task['projector']))
    seen = set()
    for path,projector in pending:
        if id(projector) in seen:
            continue
        seen.add(id(projector))
        yield path,projector
        pending.extend((path + '.gear.' + str(key),value)
                       for key,value in getattr(projector,'_gear_projectors',{}).items())


def state_index_specs(role,task):
    result = []
    for path,projector in state_projectors(role,task):
        for field,kind in (('_settled_battles','map'),('_reserved_ids','set'),('_claimed','set'),('_deleted','set')):
            value = getattr(projector,field,None)
            if type(value) is not (dict if kind == 'map' else set):
                continue
            namespace = state_index_namespace(path,projector,field)
            entries = list(value.items()) if kind == 'map' else [(key,True) for key in sorted(value)]
            result.append({'namespace':namespace,'kind':kind,'entries':entries,'path':path,'field':field})
    return result


def state_index_namespace(path,projector,field):
    symbol = type(projector).__module__ + '.' + type(projector).__name__
    return 'state:' + sha256((path + ':' + symbol + ':' + field).encode('utf-8')).hexdigest()[:32]


def bind_battle_indexes(role,store):
    domains = {'h08_story_replay':'story','h08_equip_battles':'equipment',
               'h08_resource_battles':'resource','h08_joint_rotation':'joint',
               'h08_seizure_rewards':'seizure_score'}
    changed = False
    for projector in role['gear_projectors'].values():
        domain = domains.get(type(projector).__module__.rsplit('.',1)[-1])
        if domain is not None:
            namespace = 'settled-battles:' + domain
            previous = getattr(projector,'_settled_battles',None)
            changed |= type(previous) is not PersistentMapView or previous.namespace != namespace
            projector._settled_battles = store.index_map(namespace)
    return changed


def bind_state_indexes(role,task,store,specs=None):
    indexed = {(item['path'],item['field']):item for item in (specs or [])}
    changed = False
    for path,projector in state_projectors(role,task):
        if type(projector).__module__ == 'v5_server.business.h08_draw_queries':
            previous = getattr(projector,'_draw_history',None)
            changed |= type(previous) is not PersistentMapView or previous.namespace != 'draw-history'
            projector._draw_history = store.index_map('draw-history')
        for field in ('_settled_battles','_reserved_ids','_claimed','_deleted'):
            value = getattr(projector,field,None)
            if isinstance(value,(PersistentMapView,PersistentSetView)):
                namespace,kind = value.namespace,value.kind
            elif (path,field) in indexed:
                item = indexed[(path,field)]
                namespace,kind = item['namespace'],item['kind']
                changed = True
            else:
                continue
            setattr(projector,field,store.index_map(namespace) if kind == 'map' else store.index_set(namespace))
    return changed
