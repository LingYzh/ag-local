<script setup lang="ts">
import ApButton from './ApButton.vue'
import ApCharacterChoice from './ApCharacterChoice.vue'

defineProps<{
    label: string
    tracks: { id: string; label: string; group?: string }[]
    selected: string
    playing: boolean
    busy?: boolean
}>()
const emit = defineEmits<{ select: [id: string]; toggle: [] }>()
</script>

<template>
    <div v-if="tracks.length" class="playback">
        <ApCharacterChoice :label="label" :options="tracks" :selected="selected" :disabled="busy" :show-count="label === '动作'" @select="emit('select', $event)" />
        <ApButton variant="secondary" size="sm" :disabled="busy || !selected" @click="emit('toggle')">
            {{ busy ? '读取中…' : playing ? '停止' + label : '播放' + label }}
        </ApButton>
    </div>
</template>

<style scoped>
.playback { display: flex; align-items: center; gap: var(--ag-space-2); min-width: 0; }
</style>
