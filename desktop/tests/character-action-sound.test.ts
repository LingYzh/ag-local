import { expect, it, vi } from 'vitest'
import { actionSoundClock, resolveActionCues, sequenceActionSounds } from '../src/renderer/ui/character-action-sound'

it('matches the authored cue and selected voice language while retaining sound effects', () => {
    const cues = [{ time: 0, cue: 'c_1170_attack' }, { time: 0.25, cue: 'v_b_1170_atk1' }]
    const tracks = [
        { label: cues[0].cue, group: 'skill', id: 'sfx' },
        { label: cues[1].cue, group: 'zh-battle', id: 'zh' },
        { label: cues[1].cue, group: 'ja-battle', id: 'ja' },
    ]
    expect(resolveActionCues(cues, tracks, 'ja').map(event => [event.time, event.choices[0].sound])).toEqual([[0, 'sfx'], [0.25, 'ja']])
})

it('schedules the authored offsets once per loop, skips missed loops and cancels queued sound on stop', () => {
    const source = () => ({ connect: vi.fn(), disconnect: vi.fn(), start: vi.fn(), stop: vi.fn() })
    const context = { currentTime: 10, createBufferSource: vi.fn(source) }
    const buffer = { duration: 0.15 } as AudioBuffer
    const choices = [{ sound: buffer, weight: 1, offset: 0 }]
    const clock = actionSoundClock(context as unknown as AudioContext, [{ time: 0, choices, probability: 1 }, { time: 0.3, choices, probability: 1 }], 1)
    clock.elapsed()
    const calls = context.createBufferSource.mock.results
    expect(calls[0].value.start.mock.calls[0][0]).toBeCloseTo(10.025)
    expect(calls[1].value.start.mock.calls[0][0]).toBeCloseTo(10.325)
    context.currentTime += 0.95
    clock.elapsed()
    clock.elapsed()
    expect(calls).toHaveLength(4)
    expect(calls[2].value.start.mock.calls[0][0]).toBeCloseTo(11.025)
    context.currentTime = 19.6
    clock.elapsed()
    expect(calls).toHaveLength(4)
    clock.stop()
    expect(calls.every(call => call.value.stop.mock.calls.length === 1)).toBe(true)
})

it('offsets raw action cues by each segment duration before one audio resolution pass', () => {
    const events = sequenceActionSounds([
        { duration: 1.25, events: [{ time: 0, cue: 'c_first' }, { time: 0.4, cue: 'v_first' }] },
        { duration: 2, events: [{ time: 0.1, cue: 'c_second' }] },
    ])
    expect(events.duration).toBe(3.25)
    expect(events.events.map(event => [event.time, event.cue])).toEqual([
        [0, 'c_first'], [0.4, 'v_first'], [1.35, 'c_second'],
    ])
})

it('supports a one-shot sound clock without repeating the first segment', () => {
    const source = () => ({ connect: vi.fn(), disconnect: vi.fn(), start: vi.fn(), stop: vi.fn() })
    const context = { currentTime: 20, createBufferSource: vi.fn(source) }
    const buffer = { duration: 0.4 } as AudioBuffer
    const clock = actionSoundClock(context as unknown as AudioContext, [{
        time: 0, choices: [{ sound: buffer, weight: 1, offset: 0 }], probability: 1,
    }], 1, false)
    expect(clock.elapsed()).toBe(0)
    context.currentTime += 1.2
    expect(clock.elapsed()).toBeCloseTo(1)
    expect(context.createBufferSource).toHaveBeenCalledTimes(1)
})
