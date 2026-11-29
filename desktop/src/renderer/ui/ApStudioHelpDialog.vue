<script setup lang="ts">
import ApButton from './ApButton.vue';
import ApStudioScroll from './ApStudioScroll.vue';
import ApViewerDialog from './ApViewerDialog.vue';

const emit = defineEmits<{ close: [] }>();

const groups = [
    {
        title: '鼠标与触控',
        items: [
            { keys: ['左键拖动'], label: '环绕旋转视角' },
            { keys: ['右键拖动'], label: '平移观察焦点（未锁定时）' },
            { keys: ['滚轮'], label: '缩放镜距' },
            { keys: ['视角导航球'], label: '点击 6 向快速对齐，拖动直接旋转' },
        ],
    },
    {
        title: '动作与时间轴',
        items: [
            { keys: ['Space'], label: '播放 / 暂停当前动作' },
            { keys: ['←', '→'], label: '逐帧后退 / 前进（30 FPS）' },
            { keys: ['Shift', 'R'], label: '从第 0 帧重播动作' },
            { keys: ['时间轴拖动'], label: '悬停预览任意时间点，点击或拖动寻帧' },
        ],
    },
    {
        title: '视口与 Studio 工具',
        items: [
            { keys: ['R'], label: '重置视角与模型位置' },
            { keys: ['F'], label: '锁定 / 解锁相机平移' },
            { keys: ['H'], label: '隐藏 / 显示全部浮动界面（纯净观赏）' },
            { keys: ['C'], label: '打开截图预览弹窗' },
            { keys: ['Shift', 'C'], label: '直接保存当前画面 PNG' },
            { keys: ['?'], label: '打开 / 关闭本操作指南' },
        ],
    },
    {
        title: '键盘微调（按 T 切换镜头 / 模型）',
        items: [
            { keys: ['T'], label: '切换键盘操控目标（镜头 / 模型）' },
            { keys: ['W', 'A', 'S', 'D'], label: '镜头平移/环绕 或 模型前后左右移动' },
            { keys: ['Q', 'E'], label: '升降或旋转模型 / 缩放镜头' },
            { keys: ['+', '-'], label: '快捷放大 / 缩小视距' },
        ],
    },
];
</script>

<template>
    <ApViewerDialog title="Studio 快捷操作指南" @cancel="emit('close')">
        <ApStudioScroll max-height="58vh" content-class="help-sections">
            <section v-for="group in groups" :key="group.title" class="help-group">
                <h4>{{ group.title }}</h4>
                <ul>
                    <li v-for="item in group.items" :key="item.label">
                        <span class="label">{{ item.label }}</span>
                        <span class="keys">
                            <kbd v-for="key in item.keys" :key="key">{{ key }}</kbd>
                        </span>
                    </li>
                </ul>
            </section>
        </ApStudioScroll>
        <template #actions>
            <ApButton variant="primary" size="sm" @click="emit('close')">知道了</ApButton>
        </template>
    </ApViewerDialog>
</template>

<style scoped>
:deep(.help-sections) {
    display: grid;
    gap: 14px;
}

.help-group h4 {
    margin: 0 0 6px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--ag-ink-muted);
}

ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 5px;
}

li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 5px 8px;
    border-radius: 6px;
    background: var(--ag-bg-surface);
    border: 1px solid var(--ag-border);
}

.label {
    font-size: 12px;
    color: var(--ag-ink-primary);
}

.keys {
    display: inline-flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 4px;
    flex-shrink: 0;
}

kbd {
    padding: 2px 6px;
    border-radius: 4px;
    border: 1px solid var(--ag-border-strong);
    background: var(--ag-bg-elevated);
    font: 600 11px var(--ag-font-mono);
    color: var(--ag-ink-primary);
    box-shadow: 0 1px 0 var(--ag-border);
}
</style>
