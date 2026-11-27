<script setup lang="ts">
import { ref } from 'vue'
import AgSaveBackupPanel from '../ui/AgSaveBackupPanel.vue'
import type { AgBackupInspection } from '../ui/AgSaveBackupPanel.vue'
import AgButton from '../ui/AgButton.vue'

const inspection = ref<AgBackupInspection | null>(null)
const busy = ref(false)
const blocked = ref(false)
const error = ref<string | null>(null)
const success = ref<string | null>(null)

function choose(verified = true) {
    error.value = verified ? null : '此备份的内容校验未通过，请重新选择备份文件。'
    success.value = null
    inspection.value = {
        name: '官服目录直启 · 旅程备份',
        nickname: '管理员',
        level: 70,
        createdLabel: '2026/11/10 20:30',
        fileLabel: 'D:\\游戏存档备份\\2026年11月\\旅程备份-20261110.agbackup',
        verified,
    }
}
</script>

<template>
    <div class="backup-demo" data-testid="backup-library-demo">
        <div class="backup-demo__scenarios" role="group" aria-label="备份组件演示状态">
            <AgButton size="sm" variant="ghost" @click="choose()">可恢复示例</AgButton>
            <AgButton size="sm" variant="ghost" @click="choose(false)">校验失败示例</AgButton>
            <AgButton size="sm" variant="ghost" @click="busy = !busy">切换处理中</AgButton>
            <AgButton size="sm" variant="ghost" @click="blocked = !blocked">切换运行锁</AgButton>
        </div>
        <AgSaveBackupPanel
            active-save-name="官服目录直启 · 旅程"
            :busy="busy"
            :can-export="true"
            :can-restore="!blocked"
            :phase-text="busy ? '正在校验备份内容…' : null"
            :restore-blocker="blocked ? '关闭游戏并停止服务后，即可恢复备份。' : null"
            :inspection="inspection"
            :error-text="error"
            :success-text="success"
            @choose="choose()"
            @clear="inspection = null; error = null"
            @export="success = '演示：当前进度备份已导出。'"
            @restore="success = '演示：已恢复并切换至独立存档。'; inspection = null"
        />
    </div>
</template>

<style scoped>
.backup-demo { display: grid; gap: 16px; min-width: 0; }
.backup-demo__scenarios { display: flex; flex-wrap: wrap; gap: 8px; }
</style>
