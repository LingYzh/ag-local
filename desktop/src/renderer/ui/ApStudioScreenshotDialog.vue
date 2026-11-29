<script setup lang="ts">
import { ref, watch } from 'vue';
import ApButton from './ApButton.vue';
import ApViewerDialog from './ApViewerDialog.vue';

const props = defineProps<{
    suggestedName: string;
    initialTransparent?: boolean;
    capture: (transparent: boolean) => string;
}>();

const emit = defineEmits<{ close: [] }>();

const transparent = ref(Boolean(props.initialTransparent));
const previewUrl = ref('');
const status = ref('');

function recapture() {
    status.value = '';
    previewUrl.value = props.capture(transparent.value);
}

watch(transparent, recapture, { immediate: true });

function downloadPng() {
    if (!previewUrl.value) return;
    const link = document.createElement('a');
    link.href = previewUrl.value;
    link.download = props.suggestedName.replace(/\.png$/i, '') + (transparent.value ? '-transparent.png' : '.png');
    document.body.appendChild(link);
    link.click();
    link.remove();
    status.value = '已触发 PNG 截图保存。';
}

async function copyImage() {
    if (!previewUrl.value) return;
    try {
        const res = await fetch(previewUrl.value);
        const blob = await res.blob();
        await navigator.clipboard.write([new ClipboardItem({ 'image/png': blob })]);
        status.value = '已复制到剪贴板。';
    } catch {
        status.value = '当前环境不支持图片剪贴板写入，请点击「保存 PNG」。';
    }
}
</script>

<template>
    <ApViewerDialog title="视口截图" @cancel="emit('close')">
        <div class="shot-preview" :class="{ checker: transparent }">
            <img v-if="previewUrl" :src="previewUrl" alt="3D 视口截图预览" />
        </div>
        <label class="shot-option">
            <input v-model="transparent" type="checkbox" />
            <span>导出透明背景 PNG（隐藏地面网格与展台底色）</span>
        </label>
        <small v-if="status" role="status" class="shot-status">{{ status }}</small>
        <template #actions>
            <ApButton variant="ghost" size="sm" @click="emit('close')">关闭</ApButton>
            <ApButton variant="secondary" size="sm" :disabled="!previewUrl" @click="copyImage">复制图片</ApButton>
            <ApButton variant="primary" size="sm" :disabled="!previewUrl" @click="downloadPng">保存 PNG</ApButton>
        </template>
    </ApViewerDialog>
</template>

<style scoped>
.shot-preview {
    display: grid;
    place-items: center;
    overflow: hidden;
    border-radius: 10px;
    border: 1px solid var(--ag-border);
    background: var(--ag-bg-surface);
    max-height: 46vh;
}

.shot-preview.checker {
    background: repeating-conic-gradient(#e4e4e7 0% 25%, #a1a1aa 0% 50%) 0 0 / 16px 16px;
}

.shot-preview img {
    display: block;
    max-width: 100%;
    max-height: 46vh;
    object-fit: contain;
}

.shot-option {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    cursor: pointer;
}

.shot-option input {
    accent-color: var(--ag-accent);
}

.shot-status {
    font-size: 12px;
    color: var(--ag-success);
}
</style>
