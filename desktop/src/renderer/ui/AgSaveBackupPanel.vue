<script setup lang="ts">
import { computed } from 'vue'
import AgBadge from './AgBadge.vue'
import AgButton from './AgButton.vue'
import AgCard from './AgCard.vue'
import AgNotice from './AgNotice.vue'
import AgPathPlate from './AgPathPlate.vue'

export interface AgBackupInspection {
    name: string
    nickname: string
    level: number
    createdLabel: string
    fileLabel: string
    verified: boolean
}

interface Props {
    activeSaveName: string | null
    busy?: boolean
    canExport?: boolean
    canRestore?: boolean
    phaseText?: string | null
    errorText?: string | null
    successText?: string | null
    restoreBlocker?: string | null
    inspection?: AgBackupInspection | null
}

const props = withDefaults(defineProps<Props>(), {
    busy: false,
    canExport: false,
    canRestore: false,
    phaseText: null,
    errorText: null,
    successText: null,
    restoreBlocker: null,
    inspection: null,
})

const emit = defineEmits<{ export: []; choose: []; restore: []; clear: [] }>()
const restoreReady = computed(() => !props.busy && props.canRestore && props.inspection?.verified === true)
</script>

<template>
    <AgCard
        class="ag-save-backup"
        index="ARCHIVE // BACKUP"
        title="备份与恢复"
        description="保存当前进度，或从备份恢复为独立存档。"
        :aria-busy="busy"
    >
        <div class="ag-save-backup__content">
            <AgNotice v-if="errorText" tone="danger" title="操作未完成">{{ errorText }}</AgNotice>
            <AgNotice v-if="successText" tone="success" title="操作完成">{{ successText }}</AgNotice>
            <p v-if="phaseText" class="ag-save-backup__status" role="status">{{ phaseText }}</p>
            <div class="ag-save-backup__export">
                <div>
                    <p class="ag-save-backup__label">当前存档</p>
                    <strong>{{ activeSaveName || '尚未选择存档' }}</strong>
                </div>
                <AgButton variant="secondary" :disabled="busy || !canExport" @click="emit('export')">
                    导出当前备份
                </AgButton>
            </div>
            <div class="ag-save-backup__restore">
                <div class="ag-save-backup__heading">
                    <div>
                        <p class="ag-save-backup__label">从备份恢复</p>
                        <p class="ag-save-backup__help">恢复后自动切换至新存档，现有存档可继续使用。</p>
                    </div>
                    <AgButton variant="ghost" :disabled="busy" @click="emit('choose')">选择备份</AgButton>
                </div>
                <AgNotice v-if="restoreBlocker" tone="info">{{ restoreBlocker }}</AgNotice>
                <div v-if="inspection" class="ag-save-backup__inspection">
                    <div class="ag-save-backup__heading">
                        <strong>{{ inspection.name }}</strong>
                        <AgBadge :tone="inspection.verified ? 'success' : 'warning'">
                            {{ inspection.verified ? '校验通过' : '无法恢复' }}
                        </AgBadge>
                    </div>
                    <dl class="ag-save-backup__summary">
                        <div><dt>管理员</dt><dd>{{ inspection.nickname }} · Lv.{{ inspection.level }}</dd></div>
                        <div><dt>备份时间</dt><dd>{{ inspection.createdLabel }}</dd></div>
                    </dl>
                    <AgPathPlate label="备份文件" :path="inspection.fileLabel" />
                    <div class="ag-save-backup__actions">
                        <AgButton variant="ghost" :disabled="busy" @click="emit('clear')">取消选择</AgButton>
                        <AgButton :disabled="!restoreReady" @click="emit('restore')">恢复并切换</AgButton>
                    </div>
                </div>
                <p v-else class="ag-save-backup__empty">选择备份后，可查看存档信息和兼容校验结果。</p>
            </div>
        </div>
    </AgCard>
</template>

<style scoped>
.ag-save-backup__content { display: grid; gap: 20px; min-width: 0; }
.ag-save-backup__export,
.ag-save-backup__heading { display: flex; align-items: center; justify-content: space-between; gap: 16px; min-width: 0; }
.ag-save-backup__export { padding-bottom: 20px; border-bottom: 1px solid var(--ag-border); }
.ag-save-backup__export strong,
.ag-save-backup__heading strong { overflow-wrap: anywhere; color: var(--ag-ink-primary); }
.ag-save-backup__label { margin: 0 0 6px; color: var(--ag-ink-muted); font-size: var(--ag-text-xs); }
.ag-save-backup__help,
.ag-save-backup__empty { margin: 0; color: var(--ag-ink-muted); font-size: var(--ag-text-sm); line-height: 1.7; }
.ag-save-backup__restore { display: grid; gap: 16px; min-width: 0; }
.ag-save-backup__inspection { display: grid; gap: 16px; padding: 20px; border: 1px solid var(--ag-border-strong); border-radius: var(--ag-radius-md); background: var(--ag-bg-recessed); min-width: 0; }
.ag-save-backup__summary { display: flex; flex-wrap: wrap; gap: 16px 32px; margin: 0; }
.ag-save-backup__summary div { min-width: 0; }
.ag-save-backup__summary dt { color: var(--ag-ink-muted); font-size: var(--ag-text-xs); }
.ag-save-backup__summary dd { margin: 6px 0 0; color: var(--ag-ink-primary); font-size: var(--ag-text-sm); overflow-wrap: anywhere; }
.ag-save-backup__actions { display: flex; justify-content: flex-end; flex-wrap: wrap; gap: 10px; }
.ag-save-backup__status { margin: 0; color: var(--ag-telemetry); font-size: var(--ag-text-sm); }
@media (max-width: 600px) {
    .ag-save-backup__export,
    .ag-save-backup__heading { align-items: flex-start; flex-direction: column; }
    .ag-save-backup__inspection { padding: 14px; }
}
</style>
