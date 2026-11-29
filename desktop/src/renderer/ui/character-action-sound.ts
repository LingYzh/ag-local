import type { CharacterAudioTrack } from '../../shared/character-models'
import type { Result } from '../../shared/contracts'

interface CueChoice { cue: string; weight?: number; offset?: number }
export interface ActionCue extends CueChoice { time: number; probability?: number; choices?: CueChoice[] }
export type ActionLanguage = 'zh' | 'ja' | 'off'
interface ActionSoundChoice<T> { sound: T; weight: number; offset: number }
interface ActionSoundEvent<T> { time: number; probability: number; choices: ActionSoundChoice<T>[] }

export function resolveActionCues(events: ActionCue[], tracks: CharacterAudioTrack[], language: ActionLanguage): ActionSoundEvent<string>[] {
    if (language === 'off') return []
    const byName = new Map(tracks.filter(track => track.group === 'skill' || track.group === language + '-battle')
        .map(track => [track.label, track.id]))
    return events.flatMap(event => {
        if (!Number.isFinite(event.time) || event.time < 0) return []
        const choices = (event.choices?.length ? event.choices : [event]).flatMap(choice => {
            const id = byName.get(choice.cue)
            const weight = choice.weight ?? 1
            return id && weight > 0 ? [{ sound: id, weight, offset: choice.offset ?? 0 }] : []
        })
        return choices.length ? [{ time: event.time, probability: event.probability ?? 1, choices }] : []
    })
}

/** Keep every segment's authored duration while laying cues on one timeline. */
export function sequenceActionSounds<T extends { time: number }>(
    segments: ReadonlyArray<{ duration: number; events: ReadonlyArray<T> }>,
) {
    let offset = 0
    const events: T[] = []
    for (const segment of segments) {
        const duration = Number.isFinite(segment.duration) && segment.duration > 0 ? segment.duration : 0
        for (const event of segment.events) {
            events.push({ ...event, time: event.time + offset })
        }
        offset += duration
    }
    return { duration: offset, events }
}

function pickSound<T>(event: ActionSoundEvent<T>) {
    if (event.probability < 1 && Math.random() >= event.probability) return
    if (event.choices.length === 1) return event.choices[0]
    let pick = Math.random() * event.choices.reduce((total, choice) => total + choice.weight, 0)
    for (const choice of event.choices) {
        pick -= choice.weight
        if (pick < 0) return choice
    }
}

// The mixer and cue sources share the Web Audio clock. Queue the next loop before
// its first frame so a cue on frame zero also lands on the loop boundary.
export function actionSoundClock(
    context: AudioContext,
    events: ActionSoundEvent<AudioBuffer>[],
    duration: number,
    loop = true,
    outputNode?: AudioNode,
) {
    const sources = new Set<AudioBufferSourceNode>()
    const destination = outputNode ?? context.destination
    const origin = context.currentTime + 0.025
    let nextLoop = 0
    let stopped = false
    const period = Number.isFinite(duration) && duration > 0 ? duration : 0
    function elapsed() {
        if (stopped) return 0
        const now = context.currentTime
        const time = Math.max(0, now - origin)
        if (!period) return time
        if (loop) nextLoop = Math.max(nextLoop, Math.floor(time / period))
        while (nextLoop === 0 || (loop && origin + nextLoop * period <= now + 0.12)) {
            if (!loop && nextLoop > 0) break
            const start = origin + nextLoop++ * period
            for (const event of events) {
                const chosen = pickSound(event)
                if (!chosen) continue
                const when = start + event.time
                const offset = chosen.offset + Math.max(0, now - when)
                if (offset >= chosen.sound.duration) continue
                const source = context.createBufferSource()
                source.buffer = chosen.sound
                source.connect(destination)
                sources.add(source)
                source.onended = () => { sources.delete(source); source.disconnect() }
                source.start(Math.max(now, when), offset)
            }
        }
        return loop ? time : Math.min(time, period)
    }
    return {
        elapsed,
        stop() {
            stopped = true
            for (const source of sources) {
                source.onended = null
                source.stop()
                source.disconnect()
            }
            sources.clear()
        },
    }
}

export async function prepareActionSounds(context: AudioContext, cues: ActionSoundEvent<string>[], read: (id: string) => Promise<Result<Uint8Array>>) {
    const buffers = new Map<string, AudioBuffer>()
    // Decode each distinct cue once per action, keeping at most one decoder busy.
    for (const id of new Set(cues.flatMap(cue => cue.choices.map(choice => choice.sound)))) {
        if (context.state === 'closed') break
        try {
            const result = await read(id)
            if (result.ok) buffers.set(id, await context.decodeAudioData(new Uint8Array(result.value).buffer))
        } catch { /* An unavailable voice pack still permits the other cues and animation. */ }
    }
    return cues.flatMap(cue => {
        const choices = cue.choices.flatMap(choice => {
            const buffer = buffers.get(choice.sound)
            return buffer ? [{ ...choice, sound: buffer }] : []
        })
        return choices.length ? [{ ...cue, choices }] : []
    })
}
