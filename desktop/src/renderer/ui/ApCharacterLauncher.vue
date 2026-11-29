<script setup lang="ts">
import { defineAsyncComponent, ref, watch } from 'vue'
import { useArgonTheme } from '../design-system/theme'
import ApButton from './ApButton.vue'

defineProps<{ size?: 'sm' | 'md' }>()
const ApCharacterViewer = defineAsyncComponent(() => import('./ApCharacterViewer.vue'))
const { themeMode } = useArgonTheme()
const preview = ref(false)
const opening = ref(false)
const error = ref('')
watch(themeMode, mode => { if (window.apDesktop) localStorage.setItem('character-window-theme', mode) })

async function open() {
    if (!window.apDesktop) { preview.value = true; return }
    if (opening.value) return
    opening.value = true
    error.value = ''
    try {
        localStorage.setItem('character-window-theme', themeMode.value)
        const result = await window.apDesktop.openCharacterViewer()
        if (!result.ok) throw new Error(result.error.detail)
    } catch (cause) {
        error.value = cause instanceof Error ? cause.message : '打开角色查看器失败。'
    } finally { opening.value = false }
}
</script>

<template>
    <ApButton variant="secondary" :size="size" :disabled="opening" @click="open">角色查看器</ApButton>
    <span v-if="error" role="alert">{{ error }}</span>
    <ApCharacterViewer v-if="preview" @close="preview = false" />
</template>
