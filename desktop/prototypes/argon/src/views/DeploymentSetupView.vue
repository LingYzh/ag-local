<script setup>
import { computed, ref } from 'vue';
import {
    AgBadge,
    AgButton,
    AgCard,
    AgInput,
    AgNotice,
    AgPathPlate,
    AgProgressTrack,
} from '../components/ui';
import BrandMark from '../components/visual/BrandMark.vue';
import { useSyntheticEngine } from '../composables/useSyntheticEngine';
import { validateSaveName } from '../contracts/validation';

const engine = useSyntheticEngine();
const setup = engine.setup;
const nameTouched = ref(false);

const setupLocked = computed(() => {
    return setup.state === 'preparing' || setup.state === 'confirming' || Boolean(setup.pendingPreparation);
});

const clientRecognized = computed(() => Boolean(setup.clientDirectory && setup.clientVersion));

const effectiveName = computed({
    get() {
        return setup.pendingPreparation ? setup.pendingPreparation.name : setup.newSaveName;
    },
    set(val) {
        if (!setupLocked.value) {
            setup.newSaveName = val;
            nameTouched.value = true;
        }
    },
});

const newSaveError = computed(() => {
    if (!setup.isCreating || setup.pendingPreparation) {
        return '';
    }
    if (!nameTouched.value && setup.newSaveName.trim() !== '') {
        return '';
    }
    return validateSaveName(setup.newSaveName) ?? '';
});

const primaryLabel = computed(() => {
    if (setup.pendingPreparation) {
        return setup.retryLabel || '继续上次准备';
    }
    if (setup.state === 'preparing') {
        return '正在准备本地环境…';
    }
    if (setup.state === 'confirming') {
        return '等待 Windows 系统确认…';
    }
    return '完成绑定并准备本地存档';
});

const canSubmitSetup = computed(() => {
    if (setup.state === 'preparing' || setup.state === 'confirming') {
        return false;
    }
    if (setup.pendingPreparation) {
        return true;
    }
    if (!clientRecognized.value) {
        return false;
    }
    if (setup.isCreating) {
        return !validateSaveName(setup.newSaveName);
    }
    return Boolean(setup.selectedSaveId);
});

function handlePrimary() {
    nameTouched.value = true;
    engine.submitSetup(false);
}
</script>

<template>
    <div class="setup-shell">
        <header class="setup-mast">
            <div class="setup-mast__brand">
                <BrandMark :active="setup.state === 'preparing' || setup.state === 'confirming'" />
                <div>
                    <p class="setup-mast__eyebrow ag-mono">MASURCA REGULUS // INITIAL CALIBRATION</p>
                    <h1 class="setup-mast__title">本地部署首次配置</h1>
                </div>
            </div>
            <AgButton variant="ghost" size="sm" @click="engine.appMode.value = 'console'">
                返回控制台
            </AgButton>
        </header>

        <!-- Discovery Gate: Checking or Failed -->
        <AgCard v-if="engine.setupDiscoveryState.value === 'checking'" index-label="GATE // DISCOVERY" title="正在核查本机部署状态">
            <AgProgressTrack
                stage="探测本地客户端、存档目录与未完成准备记录"
                :percent="null"
                detail="正在异步扫描本地运行清单…"
                status="active"
            />
        </AgCard>

        <AgCard v-else-if="engine.setupDiscoveryState.value === 'failed'" index-label="GATE // RETRY REQUIRED" title="读取本机部署状态失败" :accent="true">
            <AgNotice tone="danger" title="初始化检查未通过">
                {{ engine.setupDiscoveryError.value }}
            </AgNotice>
            <div class="setup-gate-cta">
                <AgButton variant="primary" size="lg" @click="engine.retrySetupDiscovery">
                    重试配置检查
                </AgButton>
            </div>
        </AgCard>

        <!-- Complete State -->
        <AgCard v-else-if="setup.state === 'complete'" index-label="CALIBRATED // STANDBY" title="首次配置已完成" :accent="true">
            <AgNotice tone="success" title="绑定与初始化就绪（未自动启动游戏）">
                已绑定客户端目录与活动存档。本地服务与游戏客户端当前均未自动启动，请前往控制台按需手动启动。
            </AgNotice>

            <div class="setup-complete-paths">
                <AgPathPlate
                    label="已绑定官方客户端"
                    :path="setup.clientDirectory"
                    status="verified"
                    :status-text="setup.clientVersion || '已识别'"
                />
                <AgPathPlate
                    label="本地存档父位置"
                    :path="setup.dataDirectory"
                    status="verified"
                />
            </div>

            <div class="setup-actions">
                <AgButton variant="primary" size="lg" @click="engine.enterConsoleFromSetup">
                    前往指挥台 →
                </AgButton>
                <AgButton variant="ghost" @click="setup.state = 'idle'">
                    重新查看配置项
                </AgButton>
            </div>
        </AgCard>

        <!-- Standard Onboarding Steps -->
        <div v-else class="setup-grid">
            <AgNotice
                v-if="setup.pendingPreparation"
                tone="warning"
                title="已保留上次未完成的准备参数（当前锁定修改）"
            >
                检测到上一步系统确认中断；目录、存档名称（<strong class="ag-mono">{{ setup.pendingPreparation.name }}</strong>）与序章选项已锁定保存，请直接点击下方“{{ primaryLabel }}”恢复。
            </AgNotice>

            <AgNotice
                v-if="setup.state === 'confirming'"
                tone="warning"
                title="请在 Windows 原生窗口中确认操作"
            >
                请留意操作系统弹出的安全或凭据确认窗口；本配置向导不会索取或缓存系统密码。
            </AgNotice>

            <AgNotice
                v-if="setup.errorText"
                tone="danger"
                title="无法继续当前步骤"
            >
                {{ setup.errorText }}
            </AgNotice>

            <AgProgressTrack
                v-if="setup.state === 'preparing' || setup.state === 'confirming' || (setup.state === 'failed' && setup.progress)"
                :stage="setup.stage || '正在准备环境'"
                :percent="setup.progress?.percent ?? null"
                :detail="setup.progress?.detail || ''"
                :elapsed-seconds="setup.progress?.elapsedSeconds ?? null"
                :status="setup.state === 'failed' ? 'failed' : setup.state === 'confirming' ? 'confirming' : 'active'"
            />

            <!-- STEP 01: CLIENT DIRECTORY -->
            <AgCard index-label="STEP 01 // CLIENT DIRECTORY" title="绑定官服客户端目录">
                <template #action>
                    <AgBadge :tone="clientRecognized ? 'success' : 'warning'">
                        {{ clientRecognized ? '受支持的官方版本' : '目录未识别 · 不可提交' }}
                    </AgBadge>
                </template>

                <AgPathPlate
                    label="官服客户端安装根目录"
                    :path="setup.clientDirectory"
                    :status="clientRecognized ? 'verified' : 'warning'"
                    :status-text="setup.clientVersion || '缺少核心版本索引文件'"
                />

                <AgNotice v-if="!clientRecognized" tone="danger" title="未识别到可用官服客户端">
                    请更换为包含完整官服安装文件的客户端目录，否则下一步与提交按钮将保持锁定。
                </AgNotice>

                <div class="setup-step-actions">
                    <AgButton
                        variant="secondary"
                        :disabled="setupLocked"
                        @click="engine.chooseSetupClient(clientRecognized ? 'long' : 'recognized')"
                    >
                        更换客户端目录
                    </AgButton>
                </div>
            </AgCard>

            <!-- STEP 02: SELECT OR CREATE ONE SAVE -->
            <AgCard index-label="STEP 02 // ARCHIVE SELECTION" title="选择已有存档或初始化新存档">
                <template #action>
                    <div class="setup-mode-switch" role="tablist" aria-label="存档来源模式">
                        <AgButton
                            :variant="!setup.isCreating ? 'primary' : 'secondary'"
                            size="sm"
                            :disabled="setupLocked"
                            @click="engine.selectSetupSave(setup.selectedSaveId || setup.saves[0]?.id)"
                        >
                            选择已有存档
                        </AgButton>
                        <AgButton
                            :variant="setup.isCreating ? 'primary' : 'secondary'"
                            size="sm"
                            :disabled="setupLocked"
                            @click="engine.toggleSetupNewSave"
                        >
                            新建本地存档
                        </AgButton>
                    </div>
                </template>

                <!-- Existing Save Picker -->
                <div v-if="!setup.isCreating" class="setup-existing">
                    <ul class="setup-save-list" aria-label="可供选择的已有存档">
                        <li
                            v-for="s in setup.saves"
                            :key="s.id"
                            class="setup-save-item"
                            :class="{ 'setup-save-item--selected': setup.selectedSaveId === s.id }"
                        >
                            <div class="setup-save-item__main">
                                <div class="setup-save-item__top">
                                    <strong>{{ s.name }}</strong>
                                    <AgBadge size="sm" :tone="s.origin === 'inherited' ? 'telemetry' : 'neutral'">
                                        {{ s.origin === 'inherited' ? '官方继承档' : '新建档' }}
                                    </AgBadge>
                                </div>
                                <span class="ag-mono setup-save-item__meta">
                                    {{ s.nickname || '昵称暂不可读取' }} ·
                                    {{ typeof s.level === 'number' ? `Lv.${s.level}` : '等级暂不可读取' }} ·
                                    {{ s.lastUsedLabel }}
                                </span>
                            </div>
                            <AgButton
                                :variant="setup.selectedSaveId === s.id ? 'primary' : 'secondary'"
                                size="sm"
                                :disabled="setupLocked"
                                @click="engine.selectSetupSave(s.id)"
                            >
                                {{ setup.selectedSaveId === s.id ? '已选定' : '选择' }}
                            </AgButton>
                        </li>
                    </ul>

                    <div class="setup-step-actions">
                        <AgButton
                            variant="ghost"
                            size="sm"
                            :disabled="setupLocked"
                            @click="engine.addSetupExistingSave(false)"
                        >
                            + 从磁盘导入已有存档
                        </AgButton>
                    </div>
                </div>

                <!-- New Save Mode -->
                <div v-else class="setup-new-form">
                    <div class="setup-new-grid">
                        <AgInput
                            v-model="effectiveName"
                            label="新存档名称"
                            placeholder="1~60 字，不支持全角空格"
                            :maxlength="60"
                            :show-count="true"
                            :required="true"
                            :error="newSaveError"
                            :disabled="setupLocked"
                        />

                        <div class="setup-datadir-col">
                            <AgPathPlate
                                label="新存档存放父位置"
                                :path="setup.dataDirectory"
                                status="neutral"
                            />
                            <AgButton
                                variant="ghost"
                                size="sm"
                                :disabled="setupLocked"
                                @click="engine.chooseSetupDataDir"
                            >
                                更改存档目录
                            </AgButton>
                        </div>
                    </div>

                    <label class="setup-check">
                        <input
                            v-model="setup.skipPrologue"
                            type="checkbox"
                            :disabled="setupLocked"
                        />
                        <span>跳过序章剧情并直接初始化大厅进度</span>
                    </label>
                </div>
            </AgCard>

            <!-- Submit Bar -->
            <div class="setup-footer">
                <AgButton
                    variant="primary"
                    size="lg"
                    :busy="setup.state === 'preparing' || setup.state === 'confirming'"
                    :disabled="!canSubmitSetup"
                    @click="handlePrimary"
                >
                    {{ primaryLabel }}
                </AgButton>
                <span class="setup-footer__hint">
                    完成绑定后不会自动开启游戏；您可在控制台内独立控制开服与启动客户端。
                </span>
            </div>
        </div>
    </div>
</template>

<style scoped>
.setup-shell {
    display: grid;
    width: min(100%, 940px);
    margin: 0 auto;
    gap: var(--ag-space-5);
}

.setup-mast {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: var(--ag-space-3);
    padding-bottom: var(--ag-space-4);
    border-bottom: 1px solid var(--ag-border);
}

.setup-mast__brand {
    display: flex;
    align-items: center;
    gap: var(--ag-space-3);
}

.setup-mast__eyebrow {
    margin: 0 0 3px;
    color: var(--ag-accent);
    font-size: var(--ag-text-micro);
    letter-spacing: 0.14em;
}

.setup-mast__title {
    margin: 0;
    font-family: var(--ag-font-editorial);
    font-size: var(--ag-text-h1);
    font-weight: 600;
}

.setup-grid {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-4);
}

.setup-gate-cta,
.setup-actions,
.setup-step-actions,
.setup-mode-switch {
    display: flex;
    flex-wrap: wrap;
    gap: var(--ag-space-2);
}

.setup-complete-paths {
    display: grid;
    gap: var(--ag-space-3);
}

.setup-existing,
.setup-new-form {
    display: grid;
    min-width: 0;
    gap: var(--ag-space-3);
}

.setup-save-list {
    display: grid;
    gap: 8px;
    margin: 0;
    padding: 0;
    list-style: none;
}

.setup-save-item {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 10px 14px;
    padding: 12px 14px;
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-recessed);
}

.setup-save-item--selected {
    border-color: var(--ag-border-accent);
    background: color-mix(in srgb, var(--ag-accent-soft) 50%, var(--ag-bg-elevated));
}

.setup-save-item__main {
    display: grid;
    min-width: 0;
    flex: 1 1 220px;
    gap: 4px;
}

.setup-save-item__top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
}

.setup-save-item__meta {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
    overflow-wrap: anywhere;
}

.setup-new-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: var(--ag-space-4);
    align-items: start;
}

.setup-datadir-col {
    display: grid;
    min-width: 0;
    justify-items: start;
    gap: 8px;
}

.setup-check {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    font-size: var(--ag-text-sm);
    color: var(--ag-ink-primary);
    cursor: pointer;
}

.setup-check input {
    width: 16px;
    height: 16px;
    accent-color: var(--ag-accent);
}

.setup-footer {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: var(--ag-space-3);
    padding: var(--ag-space-4);
    border: 1px solid var(--ag-border);
    border-radius: var(--ag-radius-md);
    background: var(--ag-bg-surface);
}

.setup-footer__hint {
    color: var(--ag-ink-muted);
    font-size: var(--ag-text-xs);
}

@media (max-width: 720px) {
    .setup-new-grid {
        grid-template-columns: minmax(0, 1fr);
    }
}
</style>