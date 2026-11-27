import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from v5_server.business.h09_state_codec import StateCodec
from v5_server.business.h09_state_parts import StateParts, ROLE_FIELDS, TASK_FIELDS
from v5_server.network.codec import Codec


class StatePartsTests(unittest.TestCase):
    def setUp(self):
        self.seed = {'deep': [1]}
        self.parts = StateParts(StateCodec(externals={
            'protocol_codec': Codec.__new__(Codec), 'seed:0:1': self.seed}))
        self.role = {field: {} for field in ROLE_FIELDS}
        self.role.update(prior_time=1, row_rewards=[], guide_seen=set(),
                         gear_projectors={7: {'x': 1}, (5, 'other'): {'x': 2}})
        self.task = {field: {} for field in TASK_FIELDS}
        # This fixture isolates partition behavior; real typed roots are covered
        # by the r670 replay and the strict root contract in the codec tests.
        self.root_check = patch('v5_server.business.h09_state_parts._check_root')
        self.root_check.start()
        self.addCleanup(self.root_check.stop)

    def test_confirmed_role_copies_preserve_aliases_and_refresh_by_partition(self):
        shared = [1, True, -0.0]
        self.role['own'] = {'first': shared, 'second': shared}
        self.role['pictures'] = {'reference': self.seed}
        _, _, hashes = self.parts.encode_updates(self.role, self.task)
        with patch.object(self.parts, '_pack_private_containers',
                          wraps=self.parts._pack_private_containers) as pack:
            for _ in range(2):
                memo = {}
                self.parts.memoize_role_copies(self.role, hashes, memo)
                copied = memo[id(self.role['own'])]
                self.assertIs(copied['first'], copied['second'])
                self.assertIsNot(copied['first'], shared)
                self.assertEqual(self.parts.codec.encode(copied, validate_root=False),
                                 self.parts.codec.encode(self.role['own'], validate_root=False))
                self.assertNotIn(id(self.role['pictures']), memo)
                copied['first'].clear()
            self.assertEqual(pack.call_count, 2)
            self.role['own'] = {'first': [2]}
            _, _, hashes = self.parts.encode_updates(self.role, self.task)
            memo = {}
            self.parts.memoize_role_copies(self.role, hashes, memo)
            self.assertEqual(memo[id(self.role['own'])], {'first': [2]})
            self.assertEqual(pack.call_count, 3)

    def test_roundtrip_order_and_changes_are_local(self):
        self.role['own'] = {'nested': [1, True]}
        manifest, original = self.parts.encode(self.role, self.task)
        role, task = self.parts.decode(manifest, original.__getitem__)
        self.assertEqual(list(role['gear_projectors']), [7, (5, 'other')])
        self.assertEqual(role['own'], self.role['own'])
        self.assertEqual((manifest, original), self.parts.encode(role, task))
        role['own']['nested'].append(2)
        _, changed = self.parts.encode(role, task)
        self.assertEqual([k for k in original if original[k] != changed[k]], ['role.own'])

    def test_task_fields_migrate_from_v1_then_only_changed_gear_is_encoded(self):
        from hashlib import sha256
        from v5_server.business.h07_task_rewards import TaskProjector

        owner = TaskProjector({})
        owner._gear_projectors = {7: {'count': 1}, (8, 'gear'): {'count': 2}}
        owner._growth_seed_own = {'id': 6}
        self.role['task_projector'] = owner
        self.task['projector'] = deepcopy(owner)
        legacy_role, legacy_task = self.parts._partition(self.role, self.task)
        raw = {name: self.parts.codec.encode(part, validate_root=False)
               for name, part in {**legacy_role, **legacy_task}.items()}
        hashes = {name: sha256(part).hexdigest() for name, part in raw.items()}
        manifest = json.dumps({'version': 1, 'parts': hashes,
                               'gear_order': list(legacy_role)[len(ROLE_FIELDS):]}).encode()
        old = self.parts.decode(manifest, raw.__getitem__)
        unchanged, writes, _ = self.parts.encode_updates(*old, baseline=old, hashes=hashes)
        self.assertEqual(json.loads(unchanged), json.loads(manifest))
        self.assertEqual(writes, {})
        prior = deepcopy(old)
        for owner in (old[0]['task_projector'], old[1]['projector']):
            owner._growth_seed_own['id'] += 1
        current, writes, updated = self.parts.encode_updates(*old, baseline=prior, hashes=hashes)
        self.assertEqual(set(json.loads(current)['task_gear_order']), {'role.task_projector', 'task.projector'})
        full_manifest, full_parts = self.parts.encode(*old)
        self.assertEqual((current, {**raw, **writes}), (full_manifest, full_parts))
        restored = self.parts.decode(current, full_parts.__getitem__)
        self.assertEqual(list(restored[1]['projector']._gear_projectors), [7, (8, 'gear')])
        for before, after in zip((old[0]['task_projector'], old[1]['projector']),
                                 (restored[0]['task_projector'], restored[1]['projector'])):
            self.assertEqual(self.parts.codec.encode(before, validate_root=False),
                             self.parts.codec.encode(after, validate_root=False))
        restored[1]['projector']._gear_projectors[7]['count'] += 1
        next_manifest, writes, _ = self.parts.encode_updates(*restored, baseline=old, hashes=updated)
        self.assertEqual(len(writes), 1)
        self.assertTrue(next(iter(writes)).startswith('task.projector.gear.'))
        self.assertEqual((next_manifest, {**full_parts, **writes}), self.parts.encode(*restored))
        doc = json.loads(next_manifest)
        doc['task_gear_order']['task.projector'].pop()
        with self.assertRaisesRegex(ValueError, 'parts-names-invalid'):
            self.parts.decode(json.dumps(doc).encode(), full_parts.__getitem__)

    def test_task_gear_external_keeps_identity_and_oversized_manifest_stays_v1(self):
        from v5_server.business.h07_task_rewards import TaskProjector

        owner = TaskProjector({})
        self.task['projector'] = owner
        owner._gear_projectors = self.seed
        manifest, blobs = self.parts.encode(self.role, self.task)
        self.assertEqual(json.loads(manifest)['version'], 1)
        restored = self.parts.decode(manifest, blobs.__getitem__)
        self.assertIs(restored[1]['projector']._gear_projectors, self.seed)
        owner._gear_projectors = {}
        for index in range(40):
            owner._gear_projectors[index] = [index]
        with patch('v5_server.business.h09_state_parts.MAX_MANIFEST_BYTES', 4096):
            manifest, blobs = self.parts.encode(self.role, self.task)
            self.assertEqual(json.loads(manifest)['version'], 1)
            restored = self.parts.decode(manifest, blobs.__getitem__)
            self.assertEqual(restored[1]['projector']._gear_projectors, owner._gear_projectors)

    def test_equipment_copy_on_write_pages_match_full_encoding_after_purchase_and_edit(self):
        from v5_server.business.h07_equipment import Projector
        from v5_server.business.h09_state_parts import EQUIPMENT_OWNERS

        gear = Projector({13009: {'is_init': 0, 'equip_list': [
            {'equip_id': uid, 'skills': [1]} for uid in (130, 1, 65, 66)]}})
        self.role['gear_projectors'][13009] = gear
        manifest, blobs = self.parts.encode(self.role, self.task)
        previous = gear._provider['equip_list']
        updated = deepcopy(gear)
        updated._provider['equip_list'] = [
            previous[1], previous[2], dict(previous[3], skills=[2]), previous[0],
            {'equip_id': 205, 'skills': []},
        ]
        role = dict(self.role, gear_projectors=self.role['gear_projectors'] | {13009: updated})
        manifest, writes, _ = self.parts.encode_updates(
            role, self.task, baseline=(self.role, self.task), hashes=json.loads(manifest)['parts'])
        owner = EQUIPMENT_OWNERS[0]
        self.assertEqual(set(writes), {owner + suffix for suffix in ('.order', '.page.1', '.page.3')})
        self.assertEqual(self.parts.encode(role, self.task), (manifest, blobs | writes))
        restored, _ = self.parts.decode(manifest, (blobs | writes).__getitem__)
        self.assertEqual(restored['gear_projectors'][13009]._provider, updated._provider)

    def test_equipment_pages_preserve_wire_order_and_only_write_touched_uids(self):
        from v5_server.business.h07_equipment import Projector
        from v5_server.business.h07_task_rewards import TaskProjector
        from v5_server.business.h09_state_parts import EQUIPMENT_OWNERS

        provider = {'is_init': 0, 'equip_list': [
            {'equip_id': uid, 'level': 1} for uid in (134, 2, 66, 140)]}
        gear = Projector({13009: provider})
        self.role['gear_projectors'][13009] = gear
        task_owner = TaskProjector({})
        task_owner._gear_projectors[13009] = deepcopy(gear)
        self.role['task_projector'] = task_owner
        self.task['projector'] = deepcopy(task_owner)
        source = self.role, self.task
        manifest, blobs = self.parts.encode(*source)
        doc = json.loads(manifest)
        self.assertEqual(doc['version'], 3)
        self.assertEqual(doc['equipment_pages'], dict.fromkeys(EQUIPMENT_OWNERS, [0, 1, 2]))
        restored = self.parts.decode(manifest, blobs.__getitem__)
        gear = restored[0]['gear_projectors'][13009]
        self.assertEqual(gear._provider, provider)
        gear._provider['equip_list'][2]['level'] = 9
        owner = EQUIPMENT_OWNERS[0]
        altered, writes, _ = self.parts.encode_updates(*restored, baseline=source, hashes=doc['parts'])
        self.assertEqual(set(writes), {owner + '.page.1'})
        self.assertEqual(self.parts.encode(*restored), (altered, blobs | writes))
        gear._provider['equip_list'].reverse()
        gear._provider['equip_list'].append({'equip_id': 220, 'level': 1})
        changed, writes, _ = self.parts.encode_updates(*restored, baseline=source, hashes=doc['parts'])
        self.assertEqual(set(writes), {owner + '.order', owner + '.page.1', owner + '.page.3'})
        roundtrip = self.parts.decode(changed, (blobs | writes).__getitem__)
        self.assertEqual(roundtrip[0]['gear_projectors'][13009]._provider, gear._provider)
        invalid = json.loads(changed)
        invalid['equipment_pages'][owner].pop()
        with self.assertRaises(ValueError):
            self.parts.decode(json.dumps(invalid).encode(), (blobs | writes).__getitem__)
        from hashlib import sha256
        for suffix, payload, message in (
            ('.order', [220, 220, 66, 2, 134], 'order-invalid'),
            ('.page.0', [{'equip_id': 66}], 'page-invalid'),
            ('.page.2', [{'equip_id': 140}, {'equip_id': 134}], 'page-invalid'),
        ):
            bad_blobs = blobs | writes
            edited = json.loads(changed)
            bad_blobs[owner + suffix] = self.parts.codec.encode(payload, validate_root=False)
            edited['parts'][owner + suffix] = sha256(bad_blobs[owner + suffix]).hexdigest()
            with self.assertRaisesRegex(ValueError, message):
                self.parts.decode(json.dumps(edited).encode(), bad_blobs.__getitem__)
        # A v2 archive retains its original bytes until each owner changes.
        old_manifest, old_blobs = self.parts.encode(*source, layout={
            name: value for name, value in doc['parts'].items() if not name.endswith('.order')})
        self.assertEqual(json.loads(old_manifest)['version'], 2)
        old_hashes = json.loads(old_manifest)['parts']
        current, unchanged, _ = self.parts.encode_updates(*source, baseline=source, hashes=old_hashes)
        self.assertEqual((current, unchanged), (old_manifest, {}))
        old_source = self.parts.decode(old_manifest, old_blobs.__getitem__)
        candidate = deepcopy(old_source)
        candidate[0]['gear_projectors'][13009]._provider = deepcopy(gear._provider)
        migrated, writes, _ = self.parts.encode_updates(*candidate, baseline=old_source, hashes=old_hashes)
        self.assertEqual(set(json.loads(migrated)['equipment_pages']), {owner})
        reopened = self.parts.decode(migrated, (old_blobs | writes).__getitem__)
        self.assertEqual(reopened[0]['gear_projectors'][13009]._provider, gear._provider)

    def test_equipment_cross_page_alias_uses_whole_owner(self):
        from v5_server.business.h07_equipment import Projector

        shared = []
        gear = Projector({13009: {'equip_list': [
            {'equip_id': i, 'extra': shared} for i in (1, 90)]}})
        self.role['gear_projectors'][13009] = gear
        manifest, blobs = self.parts.encode(self.role, self.task)
        self.assertNotIn('equipment_pages', json.loads(manifest))
        restored, _ = self.parts.decode(manifest, blobs.__getitem__)
        rows = restored['gear_projectors'][13009]._provider['equip_list']
        self.assertIs(rows[0]['extra'], rows[1]['extra'])

    def test_new_page_lists_count_toward_incremental_node_limit(self):
        from v5_server.business.h07_equipment import Projector

        gear = Projector({13009: {'equip_list': [{'equip_id': 1}]}})
        self.role['gear_projectors'][13009] = gear
        source = self.role, self.task
        manifest, original = self.parts.encode(*source)
        updated = deepcopy(source)
        inventory = updated[0]['gear_projectors'][13009]._provider
        inventory['equip_list'] = [{'equip_id': 64 * i + 1} for i in range(32)]
        with patch('v5_server.business.h09_state_parts.MAX_NODES', 65):
            expected, _ = self.parts.encode(*updated)
            actual, writes, _ = self.parts.encode_updates(
                *updated, baseline=source, hashes=json.loads(manifest)['parts'])
        self.assertNotIn('equipment_pages', json.loads(expected))
        self.assertEqual(actual, expected)
        restored, _ = self.parts.decode(actual, (original | writes).__getitem__)
        self.assertEqual(restored['gear_projectors'][13009]._provider, inventory)

    def test_incremental_equipment_split_checks_aliases_hidden_in_new_or_borrowed_rows(self):
        from v5_server.business.h07_equipment import Projector
        from v5_server.business.h09_state_parts import EQUIPMENT_OWNERS

        gear = Projector({13009: {'equip_list': [
            {'equip_id': 1, 'extra': [1]}, {'equip_id': 90, 'extra': [2]}]}})
        self.role['gear_projectors'][13009] = gear
        source = self.role, self.task
        manifest, original = self.parts.encode(*source)
        hashes = json.loads(manifest)['parts']

        for borrowed in (False, True):
            with self.subTest(borrowed=borrowed):
                current = deepcopy(source)
                rows = current[0]['gear_projectors'][13009]._provider['equip_list']
                if borrowed:
                    rows[0] = gear._provider['equip_list'][0]
                self.parts.bind_borrowed_trees({id(rows[0]): rows[0]} if borrowed else {})
                rows[1]['extra'] = rows[0]['extra']
                changed, writes, _ = self.parts.encode_updates(*current, baseline=source, hashes=hashes)
                self.assertNotIn(EQUIPMENT_OWNERS[0], json.loads(changed).get('equipment_pages', {}))
                self.assertEqual(changed, self.parts.encode(*current)[0])
                restored, _ = self.parts.decode(changed, (original | writes).__getitem__)
                saved_rows = restored['gear_projectors'][13009]._provider['equip_list']
                self.assertIs(saved_rows[0]['extra'], saved_rows[1]['extra'])

    def test_shop_publishes_granted_inventory_once_then_restores_its_real_owner(self):
        from v5_server.business import h08_configured_shop as shop
        from v5_server.business.h07_gear_rpc import accept_provider_updates
        from v5_server.business.h09_state_parts import EQUIPMENT_OWNERS

        merchant = shop.Projector({20009: {'shop_item_list': []}})
        inventory = {'equip_list': [{'equip_id': 103}, {'equip_id': 4}]}
        merchant._provider_updates = {13009: inventory}
        owners = self.role['gear_projectors']
        owners[shop.REPLAY_KEY] = merchant
        accept_provider_updates(shop, merchant, owners)
        self.assertEqual(merchant._provider_updates, {})
        self.assertIsNot(owners[13009]._provider, inventory)
        manifest, blobs = self.parts.encode(self.role, self.task)
        self.assertEqual(json.loads(manifest)['equipment_pages'], {EQUIPMENT_OWNERS[0]: [0, 1]})
        restored, _ = self.parts.decode(manifest, blobs.__getitem__)
        published = restored['gear_projectors'][13009]
        self.assertEqual(published._command, 13009)
        self.assertEqual(published.render_into({})[13009], inventory)
        self.assertEqual(restored['gear_projectors'][shop.REPLAY_KEY]._provider_updates, {})

    def test_shared_task_fields_keep_legacy_identity_across_layout_transitions(self):
        from v5_server.business.h07_task_rewards import TaskProjector

        owner = TaskProjector({})
        owner._growth_seed_own = owner._growth_own = {'items': []}
        self.task['projector'] = owner
        v1, parts = self.parts.encode(self.role, self.task)
        self.assertEqual(json.loads(v1)['version'], 1)
        original = self.parts.decode(v1, parts.__getitem__)
        restored = original[1]['projector']
        self.assertIs(restored._growth_own, restored._growth_seed_own)
        separated = deepcopy(original)
        separated[1]['projector']._growth_own = deepcopy(restored._growth_own)
        v2, _, hashes = self.parts.encode_updates(*separated, baseline=original, hashes=json.loads(v1)['parts'])
        self.assertEqual(json.loads(v2)['version'], 2)
        back, changed, _ = self.parts.encode_updates(*original, baseline=separated, hashes=hashes)
        self.assertEqual(back, v1)
        self.assertEqual(changed, {'task.projector': parts['task.projector']})

    def test_cross_part_alias_rejected_but_same_part_preserved(self):
        leaf = [1]
        self.role['own'] = {'a': leaf, 'b': leaf}
        manifest, blobs = self.parts.encode(self.role, self.task)
        role, _ = self.parts.decode(manifest, blobs.__getitem__)
        self.assertIs(role['own']['a'], role['own']['b'])
        self.role['pictures']['x'] = leaf
        with self.assertRaisesRegex(ValueError, 'cross-alias'):
            self.parts.encode(self.role, self.task)

    def test_incremental_encode_reuses_only_equivalent_committed_parts(self):
        leaf = [1]
        borrowed = {'nested': leaf}
        self.role['own'] = {'borrowed': borrowed, 'also': leaf, 'signed': -0.0}
        baseline_manifest, baseline_parts = self.parts.encode(self.role, self.task)
        hashes = json.loads(baseline_manifest)['parts']
        self.parts.bind_borrowed_trees({id(borrowed): borrowed})
        candidate = deepcopy(self.role, {id(borrowed): borrowed, id(leaf): leaf})
        candidate['gear_projectors'][7]['x'] += 1
        with patch.object(self.parts.codec, 'encode', wraps=self.parts.codec.encode) as pack:
            manifest, changed, new_hashes = self.parts.encode_updates(
                candidate, deepcopy(self.task), baseline=(self.role, self.task), hashes=hashes)
        self.assertEqual(pack.call_count, 1)
        self.assertEqual((manifest, {**baseline_parts, **changed}), self.parts.encode(candidate, self.task))
        self.assertEqual(new_hashes, json.loads(manifest)['parts'])

        # Equal values with an alias broken inside a borrowed subtree must be encoded.
        candidate['own']['also'] = [1]
        manifest, changed, _ = self.parts.encode_updates(
            candidate, self.task, baseline=(self.role, self.task), hashes=hashes)
        self.assertIn('role.own', changed)
        self.assertEqual((manifest, {**baseline_parts, **changed}), self.parts.encode(candidate, self.task))
        self.assertFalse(self.parts.same_encoding([1, -0.0], [True, -0.0]))
        self.assertFalse(self.parts.same_encoding([1, -0.0], [1, 0.0]))
        candidate['pictures']['alias'] = borrowed
        with self.assertRaisesRegex(ValueError, 'cross-alias'):
            self.parts.encode_updates(candidate, self.task, baseline=(self.role, self.task), hashes=hashes)

    def test_borrowed_tree_shape_skips_scalars_but_rejects_unsupported_graphs(self):
        leaf = [1, 'value', None]
        root = {'scalar': 7, 'child': leaf}
        shape = self.parts._tree_shape(root)
        self.assertEqual(shape, (frozenset((id(root), id(leaf))), 2))

        cyclic = []
        cyclic.append(cyclic)
        self.assertIsNone(self.parts._tree_shape(cyclic))
        unsupported = {'child': bytearray(b'x')}
        self.assertIsNone(self.parts._tree_shape(unsupported))

    def test_only_used_immutable_roots_are_indexed_and_carried_forward(self):
        kept, replaced = [[1]], [[2]]
        with patch.object(self.parts, '_tree_shape', wraps=self.parts._tree_shape) as shape:
            self.parts.bind_borrowed_trees({id(value): value for value in (kept, replaced)})
            shape.assert_not_called()
            pieces = {'role.own': kept}
            self.parts._check_aliases(self.role, pieces, self.parts._borrowed_trees)
            self.parts.bind_borrowed_trees({id(kept): kept})
            self.parts._check_aliases(self.role, pieces, self.parts._borrowed_trees)
            shape.assert_called_once_with(kept)
            with self.assertRaisesRegex(ValueError, 'cross-alias'):
                self.parts._check_aliases(self.role, {**pieces, 'role.pictures': kept[0]},
                                          self.parts._borrowed_trees)
            self.parts.bind_borrowed_trees({})
            self.assertFalse(self.parts._borrowed_shapes)
            self.parts.bind_borrowed_trees({id(replaced): replaced}, warm=True)
            shape.assert_called_with(replaced)
            self.parts._check_aliases(self.role, {'role.own': replaced}, self.parts._borrowed_trees)
            self.assertEqual(shape.call_count, 2)

    def test_large_borrowed_layout_checks_all_aliases_even_after_reuse(self):
        left = [[n] for n in range(256)]
        right = [[n] for n in range(256)]
        shared = [left[0], *right[1:]]
        self.parts.bind_borrowed_trees({id(tree): tree for tree in (left, right, shared)})
        def check(pieces, *, reserved=()):
            self.parts._check_aliases(self.role, pieces, self.parts._borrowed_trees, reserved_ids=reserved)

        pieces = {'role.own': left, 'role.pictures': right}
        check(pieces)
        first = self.parts._alias_layouts['role'][1]
        check(dict(reversed(pieces.items())))
        self.assertIs(first, self.parts._alias_layouts['role'][1])
        check({'role.own': [left, left[0], shared]})  # overlap is legal within a part
        for elsewhere in (left, left[0], shared):
            with self.assertRaisesRegex(ValueError, 'cross-alias'):
                check({'role.own': left, 'role.pictures': elsewhere})
        with self.assertRaisesRegex(ValueError, 'cross-alias'):
            check(pieces, reserved=(id(right[1]),))
        with patch('v5_server.business.h09_state_parts.MAX_NODES', 514):
            check(pieces)
        with patch('v5_server.business.h09_state_parts.MAX_NODES', 513):
            with self.assertRaisesRegex(ValueError, 'node-limit'):
                check(pieces)
        with patch('v5_server.business.h09_state_parts.MAX_DEPTH', 2):
            check(pieces)
            with self.assertRaisesRegex(ValueError, 'depth-limit'):
                check({'role.own': [left]})

    def test_tuple_value_keys_and_trusted_external(self):
        key = (1, 'same')
        self.role['own'][key] = self.seed
        self.role['pictures'][key] = self.seed
        manifest, blobs = self.parts.encode(self.role, self.task)
        role, _ = self.parts.decode(manifest, blobs.__getitem__)
        self.assertIs(role['own'][key], self.seed)
        self.assertIs(role['pictures'][key], self.seed)
        self.role['own']['descendant'] = self.seed['deep']
        with self.assertRaisesRegex(ValueError, 'external-descendant'):
            self.parts.encode(self.role, self.task)

    def test_manifest_and_payload_are_validated(self):
        manifest, blobs = self.parts.encode(self.role, self.task)
        doc = json.loads(manifest)
        for mutate in (
            lambda d: d['parts'].pop('role.own'),
            lambda d: d['parts'].update({'role.evil': '0' * 64}),
            lambda d: d['gear_order'].reverse() or d['gear_order'].append('bad'),
        ):
            altered = deepcopy(doc)
            mutate(altered)
            with self.assertRaises(ValueError):
                self.parts.decode(json.dumps(altered).encode(), blobs.__getitem__)
        bad = dict(blobs)
        bad['role.own'] = b'bad'
        with self.assertRaisesRegex(ValueError, 'digest-mismatch'):
            self.parts.decode(manifest, bad.__getitem__)

    def test_captured_task_detaches_merged_chapter_and_resource_seed_rows(self):
        from v5_server.business.h07_gear_rpc import with_chapter_progress
        from v5_server.business.h07_task_rewards import TaskProjector
        records = [
            {'command': 24009, 'values': {'user_chapter_list': [{'id': 1010001, 'clear_times': 1}]}},
            {'command': 24009, 'values': {'user_chapter_list': [{'id': 1010002, 'clear_times': 3}]}},
            {'command': 25009, 'values': {'daily_battle_list': [{'id': 2010101, 'clear_times': 2}]}},
        ]
        merged = with_chapter_progress({}, records)
        self.assertIs(merged[24009]['user_chapter_list'][0],
                      records[0]['values']['user_chapter_list'][0])
        owner = TaskProjector(merged)
        self.assertNotIn(0, owner._growth_values)
        self.assertEqual(owner.tasks, {})  # No fresh-only rows or progress inferred.
        self.assertEqual(owner._growth_values, merged)
        for command, field in ((24009, 'user_chapter_list'), (25009, 'daily_battle_list')):
            self.assertIsNot(owner._growth_values[command][field][0], merged[command][field][0])
        externals = {'protocol_codec': Codec.__new__(Codec)}
        externals.update({f'seed:{index}:{row["command"]}': row['values']
                          for index, row in enumerate(records)})
        parts = StateParts(StateCodec(externals=externals))
        self.role['task_projector'] = owner
        manifest, blobs = parts.encode(self.role, self.task)
        restored, _ = parts.decode(manifest, blobs.__getitem__)
        self.assertEqual(restored['task_projector']._growth_values, merged)
        owner._growth_values[24009]['user_chapter_list'][0]['clear_times'] = 9
        self.assertEqual(records[0]['values']['user_chapter_list'][0]['clear_times'], 1)


if __name__ == '__main__':
    unittest.main()
