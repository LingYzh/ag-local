export interface CharacterSequence {
    id: string;
    label: string;
    clips: string[];
}

const definitions: CharacterSequence[] = [
    {
        id: 'jump', label: '完整跳跃',
        clips: ['jump_start', 'jump_up_loop', 'jump_air', 'jump_down_loop', 'jump_land'],
    },
    {
        id: 'run', label: '起跑、奔跑与停步',
        clips: ['run_start', 'run', 'stop'],
    },
    {
        id: 'rush', label: '冲刺',
        clips: ['rush_start', 'rush', 'rush_stop'],
    },
    {
        id: 'recover', label: '倒地起身',
        clips: ['fall_down', 'fall_ground', 'get_up'],
    },
];

/** Return only authored, complete continuous action chains for this exact look. */
export function characterSequences(names: string[]): CharacterSequence[] {
    const available = new Set(names);
    return definitions.filter(sequence => sequence.clips.every(name => available.has(name)));
}
