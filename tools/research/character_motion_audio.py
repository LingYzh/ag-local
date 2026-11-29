"""Read the installed battle timeline for one selected Unity animation clip."""


def sound_event(row, duration, clip_start):
    # Timeline triggers use normalized action time. StartTimeInMs is an offset
    # *inside the sound*, independent of the animation time at which it starts.
    time = float(row.get("NormalizedBegin", 0)) * duration - clip_start
    if time < -1e-5:
        return None
    percent = row.get("PercentOfPlay", 0)
    result = {
        "time": max(0.0, time),
        "cue": row.get("CueName", ""),
        "offset": max(0, row.get("StartTimeInMs", 0)) / 1000,
        "probability": min(100, percent) / 100 if percent > 0 else 1.0,
    }
    weights = row.get("RandomWeight", [])
    offsets = row.get("RandomStartTimeInMs", [])
    choices = []
    for i, choice in enumerate(row.get("CriCueInfoArr", [])):
        cue = choice.get("mCueName")
        if cue:
            choices.append({
                "cue": cue,
                "weight": weights[i] if i < len(weights) else 1,
                "offset": max(0, offsets[i]) / 1000 if i < len(offsets) else result["offset"],
            })
    if choices:
        result["choices"] = choices
    return result if choices or result["cue"] else None


def motion_audio_events(resolver, model, clip):
    """Return only sound events authored on the selected action's timeline."""
    path = f"combattle/timeline/{model}_timeline.ys"
    if path not in resolver.index:
        return []
    name = clip.m_Name
    for obj in resolver.bundle(path).objects:
        if obj.type.name != "MonoBehaviour" or obj.peek_name() != f"{model}_{name}":
            continue
        timeline = obj.read_typetree()
        spans = [span for span in timeline.get("clips", []) if span.get("clip") == name]
        if len(spans) != 1:
            continue
        start = float(spans[0].get("begin", 0))
        duration = float(timeline.get("duration", 0))
        if duration <= 0:
            continue
        events = []
        for field in ("audioPlayActionClips", "footstepAudioClips"):
            for row in timeline.get(field, []):
                event = sound_event(row, duration, start)
                if event and event["time"] < clip.m_MuscleClip.m_StopTime:
                    events.append(event)
        return sorted(events, key=lambda event: event["time"])
    return []
