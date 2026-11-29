<script setup lang="ts">
import { onMounted, ref } from 'vue';
import ApCard from './ApCard.vue';

defineProps<{ title: string }>();
const emit = defineEmits<{ cancel: [] }>();
const dialog = ref<HTMLDialogElement>();
onMounted(() => dialog.value?.showModal());
</script>

<template>
    <dialog ref="dialog" class="viewer-dialog" :aria-label="title" @keydown.esc.stop.prevent="emit('cancel')"
        @cancel.stop.prevent="emit('cancel')">
        <ApCard :title="title" surface="elevated" :reticles="false">
            <div class="content"><slot /></div>
            <footer><slot name="actions" /></footer>
        </ApCard>
    </dialog>
</template>

<style scoped>
.viewer-dialog { width: min(440px, 85vw); max-height: 85vh; padding: 0; border: 0; background: var(--ag-bg-elevated); color: var(--ag-ink-primary); border-radius: var(--ag-radius-md); }
.viewer-dialog::backdrop { background: var(--ag-bg-scrim); }
.content { display: grid; gap: var(--ag-space-3); font-size: var(--ag-text-sm); overflow-wrap: anywhere; }
footer { display: flex; justify-content: flex-end; gap: var(--ag-space-2); margin-top: var(--ag-space-4); }
</style>
