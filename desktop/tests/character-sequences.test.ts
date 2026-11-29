import { expect, it } from 'vitest';
import { characterSequences } from '../src/shared/character-sequences';

it('lists only complete authored movement chains, never turns or skill branches', () => {
    const sequences = characterSequences([
        'jump_start', 'jump_up_loop', 'jump_air', 'jump_down_loop', 'jump_land',
        'run_start', 'run', 'stop', 'run_turnround_left', 'skill1',
        'rush_start', 'rush', 'rush_stop', 'rush_turnround_left',
        'fall_down', 'fall_ground', 'get_up',
    ]);
    expect(sequences).toEqual([
        { id: 'jump', label: '完整跳跃', clips: ['jump_start', 'jump_up_loop', 'jump_air', 'jump_down_loop', 'jump_land'] },
        { id: 'run', label: '起跑、奔跑与停步', clips: ['run_start', 'run', 'stop'] },
        { id: 'rush', label: '冲刺', clips: ['rush_start', 'rush', 'rush_stop'] },
        { id: 'recover', label: '倒地起身', clips: ['fall_down', 'fall_ground', 'get_up'] },
    ]);
});

it('hides a chain when even one required clip is absent', () => {
    expect(characterSequences(['jump_start', 'jump_air', 'jump_down_loop', 'jump_land', 'run'])).toEqual([]);
});
