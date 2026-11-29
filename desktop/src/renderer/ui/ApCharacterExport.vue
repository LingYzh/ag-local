<script setup lang="ts">
import { onMounted, ref, watch } from 'vue';
import ApButton from './ApButton.vue';
import ApInput from './ApInput.vue';
import ApViewerDialog from './ApViewerDialog.vue';
import { withoutCharacterMask } from '../../shared/character-mask';

const props = defineProps<{ modelKey: string; suggestedName: string; file?: File; removeMask?: boolean }>();
const emit = defineEmits<{ close: []; saved: [path: string] }>();
const filename = ref(props.suggestedName);
const directory = ref('');
const error = ref('');
const busy = ref(false);
const exists = ref(false);
watch([filename, directory], () => { exists.value = false; error.value = ''; });

async function getDirectory(choose = false) {
    busy.value = true;
    try {
        const bridge = window.apDesktop!;
        const result = choose ? await bridge.chooseCharacterExportDirectory() : await bridge.getCharacterExportDirectory();
        if (!result.ok) throw new Error(result.error.detail);
        if (result.value) directory.value = result.value;
    } catch (cause) { error.value = cause instanceof Error ? cause.message : '读取导出目录失败。'; }
    finally { busy.value = false; }
}
async function save() {
    if (busy.value || !directory.value || !filename.value.trim()) return;
    busy.value = true;
    error.value = '';
    try {
        let bytes = props.file ? new Uint8Array(await props.file.arrayBuffer()) : undefined;
        if (bytes && props.removeMask) bytes = withoutCharacterMask(bytes);
        const result = await window.apDesktop!.exportCharacterModel(props.modelKey, filename.value.trim(), exists.value, bytes);
        if (!result.ok) throw new Error(result.error.detail);
        if (result.value.exists) exists.value = true;
        else emit('saved', result.value.path);
    } catch (cause) { error.value = cause instanceof Error ? cause.message : '导出模型失败。'; }
    finally { busy.value = false; }
}
onMounted(() => void getDirectory());
</script>

<template>
    <ApViewerDialog title="导出当前模型" @cancel="!busy && emit('close')">
        <ApInput v-model="filename" label="文件名" :disabled="busy" :maxlength="255" />
        <div class="destination"><strong>导出目录</strong>
            <ApButton variant="ghost" size="sm" :disabled="busy" @click="getDirectory(true)">更改目录</ApButton>
        </div>
        <span class="path">{{ directory }}</span>
        <span v-if="error || exists" role="alert">{{ error || '目录中已有同名文件。覆盖会替换原文件。' }}</span>
        <template #actions>
            <ApButton variant="secondary" :disabled="busy" @click="emit('close')">取消</ApButton>
            <ApButton :variant="exists ? 'danger' : 'primary'" :disabled="busy || !filename.trim() || !directory"
                @click="save">{{ exists ? '确认覆盖' : '导出模型' }}</ApButton>
        </template>
    </ApViewerDialog>
</template>

<style scoped>
.destination { display: flex; align-items: center; justify-content: space-between; }
.path { user-select: text; color: var(--ag-ink-muted); }
</style>
