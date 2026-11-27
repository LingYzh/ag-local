"""Versioned closed checkpoint DTO contracts. Changes require a codec-version review.

Types are exact Python types, never subclass checks. Required fields and allowed
optional fields are explicit. Runtime values outside this contract fail closed.
"""

SCHEMA_VERSION = 20
# Semantic DTO version, separate from unrelated source/logging changes.
CONTRACTS = {'v5_server.business.h07_astrolabe.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h07_battle_target.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h07_chips.Projector': [{'_provider': ('NoneType', 'dict'),
                                          '_mimir_loadouts': ('dict',)}, ('_provider',)],
 'v5_server.business.h07_equipment.Projector': [{'_consumed_equip_ids': ('tuple',),
                                                 '_discarded_exp': ('int',),
                                                 '_provider': ('NoneType', 'dict'),
                                                 '_response': ('NoneType', 'dict')},
                                                ('_consumed_equip_ids',
                                                 '_discarded_exp',
                                                 '_provider',
                                                 '_response')],
 'v5_server.business.h07_equipment_enchant.Projector': [{'_provider': ('NoneType', 'dict'),
                                                         '_response': ('NoneType', 'dict')},
                                                        ('_provider', '_response')],
 'v5_server.business.h07_equipment_plans.Projector': [{'_provider': ('NoneType', 'dict'),
                                                       '_response': ('NoneType', 'dict')},
                                                      ('_provider', '_response')],
 'v5_server.business.h07_formations.Projector': [{'_provider': ('NoneType', 'dict'),
                                                  '_response': ('NoneType', 'dict')},
                                                 ('_provider', '_response')],
 'v5_server.business.h07_gear_rpc._GrantedProvider': [{'_command': ('int',),
                                                       '_provider': ('NoneType', 'dict')},
                                                      ('_command', '_provider')],
 'v5_server.business.h07_hero_fragment_exchange.Projector': [{'_provider': ('NoneType', 'dict'),
                                                             '_provider_updates': ('dict',)},
                                                             ('_provider',)],
 'v5_server.business.h07_local_resources.ResourceProjector': [{'_anchor': ('int',),
                                                               '_daily_key': ('int',),
                                                               '_last_timestamp': ('int',),
                                                               '_records': ('dict',),
                                                               '_weekly_key': ('int',)},
                                                              ('_anchor',
                                                               '_daily_key',
                                                               '_last_timestamp',
                                                               '_records',
                                                               '_weekly_key')],
 'v5_server.business.h07_mail_attachments.MailProjector': [{'_catalog': ('NavigationCatalog',),
                                                            '_claimed': ('PersistentSetView', 'set'),
                                                            '_deleted': ('PersistentSetView', 'set'),
                                                            '_values': ('dict',)},
                                                           ('_catalog', '_claimed', '_deleted', '_values')],
 'v5_server.business.h07_mimir_plans.Projector': [{'_provider': ('NoneType', 'dict'),
                                                   '_response': ('NoneType', 'dict')},
                                                  ('_provider', '_response')],
 'v5_server.business.h07_navigation.NavigationCatalog': [{'_backhome_details': ('BackhomeDetailsCatalog','NoneType'),
                                                          '_capture_sha256': ('str','NoneType'),
                                                          '_codec': ('Codec',),
                                                          '_collect_details': ('dict',),
                                                          '_decoded_sha256': ('str','NoneType'),
                                                          '_details': ('dict',),
                                                          '_inbox': ('dict',),
                                                          '_initial_mail_reads': ('frozenset',),
                                                          '_mail_ids': ('frozenset',),
                                                          '_sha256': ('str',),
                                                          '_wire_perpetual_mail_ids': ('frozenset',)},
                                                         ('_backhome_details',
                                                          '_capture_sha256',
                                                          '_codec',
                                                          '_collect_details',
                                                          '_decoded_sha256',
                                                          '_details',
                                                          '_inbox',
                                                          '_initial_mail_reads',
                                                          '_mail_ids',
                                                          '_sha256',
                                                          '_wire_perpetual_mail_ids')],
 'v5_server.business.h07_passport.PassportProjector': [{'_weekly_state': ('dict',),
                                                        'enabled': ('bool',),
                                                        'providers': ('frozenset',),
                                                        'receive_info': ('list',),
                                                        'status': ('dict',),
                                                        'weekly_gain_exp': ('int',),
                                                        'xp_balance': ('int',)},
                                                       ('enabled',
                                                        'providers',
                                                        'receive_info',
                                                        'status',
                                                        'weekly_gain_exp',
                                                        'xp_balance')],
 'v5_server.business.h07_servant_exchange.Projector': [{'_provider': ('NoneType', 'dict'),
                                                        '_provider_updates': ('dict',),
                                                        '_response': ('NoneType', 'dict')},
                                                       ('_provider', '_provider_updates', '_response')],
 'v5_server.business.h07_servants.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h07_station.Projector': [{'_daily_key': ('NoneType', 'str'),
                                               '_last_timestamp': ('NoneType', 'int'),
                                               '_provider': ('NoneType', 'dict'),
                                               '_response': ('NoneType', 'dict'),
                                               '_weekly_key': ('NoneType', 'str')},
                                              ('_daily_key',
                                               '_last_timestamp',
                                               '_provider',
                                               '_response',
                                               '_weekly_key')],
 'v5_server.business.h07_station_shop.ShopProjector': [{'_anchor': ('int',),
                                                        '_currency_provider': ('dict',),
                                                        '_has_currency_provider': ('bool',),
                                                        '_has_material_provider': ('bool',),
                                                        '_last_timestamp': ('int',),
                                                        '_shop_provider': ('dict',)},
                                                       ('_anchor',
                                                        '_currency_provider',
                                                        '_has_currency_provider',
                                                        '_has_material_provider',
                                                        '_last_timestamp',
                                                        '_shop_provider')],
 'v5_server.business.h07_task_rewards.TaskProjector': [{'_gear_projectors': ('dict',),
                                                        '_growth_own': ('NoneType', 'dict'),
                                                        '_growth_seed_own': ('NoneType', 'dict'),
                                                        '_growth_values': ('dict',),
                                                        '_station_experience': ('NoneType', 'int'),
                                                        'anchor': ('NoneType', 'int'),
                                                        'current_epoch': ('NoneType', 'date'),
                                                        'current_week_epoch': ('NoneType', 'date'),
                                                        'point1': ('NoneType', 'dict'),
                                                        'point3': ('NoneType', 'dict'),
                                                        'tasks': ('dict',),
                                                        'total_exp': ('NoneType', 'int'),
                                                        'user_level': ('NoneType', 'int')},
                                                       ('_gear_projectors',
                                                        '_growth_own',
                                                        '_growth_seed_own',
                                                        '_growth_values',
                                                        '_station_experience',
                                                        'anchor',
                                                        'current_epoch',
                                                        'current_week_epoch',
                                                        'point1',
                                                        'point3',
                                                        'tasks',
                                                        'total_exp',
                                                        'user_level')],
 'v5_server.business.h07_trust_exchange.Projector': [{'_cycle_day': ('int',),
                                                      '_last_advance': ('int',),
                                                      '_provider': ('NoneType', 'dict'),
                                                      '_seed_timestamp': ('int',),
                                                      '_uses': ('dict',)},
                                                     ('_cycle_day',
                                                      '_last_advance',
                                                      '_provider',
                                                      '_seed_timestamp',
                                                      '_uses')],
 'v5_server.business.h07_weapon_modules.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h08_accumulate_sign.Projector': [{'_provider': ('NoneType', 'dict'),
                                                       '_response': ('NoneType', 'dict')},
                                                      ('_provider', '_response')],
 'v5_server.business.h08_achievement.Projector': [{'_provider': ('NoneType', 'dict'),
                                                   '_provider_updates': ('dict',),
                                                   '_response': ('NoneType', 'dict')},
                                                  ('_provider', '_provider_updates', '_response')],
 'v5_server.business.h08_activity_point_rewards.Projector': [{'_provider': ('NoneType', 'dict'),
                                                              '_response': ('NoneType', 'dict')},
                                                             ('_provider', '_response')],
 'v5_server.business.h08_backhome_details.BackhomeDetailsCatalog': [{'_canteen_ids': ('frozenset',),
                                                                    '_fresh': ('bool',),
                                                                     '_capture_sha256': ('str', 'NoneType'),
                                                                     '_codec': ('Codec',),
                                                                     '_decoded_sha256': ('str', 'NoneType'),
                                                                     '_details': ('dict',),
                                                                     '_dorm_ids': ('frozenset',),
                                                                     '_layout_furniture_ids': ('frozenset',),
                                                                     '_sha256': ('str',)},
                                                                    ('_canteen_ids',
                                                                     '_capture_sha256',
                                                                     '_codec',
                                                                     '_decoded_sha256',
                                                                     '_details',
                                                                     '_dorm_ids',
                                                                     '_layout_furniture_ids',
                                                                     '_sha256')],
 'v5_server.business.h08_battle_preferences.Projector': [{'_provider': ('NoneType', 'dict'),
                                                          '_response': ('NoneType', 'dict')},
                                                         ('_provider', '_response')],
 'v5_server.business.h08_canteen_business.Projector': [{'_accruing': ('int',),
                                                        '_active': ('bool',),
                                                        '_anchor': ('int',),
                                                        '_bank_phase': ('int',),
                                                        '_business': ('dict',),
                                                        '_careers': ('list',),
                                                        '_changed': ('bool',),
                                                        '_clock': ('int',),
                                                        '_foods': ('list',),
                                                        '_human_state': ('NoneType', 'dict'),
                                                        '_menu': ('list',),
                                                        '_operation_changed': ('bool',),
                                                        '_phases': ('dict',),
                                                        '_provider': ('NoneType', 'dict'),
                                                        '_response': ('NoneType', 'dict'),
                                                        '_response_wallet': ('NoneType', 'int'),
                                                        '_rich': ('dict',)},
                                                       ('_accruing',
                                                        '_active',
                                                        '_anchor',
                                                        '_bank_phase',
                                                        '_business',
                                                        '_careers',
                                                        '_changed',
                                                        '_clock',
                                                        '_foods',
                                                        '_menu',
                                                        '_operation_changed',
                                                        '_phases',
                                                        '_provider',
                                                        '_response',
                                                        '_response_wallet',
                                                        '_rich')],
 'v5_server.business.h08_canteen_claim.Projector': [{'_cycle_day': ('int',),
                                                     '_recovery_state': ('dict',),
                                                     '_fatigue': ('dict',),
                                                     '_feed': ('dict',),
                                                     '_notifications': ('list',),
                                                     '_provider': ('NoneType', 'dict'),
                                                     '_reserves': ('dict',),
                                                     '_reset_by_room_pos': ('dict',),
                                                     '_response': ('NoneType', 'dict')},
                                                    ('_cycle_day',
                                                     '_fatigue',
                                                     '_feed',
                                                     '_notifications',
                                                     '_provider',
                                                     '_reserves',
                                                     '_reset_by_room_pos',
                                                     '_response')],
 'v5_server.business.h08_captured_selections.Projector': [{'_provider': ('NoneType', 'dict'),
                                                           '_provider_updates': ('dict',),
                                                           '_response': ('NoneType', 'dict')},
                                                          ('_provider', '_provider_updates', '_response')],
 'v5_server.business.h08_chapter_rewards.Projector': [{'_provider': ('NoneType', 'dict'),
                                                       '_response': ('NoneType', 'dict')},
                                                      ('_provider', '_response')],
 'v5_server.business.h08_combo_skill_upgrade.Projector': [{'_provider': ('NoneType', 'dict'),
                                                           '_response': ('NoneType', 'dict')},
                                                          ('_provider', '_response')],
 'v5_server.business.h08_configured_shop.Projector': [{'_grant_sources': ('dict',),
                                                       '_grant_wallet_rewards': ('dict',),
                                                       '_last_advance': ('int',),
                                                       '_main_rewards': ('list',),
                                                       '_notifications': ('list',),
                                                       '_period_keys': ('dict',),
                                                       '_provider': ('NoneType', 'dict'),
                                                       '_provider_updates': ('dict',),
                                                       '_seed_timestamp': ('int',),
                                                       '_shop_ids': ('set',)},
                                                      ('_grant_sources',
                                                       '_grant_wallet_rewards',
                                                       '_last_advance',
                                                       '_notifications',
                                                       '_period_keys',
                                                       '_provider',
                                                       '_provider_updates',
                                                       '_seed_timestamp',
                                                       '_shop_ids')],
 'v5_server.business.h08_daily_shop.Projector': [{'_cycle_day': ('NoneType', 'date'),
                                                  '_grant_notifications': ('list',),
                                                  '_last_advance': ('int',),
                                                  '_provider': ('NoneType', 'dict'),
                                                  '_provider_updates': ('dict',),
                                                  '_seed_next_refresh': ('int',),
                                                  '_seed_refresh_times': ('int',),
                                                  '_seed_timestamp': ('int',),
                                                  '_wallet_rewards': ('dict',),
                                                  '_wallet_sources': ('dict',)},
                                                 ('_cycle_day',
                                                  '_last_advance',
                                                  '_provider',
                                                  '_seed_next_refresh',
                                                  '_seed_refresh_times',
                                                  '_seed_timestamp')],
 'v5_server.business.h08_dance_sequences.Projector': [{'_delete_positions': ('set',),
                                                       '_provider': ('NoneType', 'dict')},
                                                      ('_delete_positions', '_provider')],
 'v5_server.business.h08_diamond_exchange.Projector': [{'_provider': ('NoneType', 'dict'),
                                                        '_response': ('NoneType', 'dict')},
                                                       ('_provider', '_response')],
 'v5_server.business.h08_dorm_layout.Projector': [{'_layouts_by_room': ('dict',),
                                                   '_provider': ('NoneType', 'dict')},
                                                  ('_layouts_by_room', '_provider')],
 'v5_server.business.h08_dorm_preferences.Projector': [{'_base_provider': ('NoneType', 'dict'),
                                                        '_dorm_state': ('dict',),
                                                        '_provider_updates': ('dict',),
                                                        '_lock_by_hero': ('dict',),
                                                        '_provider': ('NoneType', 'dict'),
                                                        '_skin_by_hero': ('dict',)},
                                                       ('_base_provider',
                                                        '_lock_by_hero',
                                                        '_provider',
                                                        '_skin_by_hero')],
 'v5_server.business.h08_draw_queries.Projector': [{'_provider': ('NoneType', 'dict'),
                                                    '_draw_groups': ('dict',),
                                                    '_draw_history_counts': ('dict',),
                                                    '_draw_history': ('dict', 'PersistentMapView'),
                                                    '_draw_pending': ('NoneType', 'dict'),
                                                    '_provider_updates': ('dict',),
                                                    '_notifications': ('list',),
                                                    '_response': ('NoneType', 'dict'),
                                                    '_grant_sources': ('dict',)}, ('_provider',)],
 'v5_server.business.h08_equip_battles.Projector': [{'_provider': ('NoneType', 'dict'),
                                                     '_provider_updates': ('dict',),
                                                     '_reserved_ids': ('PersistentSetView', 'set'),
                                                     '_response': ('NoneType', 'dict'),
                                                     '_settled_battles': ('PersistentMapView', 'dict')},
                                                    ('_provider',
                                                     '_provider_updates',
                                                     '_reserved_ids',
                                                     '_response',
                                                     '_settled_battles')],
 'v5_server.business.h08_equipment_decompose.Projector': [{'_provider': ('NoneType', 'dict'),
                                                           '_response': ('NoneType', 'dict')},
                                                          ('_provider', '_response')],
 'v5_server.business.h08_expired_materials.Projector': [{'_provider': ('NoneType', 'dict'),
                                                         '_response': ('NoneType', 'dict')},
                                                        ('_provider', '_response')],
 'v5_server.business.h08_gm.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h08_hall_interaction.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h08_hero_trial.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h08_idol_pve.Projector': [{'_changed': ('bool',),
                                                '_daily_state': ('dict',),
                                                '_pending': ('NoneType', 'dict'),
                                                '_provider': ('NoneType', 'dict'),
                                                '_provider_updates': ('dict',),
                                                '_response': ('NoneType', 'dict')},
                                               ('_changed', '_pending', '_provider', '_response')],
 'v5_server.business.h08_item_exchange.Projector': [{'_provider': ('NoneType', 'dict'),
                                                     '_response': ('NoneType', 'dict')},
                                                    ('_provider', '_response')],
 'v5_server.business.h08_item_use.Projector': [{'_grant_sources': ('dict',),
                                                '_timed_batches': ('dict',),
                                                '_timed_entitlements': ('dict',),
                                                '_expiry_watermark': ('int',),
                                                '_next_timed_batch_id': ('int',),
                                                '_notifications': ('list',),
                                                '_provider': ('NoneType', 'dict'),
                                                '_provider_updates': ('dict',),
                                                '_response': ('NoneType', 'dict')},
                                               ('_grant_sources',
                                                '_notifications',
                                                '_provider',
                                                '_provider_updates',
                                                '_response')],
 'v5_server.business.h08_joint_rotation.Projector': [{'_cycle_day': ('NoneType', 'int'),
                                                      '_last_advance': ('int',),
                                                      '_provider': ('NoneType', 'dict'),
                                                      '_provider_updates': ('dict',),
                                                      '_provider_valid': ('bool',),
                                                      '_response': ('NoneType', 'dict'),
                                                      '_settled_battles': ('PersistentMapView', 'dict')},
                                                     ('_cycle_day',
                                                      '_last_advance',
                                                      '_provider',
                                                      '_provider_updates',
                                                      '_provider_valid',
                                                      '_response',
                                                      '_settled_battles')],
 'v5_server.business.h08_letter_read_marks.Projector': [{'_provider': ('NoneType', 'dict'),
                                                         '_read_ids': ('set',)},
                                                        ('_provider', '_read_ids')],
 'v5_server.business.h08_loading_preferences.Projector': [{'_provider': ('NoneType', 'dict'),
                                                           '_touched': ('bool',)},
                                                          ('_provider', '_touched')],
 'v5_server.business.h08_month_card_tip.Projector': [{'_provider': ('NoneType', 'dict'),
                                                      '_last_claim_day': ('NoneType', 'str'),
                                                      '_grant_sources': ('dict',),
                                                      '_response': ('NoneType', 'dict')},
                                                     ('_provider',)],
 'v5_server.business.h08_newbie_level_rewards.Projector': [{'_grant_notifications': ('list',),
                                                            '_notifications': ('list',),
                                                            '_provider': ('NoneType', 'dict'),
                                                            '_provider_updates': ('dict',),
                                                            '_received_levels': ('NoneType',),
                                                            '_response': ('NoneType', 'dict'),
                                                            '_touched': ('bool',)},
                                                           ('_grant_notifications',
                                                            '_notifications',
                                                            '_provider',
                                                            '_provider_updates',
                                                            '_received_levels',
                                                            '_response',
                                                            '_touched')],
 'v5_server.business.h08_normal_guides.Projector': [{'_finished_ids': ('list',),
                                                     '_provider': ('NoneType', 'dict'),
                                                     '_response': ('NoneType', 'dict')},
                                                    ('_finished_ids', '_provider', '_response')],
 'v5_server.business.h08_oath_story_reads.Projector': [{'_provider': ('NoneType', 'dict'),
                                                        '_oath_state': ('dict',),
                                                        '_provider_updates': ('dict',),
                                                        '_read_ids': ('dict',)},
                                                       ('_provider', '_read_ids')],
 'v5_server.business.h08_polyhedron_redpoint.Projector': [{'_provider': ('NoneType', 'dict')},
                                                          ('_provider',)],
 'v5_server.business.h08_profile.Projector': [{'_provider': ('NoneType', 'dict'),
                                               '_response': ('NoneType', 'dict')},
                                              ('_provider', '_response')],
 'v5_server.business.h08_race_collect.Projector': [{'_provider': ('NoneType', 'dict'),
                                                    '_response': ('NoneType', 'dict')},
                                                   ('_provider', '_response')],
 'v5_server.business.h08_recharge_rewards.Projector': [{'_grant_notifications': ('list',),
                                                        '_notifications': ('list',),
                                                        '_provider': ('NoneType', 'dict'),
                                                        '_provider_updates': ('dict',),
                                                        '_response': ('NoneType', 'dict'),
                                                        '_touched_fields': ('set',),
                                                        '_wallet_rewards': ('dict',),
                                                        '_wallet_sources': ('dict',)},
                                                       ('_grant_notifications',
                                                        '_notifications',
                                                        '_provider',
                                                        '_provider_updates',
                                                        '_response',
                                                        '_touched_fields',
                                                        '_wallet_rewards',
                                                        '_wallet_sources')],
 'v5_server.business.h08_relation_story_rewards.Projector': [{'_provider': ('NoneType', 'dict'),
                                                              '_response': ('NoneType', 'dict')},
                                                             ('_provider', '_response')],
 'v5_server.business.h08_resource_battles.Projector': [{'_provider': ('NoneType', 'dict'),
                                                        '_provider_updates': ('dict',),
                                                        '_response': ('NoneType', 'dict'),
                                                        '_settled_battles': ('PersistentMapView', 'dict')},
                                                       ('_provider',
                                                        '_provider_updates',
                                                        '_response',
                                                        '_settled_battles')],
 'v5_server.business.h08_rogue_collection.Projector': [{'_provider': ('NoneType', 'dict'),
                                                        '_view_ids': ('list',)},
                                                       ('_provider', '_view_ids')],
 'v5_server.business.h08_seizure_rewards.Projector': [{'_provider': ('NoneType', 'dict'),
                                                       '_response': ('NoneType', 'dict'),
                                                       '_score_day': ('int',),
                                                       '_settled_battles': ('PersistentMapView', 'dict')},
                                                      ('_provider',
                                                       '_response',
                                                       '_score_day',
                                                       '_settled_battles')],
 'v5_server.business.h08_shop_read_marks.Projector': [{'_provider': ('NoneType', 'dict'),
                                                       '_read_shops': ('set',)},
                                                      ('_provider', '_read_shops')],
 'v5_server.business.h08_skin_story_rewards.Projector': [{'_provider': ('NoneType', 'dict'),
                                                          '_response': ('NoneType', 'dict')},
                                                         ('_provider', '_response')],
 'v5_server.business.h08_story_chat.Projector': [{'_provider': ('NoneType', 'dict'),
                                                  '_response': ('NoneType', 'dict')},
                                                 ('_provider', '_response')],
 'v5_server.business.h08_story_replay.Projector': [{'_fatigue_dirty': ('bool',),
                                                    '_fatigue_provider': ('NoneType', 'dict'),
                                                    '_provider': ('NoneType', 'dict'),
                                                    '_provider_updates': ('dict',),
                                                    '_response': ('NoneType', 'dict'),
                                                    '_settled_battles': ('PersistentMapView', 'dict')},
                                                   ('_fatigue_dirty',
                                                    '_fatigue_provider',
                                                    '_provider',
                                                    '_provider_updates',
                                                    '_response',
                                                    '_settled_battles')],
 'v5_server.business.h08_transition.Projector': [{'_provider': ('NoneType', 'dict')}, ('_provider',)],
 'v5_server.business.h08_unclaimed_tips.Projector': [{'_initialized_ids': ('set',),
                                                      '_provider': ('NoneType', 'dict'),
                                                      '_provider_updates': ('dict',),
                                                      '_read_ids': ('set',),
                                                      '_response': ('NoneType', 'dict')},
                                                     ('_initialized_ids',
                                                      '_provider',
                                                      '_provider_updates',
                                                      '_read_ids',
                                                      '_response')],
 'v5_server.business.h08_weekly_mode_rules.Projector': [{'_paid_points': ('set',),
                                                         '_paid_points_101': ('set',),
                                                         '_advance_states': ('dict',),
                                                         '_normal_state': ('dict', 'NoneType'),
                                                         '_attempt_generation': ('dict',),
                                                         '_period_state': ('dict',),
                                                         '_provider': ('NoneType', 'dict'),
                                                         '_provider_updates': ('dict',),
                                                         '_response': ('NoneType', 'dict')},
                                                        ('_paid_points',
                                                         '_provider',
                                                         '_provider_updates',
                                                         '_response')],
 'v5_server.business.h08_chapter19_map.Projector': [{'_provider': ('NoneType', 'dict'), '_state': ('dict',)}, ('_provider',)],
 'v5_server.business.h08_chapter_v2_map.Projector': [{'_provider': ('NoneType', 'dict'), '_state': ('dict',)}, ('_provider',)],
 'v5_server.business.h08_weekly_read_marks.Projector': [{'_cleared_provider_commands': ('set',),
                                                         '_provider': ('NoneType', 'dict'),
                                                         '_provider_cache': ('dict',),
                                                         '_provider_updates': ('dict',),
                                                         '_response': ('NoneType', 'dict')},
                                                        ('_cleared_provider_commands',
                                                         '_provider',
                                                         '_provider_cache',
                                                         '_provider_updates',
                                                         '_response')]}


# The v1 shape is a closed historical contract, derived only by the reviewed
# additive field change above. Its hash is checked before any old DTO is read;
# a future schema edit cannot silently broaden this compatibility relation.
from copy import deepcopy as _deepcopy
from hashlib import sha256 as _sha256
import json as _json

V1_FINGERPRINT = '58a48b71d2c106c3c8fcfc96173455a04e5205a62f570e14ef4c67aef129810a'
CONTRACTS['v5_server.business.h09_hero_appearance.Projector'] = [
    {'_provider': ('NoneType',), '_provider_updates': ('dict',)}, ('_provider', '_provider_updates')]
CONTRACTS['v5_server.business.h09_resident_music.Projector'] = [
    {'_provider': ('dict',), '_claimed': ('PersistentSetView', 'set'), '_unknown_claims': ('set',),
     '_completed': ('set',), '_provider_updates': ('dict',), '_response': ('dict',),
     '_notifications': ('list',), '_changed': ('bool',)},
    ('_provider', '_claimed', '_unknown_claims', '_completed', '_provider_updates',
     '_response', '_notifications', '_changed')]
CONTRACTS['v5_server.business.h09_warchess.Projector'] = [
    {'_provider': ('dict',), '_next_run': ('int',), '_run': ('NoneType','dict'), '_fresh': ('bool',),
     '_response': ('dict',), '_notifications': ('list',), '_claims': ('list',), '_rewards': ('list',),
     '_changed': ('bool',), '_provider_updates': ('dict',)},
    ('_provider','_next_run','_run','_fresh','_response','_notifications','_claims','_rewards',
     '_changed','_provider_updates')]
CONTRACTS['v5_server.business.h09_newbie_sign.Projector'] = [
    {'_provider': ('NoneType',), '_provider_updates': ('dict',), '_response': ('dict',), '_notifications': ('list',)},
    ('_provider','_provider_updates','_response','_notifications')]
CONTRACTS['v5_server.business.h09_polyhedron_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_fresh': ('bool',), '_state': ('NoneType','dict'),
     '_provider_updates': ('dict',), '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_fresh','_state','_provider_updates','_effects','_changed')]
CONTRACTS_V1 = _deepcopy(CONTRACTS)
CONTRACTS['v5_server.business.h09_pinball_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_fresh': ('bool',), '_state': ('NoneType','dict'),
     '_provider_updates': ('dict',), '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_fresh','_state','_provider_updates','_effects','_changed')]
CONTRACTS_V2 = _deepcopy(CONTRACTS)
V2_FINGERPRINT = 'f61147d5c980a538cc0e0af5c78e758033d41902613c7351a2e362e66fc402cf'
if _sha256(_json.dumps([2,CONTRACTS_V2],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V2_FINGERPRINT:
    raise RuntimeError('checkpoint-v2-contract-review-required')
CONTRACTS['v5_server.business.h09_rogueteam_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_points_provider': ('NoneType','dict'),
     '_fresh': ('bool',), '_state': ('NoneType','dict'), '_provider_updates': ('dict',),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_points_provider','_fresh','_state','_provider_updates','_effects','_changed')]
CONTRACTS_V1['v5_server.business.h07_passport.PassportProjector'][0].pop('_weekly_state')
CONTRACTS_V1.pop('v5_server.business.h09_hero_appearance.Projector')
CONTRACTS_V1.pop('v5_server.business.h09_resident_music.Projector')
CONTRACTS_V1.pop('v5_server.business.h09_warchess.Projector')
CONTRACTS_V1.pop('v5_server.business.h09_newbie_sign.Projector')
CONTRACTS_V1.pop('v5_server.business.h09_polyhedron_projector.Projector')
CONTRACTS_V1['v5_server.business.h08_idol_pve.Projector'][0].pop('_provider_updates')
CONTRACTS_V1['v5_server.business.h08_idol_pve.Projector'][0].pop('_daily_state')
CONTRACTS_V1['v5_server.business.h08_idol_pve.Projector'][0]['_pending'] = ('NoneType',)
CONTRACTS_V1['v5_server.business.h08_canteen_claim.Projector'][0].pop('_recovery_state')
CONTRACTS_V1['v5_server.business.h08_canteen_business.Projector'][0].pop('_human_state')
for _field in ('_last_claim_day', '_grant_sources'):
    CONTRACTS_V1['v5_server.business.h08_month_card_tip.Projector'][0].pop(_field)
CONTRACTS_V1.pop('v5_server.business.h08_chapter19_map.Projector')
CONTRACTS_V1.pop('v5_server.business.h08_chapter_v2_map.Projector')
CONTRACTS_V1['v5_server.business.h08_backhome_details.BackhomeDetailsCatalog'][0].pop('_fresh')
CONTRACTS_V1['v5_server.business.h08_backhome_details.BackhomeDetailsCatalog'][0]['_capture_sha256'] = ('str',)
CONTRACTS_V1['v5_server.business.h08_backhome_details.BackhomeDetailsCatalog'][0]['_decoded_sha256'] = ('str',)
for _field in ('_dorm_state','_provider_updates'):
    CONTRACTS_V1['v5_server.business.h08_dorm_preferences.Projector'][0].pop(_field)
for _field in ('_draw_groups','_draw_history_counts','_draw_history','_draw_pending',
               '_provider_updates','_notifications','_response','_grant_sources'):
    CONTRACTS_V1['v5_server.business.h08_draw_queries.Projector'][0].pop(_field)
CONTRACTS_V1['v5_server.business.h08_weekly_mode_rules.Projector'][0].pop('_period_state')
CONTRACTS_V1['v5_server.business.h08_weekly_mode_rules.Projector'][0].pop('_paid_points_101')
CONTRACTS_V1['v5_server.business.h08_weekly_mode_rules.Projector'][0].pop('_advance_states')
CONTRACTS_V1['v5_server.business.h08_weekly_mode_rules.Projector'][0].pop('_normal_state')
CONTRACTS_V1['v5_server.business.h08_weekly_mode_rules.Projector'][0].pop('_attempt_generation')
CONTRACTS_V1['v5_server.business.h07_chips.Projector'][0].pop('_mimir_loadouts')
CONTRACTS_V1['v5_server.business.h07_hero_fragment_exchange.Projector'][0].pop('_provider_updates')
for _field in ('_timed_batches','_timed_entitlements','_expiry_watermark','_next_timed_batch_id'):
    CONTRACTS_V1['v5_server.business.h08_item_use.Projector'][0].pop(_field)
for _field in ('_oath_state','_provider_updates'):
    CONTRACTS_V1['v5_server.business.h08_oath_story_reads.Projector'][0].pop(_field)
if _sha256(_json.dumps([1,CONTRACTS_V1],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V1_FINGERPRINT:
    raise RuntimeError('checkpoint-v1-contract-review-required')

# Freeze the exact schema 3 reader before extending the WeeklyMode Projector
# contract. Its fingerprint prevents future edits from broadening old headers.
CONTRACTS_V3 = _deepcopy(CONTRACTS)
V3_FINGERPRINT = '312c118cb74f4340a0056b49571dac9421a2882ee56cb59c5c85b2121abaf4f1'
if _sha256(_json.dumps([3,CONTRACTS_V3],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V3_FINGERPRINT:
    raise RuntimeError('checkpoint-v3-contract-review-required')

# Schema 4 adds an optional persisted state field. It is deliberately absent
# from CONTRACTS_V3, CONTRACTS_V2, and CONTRACTS_V1.
CONTRACTS['v5_server.business.h08_weekly_mode_rules.Projector'][0]['_dream_normal_state'] = ('dict','NoneType')

# The exact schema4 reader remains closed when adding the Ash current state.
CONTRACTS_V4 = _deepcopy(CONTRACTS)
V4_FINGERPRINT = 'be0b08ffd44cdfb5b68df415ff653ced19f3b1a297a9febb626583a335c9cb9d'
if _sha256(_json.dumps([4,CONTRACTS_V4],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V4_FINGERPRINT:
    raise RuntimeError('checkpoint-v4-contract-review-required')
CONTRACTS['v5_server.business.h09_ash_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_notices_provider': ('NoneType','dict'),
     '_fresh': ('bool',), '_state': ('NoneType','dict'), '_provider_updates': ('dict',),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_notices_provider','_fresh','_state','_provider_updates','_effects','_changed')]

# Schema5 is frozen before adding the independently bounded Skuld state.
CONTRACTS_V5 = _deepcopy(CONTRACTS)
V5_FINGERPRINT = 'e3b1bbddfe86a506b880f04b253719bd286b03416ab7b89bbe89e7409175817c'
if _sha256(_json.dumps([5,CONTRACTS_V5],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V5_FINGERPRINT:
    raise RuntimeError('checkpoint-v5-contract-review-required')
CONTRACTS['v5_server.business.h09_skuld_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_archives_provider': ('NoneType','dict'),
     '_fresh': ('bool',), '_state': ('NoneType','dict'), '_provider_updates': ('dict',),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_archives_provider','_fresh','_state','_provider_updates','_effects','_changed')]

# Preserve the exact schema6 reader before adding Osiris' separate point state.
CONTRACTS_V6 = _deepcopy(CONTRACTS)
V6_FINGERPRINT = '7ac51c8c8a9f520513e677f7de229ccde6be7c99d3a60967c5a74368eb1bccc5'
if _sha256(_json.dumps([6,CONTRACTS_V6],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V6_FINGERPRINT:
    raise RuntimeError('checkpoint-v6-contract-review-required')
CONTRACTS['v5_server.business.h09_osiris_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_points_provider': ('NoneType','dict'),
     '_fresh': ('bool',), '_state': ('NoneType','dict'), '_provider_updates': ('dict',),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_points_provider','_fresh','_state','_provider_updates','_effects','_changed')]

# Freeze the exact schema7 reader before adding modern newbie's detached claims
# projector. Older headers must never inherit this new class contract.
CONTRACTS_V7 = _deepcopy(CONTRACTS)
V7_FINGERPRINT = '2abdd7be40743742bae5656b2378f3a88de29e6cd0512dee1e641fa3ddc7d268'
if _sha256(_json.dumps([7,CONTRACTS_V7],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V7_FINGERPRINT:
    raise RuntimeError('checkpoint-v7-contract-review-required')

CONTRACTS['v5_server.business.h09_newbie_v3_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_fresh': ('bool',),
     '_state': ('NoneType','dict'), '_provider_updates': ('dict',),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_fresh','_state','_provider_updates','_effects','_changed')]

# Preserve the exact schema8 reader before adding the bounded Hodur owner.
CONTRACTS_V8 = _deepcopy(CONTRACTS)
V8_FINGERPRINT = '7f845e74a5d297f7b14d123f3281194fc0d5baa8374c20a64848315673769956'
if _sha256(_json.dumps([8,CONTRACTS_V8],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V8_FINGERPRINT:
    raise RuntimeError('checkpoint-v8-contract-review-required')
CONTRACTS['v5_server.business.h09_hodur_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_fresh': ('bool',), '_state': ('NoneType','dict'),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_fresh','_state','_effects','_changed')]

# Preserve the exact schema9 reader. Tower keeps only finite current state;
# secondary original asset values must be published before checkpointing.
CONTRACTS_V9 = _deepcopy(CONTRACTS)
V9_FINGERPRINT = '4a1b585d65e9f56da499f5265c5d7cf933ae6f00341cfdd7787acf9611823f73'
if _sha256(_json.dumps([9,CONTRACTS_V9],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V9_FINGERPRINT:
    raise RuntimeError('checkpoint-v9-contract-review-required')
CONTRACTS['v5_server.business.h09_tower_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_fresh': ('bool',), '_state': ('NoneType','dict'),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_fresh','_state','_effects','_changed')]

# Teaching extends its original owner; preserve exact schema10 first.
CONTRACTS_V10 = _deepcopy(CONTRACTS)
V10_FINGERPRINT = 'f05707bc81b1fa5442af40bcd8bab8c9a454baef5edb2d4087c28259f2bdf571'
if _sha256(_json.dumps([10,CONTRACTS_V10],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V10_FINGERPRINT:
    raise RuntimeError('checkpoint-v10-contract-review-required')
CONTRACTS['v5_server.business.h08_hero_trial.Projector'][0]['_base_provider'] = ('NoneType','dict')

# Keep schema 11's closed teaching reader while adding the ordinary Core owner.
CONTRACTS_V11 = _deepcopy(CONTRACTS)
V11_FINGERPRINT = '54a4573cf268101eb2b8ff9a48156be9e37a8cbbbd65bb7e55d3e342097b8dfa'
if _sha256(_json.dumps([11,CONTRACTS_V11],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V11_FINGERPRINT:
    raise RuntimeError('checkpoint-v11-contract-review-required')

CONTRACTS['v5_server.business.h09_core_normal_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_fresh': ('bool',),
     '_state': ('NoneType','dict'), '_effects': ('dict',)},
    ('_provider','_fresh','_state','_effects')]

CONTRACTS_V12 = _deepcopy(CONTRACTS)
V12_FINGERPRINT = '202982ddac9d317beb31cbb6e2784bab3c2707aee50d56bcbb99a9a8c469cfc1'
if _sha256(_json.dumps([12,CONTRACTS_V12],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V12_FINGERPRINT:
    raise RuntimeError('checkpoint-v12-contract-review-required')

CONTRACTS['v5_server.business.h09_core_challenge_projector.Projector'] = [
    {'_state': ('dict',), '_effects': ('dict',)}, ('_state','_effects')]

# Freeze the exact schema-13 reader before adding VehicleBall's durable owner.
CONTRACTS_V13 = _deepcopy(CONTRACTS)
V13_FINGERPRINT = 'ed151035fd5364a3a5140bee0a18f36ebb09ea18c9fe1cf3188234b0a16fef53'
if _sha256(_json.dumps([13,CONTRACTS_V13],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V13_FINGERPRINT:
    raise RuntimeError('checkpoint-v13-contract-review-required')

CONTRACTS['v5_server.business.h09_vehicle_ball_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_state': ('NoneType','dict'),
     '_provider_updates': ('dict',), '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_state','_provider_updates','_effects','_changed')]

CONTRACTS_V14 = _deepcopy(CONTRACTS)
V14_FINGERPRINT = 'ff5b7c252e64c3be54c06f1d7600749da4b33d1fd75f83557f3df0f0c1306042'
if _sha256(_json.dumps([14,CONTRACTS_V14],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V14_FINGERPRINT:
    raise RuntimeError('checkpoint-v14-contract-review-required')
CONTRACTS['v5_server.business.h09_summer_pub_projector.Projector'] = [
    {'_provider': ('dict',), '_first_clear': ('NoneType','int')}, ('_provider','_first_clear')]

CONTRACTS_V15 = _deepcopy(CONTRACTS)
V15_FINGERPRINT = '3c910cabe7c9f4c460b734bef5be6386aa33a902293c830a0592bb2952a7002a'
if _sha256(_json.dumps([15,CONTRACTS_V15],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V15_FINGERPRINT:
    raise RuntimeError('checkpoint-v15-contract-review-required')
CONTRACTS['v5_server.business.h09_kadas_projector.Projector'] = [
    {'_provider': ('NoneType','dict'), '_fresh': ('bool',), '_state': ('NoneType','dict'),
     '_provider_updates': ('dict',), '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider','_fresh','_state','_provider_updates','_effects','_changed')]

CONTRACTS_V16 = _deepcopy(CONTRACTS)
V16_FINGERPRINT = '9accfd2b8076a622df19560538a86cacc71243b59b6da3d60ac1ff9b0846083c'
if _sha256(_json.dumps([16,CONTRACTS_V16],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V16_FINGERPRINT:
    raise RuntimeError('checkpoint-v16-contract-review-required')
CONTRACTS['v5_server.business.h09_autochess_projector.Projector'] = [
    {'_provider':('dict',), '_run':('NoneType','dict'), '_sequence':('int',), '_uid_floor':('int',),
     '_user_id':('NoneType','int'), '_first':('NoneType','int')},
    ('_provider','_run','_sequence','_uid_floor','_user_id','_first')]

CONTRACTS_V17 = _deepcopy(CONTRACTS)
V17_FINGERPRINT = '3b98b9e8968b3305e49ca5891f1269c6e996eab008474f969ad9f98a689bbece'
if _sha256(_json.dumps([17,CONTRACTS_V17],sort_keys=True,separators=(',', ':')).encode('ascii')).hexdigest() != V17_FINGERPRINT:
    raise RuntimeError('checkpoint-v17-contract-review-required')
CONTRACTS['v5_server.business.h09_summer_board_projector.Projector'] = [
    {'_state':('dict',),'_user_id':('NoneType','int'),'_claimed':('list',),'_point_history':('bool',)},('_state','_user_id','_claimed','_point_history')]

CONTRACTS_V18 = _deepcopy(CONTRACTS)
V18_FINGERPRINT = 'ecfbee08bcb1ac9f6ee9b0e98e62bed3225c1e3873531a90461081bbdbbaa107'
if _sha256(_json.dumps([18, CONTRACTS_V18], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V18_FINGERPRINT:
    raise RuntimeError('checkpoint-v18-contract-review-required')
# Historical dance projectors can be re-encoded before the next slot edit.
CONTRACTS['v5_server.business.h08_dance_sequences.Projector'][0]['_saved_sequences'] = ('dict',)

CONTRACTS_V19 = _deepcopy(CONTRACTS)
V19_FINGERPRINT = 'e286e9e5439b0b7a125a285ab23f8cab9c95d72ce2b4a47a2581a7aae42b673b'
if _sha256(_json.dumps([19, CONTRACTS_V19], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V19_FINGERPRINT:
    raise RuntimeError('checkpoint-v19-contract-review-required')
CONTRACTS['v5_server.business.h09_quanzhou_projector.Projector'] = [
    {'_state': ('NoneType','dict'), '_effects': ('dict',), '_changed': ('bool',)},
    ('_state','_effects','_changed')]
CONTRACTS_V20 = _deepcopy(CONTRACTS)
V20_FINGERPRINT = '1e806c3b23ac22892d05a8db73d7e92db13cca205c11e573f82bfd96694d3668'
if _sha256(_json.dumps([20, CONTRACTS_V20], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V20_FINGERPRINT:
    raise RuntimeError('checkpoint-v20-contract-review-required')

CONTRACTS['v5_server.business.h09_rogue_card_projector.Projector'] = [
    {'_provider': ('NoneType', 'dict'), '_state': ('NoneType', 'dict'),
     '_effects': ('dict',), '_changed': ('bool',)},
    ('_provider', '_state', '_effects', '_changed')]

CONTRACTS_V21 = _deepcopy(CONTRACTS)
V21_FINGERPRINT = '44da984e48bbabf2ac0beff27f7e85008a50b5aa34615319995e585632434a21'
if _sha256(_json.dumps([21, CONTRACTS_V21], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V21_FINGERPRINT:
    raise RuntimeError('checkpoint-v21-contract-review-required')

CONTRACTS['v5_server.business.h09_sphero_projector.Projector'] = [
    {'_story': ('list',), '_training_passed': ('list',), '_training': ('dict',),
     '_boss_scores': ('dict',), '_day': ('str',), '_rewarded': ('int',),
     '_boss_fights': ('int',), '_boss_today': ('list',), '_pool_draws': ('list',),
     '_schedules': ('list',), '_schedule_claimed': ('bool',),
     '_entrust_pool': ('list',), '_entrust_refresh': ('int',), '_entrusts': ('list',),
     '_entrust_completed': ('int',), '_bbq_day': ('str',), '_bbq_coins': ('int',),
     '_bbq_tickets': ('int',), '_bbq_count': ('int',), '_puzzle_cleared': ('list',),
     '_puzzle_times': ('dict',), '_story_reads': ('list',),
     '_last_rewards': ('list',), '_last_notifications': ('list',),
     '_provider_updates': ('dict',), '_last_stage': ('int',),
     '_last_changed': ('bool',), '_response': ('dict',)},
    ('_story', '_training_passed', '_training', '_boss_scores', '_day', '_rewarded',
     '_boss_fights', '_boss_today', '_pool_draws', '_schedules', '_schedule_claimed',
     '_entrust_pool', '_entrust_refresh', '_entrusts', '_entrust_completed', '_bbq_day',
     '_bbq_coins', '_bbq_tickets', '_bbq_count', '_puzzle_cleared', '_puzzle_times',
     '_story_reads', '_last_rewards', '_last_notifications', '_provider_updates',
     '_last_stage', '_last_changed', '_response')]
CONTRACTS_V22 = _deepcopy(CONTRACTS)
V22_FINGERPRINT = 'da45d2ab050b34d2c9e1a0356a9973a807468abd8d4f4ea514eb90354f3f4f9c'
if _sha256(_json.dumps([22, CONTRACTS_V22], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V22_FINGERPRINT:
    raise RuntimeError('checkpoint-v22-contract-review-required')

CONTRACTS['v5_server.business.h08_return_rewards.Projector'] = [
    {'_provider': ('NoneType', 'dict'), '_response': ('NoneType', 'dict'),
     '_observed_day': ('NoneType', 'str')},
    ('_provider', '_response', '_observed_day')]
SCHEMA_VERSION = 23

CONTRACTS_V23 = _deepcopy(CONTRACTS)
V23_FINGERPRINT = '268c2f483f458a38d76997c588c8179aa215e4b51c20cd8d6827b82eaba957ff'
if _sha256(_json.dumps([23, CONTRACTS_V23], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V23_FINGERPRINT:
    raise RuntimeError('checkpoint-v23-contract-review-required')

CONTRACTS['v5_server.business.h09_pt_scroll.Projector'] = [
    {'_provider': ('dict',), '_provider_updates': ('dict',), '_response': ('dict',)},
    ('_provider', '_provider_updates', '_response')]
CONTRACTS_V24 = _deepcopy(CONTRACTS)
V24_FINGERPRINT = '8e01ebd497983ca76ed614971eaa02d66a32e25e9fe07d75302db697fad22e67'
if _sha256(_json.dumps([24, CONTRACTS_V24], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V24_FINGERPRINT:
    raise RuntimeError('checkpoint-v24-contract-review-required')

CONTRACTS['v5_server.business.h09_limited_draw.Projector'] = [
    {'_provider': ('NoneType',), '_remaining': ('dict',), '_last_draw': ('dict',),
     '_provider_updates': ('dict',)},
    ('_provider', '_remaining', '_last_draw', '_provider_updates')]
SCHEMA_VERSION = 25
CONTRACTS_V25 = _deepcopy(CONTRACTS)
V25_FINGERPRINT = '46174a7043c19297377e51e7d175c72a2863fe696ec659acccd4b235729ed092'
if _sha256(_json.dumps([25, CONTRACTS_V25], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V25_FINGERPRINT:
    raise RuntimeError('checkpoint-v25-contract-review-required')

CONTRACTS['v5_server.business.h08_idol_rank.Projector'] = (
    {'_provider': ('NoneType','dict'), '_cycle':('int',), '_end':('int',), '_response':('dict',), '_notifications':('list',)},
    ('_provider','_cycle','_end','_response','_notifications'))
CONTRACTS_V26 = _deepcopy(CONTRACTS)
V26_FINGERPRINT = 'a7c5d6006c8459af810b829c4a78c7afd490e01333448f3e94e90e65a2f0e80d'
if _sha256(_json.dumps([26, CONTRACTS_V26], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V26_FINGERPRINT:
    raise RuntimeError('checkpoint-v26-contract-review-required')
CONTRACTS['v5_server.business.h09_cultivate_hero.Projector'] = [
    {'_claimed': ('PersistentSetView', 'set'), '_daily_claim_day': ('NoneType', 'str'),
     '_response': ('dict',), '_changed': ('bool',), '_notifications': ('list',)},
    ('_claimed', '_daily_claim_day', '_response', '_changed', '_notifications')]
SCHEMA_VERSION = 27
CONTRACTS_V27 = _deepcopy(CONTRACTS)
V27_FINGERPRINT = '52104ba360ce6c91e22c74e9e180d5f9b7800e9ff42bd002d20efd1504e6b113'
if _sha256(_json.dumps([27, CONTRACTS_V27], sort_keys=True, separators=(',', ':')).encode('ascii')).hexdigest() != V27_FINGERPRINT:
    raise RuntimeError('checkpoint-v27-contract-review-required')

