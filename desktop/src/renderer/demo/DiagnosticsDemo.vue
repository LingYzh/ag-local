<script setup lang="ts">
import { ref } from 'vue';
import type { BundleReport, RuntimeStatus } from '../../shared/contracts';
import type { ClientInventory } from '../../shared/client-contracts';
import ApDiagnostics from '../ui/ApDiagnostics.vue';

defineProps<{ failure?: boolean }>();
const status = ref<RuntimeStatus>({ state: 'STOPPED', instanceId: null, scope: 'diagnostics', businessReady: false, lastError: null });
const directory = ref('');
const clientDirectory = ref('');
const clientInventory = ref<ClientInventory | null>(null);
const report = ref<BundleReport | null>(null);

function inspect() {
    report.value = { tupleId: 'preview-readonly-artifacts', state: 'observed', artifactsVerified: 10, manifestComplete: true, declaredHallPassed: false, businessReady: false, issues: [], schema: null };
}

function inspectClient() {
    clientInventory.value = {
        root: clientDirectory.value, state: 'observed', gate: 'G0', businessReady: false,
        identity: { buildCode: 321, appVersion: 308, channel: 1, versionName: '5.3.1' },
        index: { path: 'preview-index', size: 2048, sha256: 'a'.repeat(64), entryCount: 1200, scriptsLogicalName: 'scripts64' },
        scripts: { path: 'preview-scripts64', size: 4096, sha256: 'b'.repeat(64), logicalName: 'scripts64', expectedMd5: 'c'.repeat(32), md5: 'c'.repeat(32) },
        keyFiles: [], indexCandidates: [], issues: [], limitations: ['仅合成组件预览'],
    };
}
</script>

<template>
    <ApDiagnostics
        :environment="{ appVersion: '0.1.0', electron: '44.7.0', node: '24.19.0', platform: 'win32', architecture: 'x64', mode: 'foundation' }"
        :status="status"
        :directory="directory"
        :report="report"
        :client-directory="clientDirectory"
        :client-inventory="clientInventory"
        :error="failure ? { code: '材料摘要校验失败（模拟）', detail: '示例：未能读取客户端清单索引；此前保存的客户端绑定目录仍保留。' } : null"
        @start="status = { ...status, state: 'READY', instanceId: 'preview-readonly-inspector' }"
        @stop="status = { ...status, state: 'STOPPED', instanceId: null }"
        @choose-client="clientDirectory = 'D:\\Preview\\OfficialClient'"
        @inspect-client="inspectClient"
        @choose-bundle="directory = 'D:\\Preview\\ReadOnlyArtifacts'"
        @inspect-bundle="inspect"
    />
</template>
