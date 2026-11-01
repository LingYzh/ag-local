<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { UNumberInput, USelect, UTextarea, UTextField } from '@lingyzh/ui'
import ApBadge from './ApBadge.vue'
import ApGmItemCatalog from './ApGmItemCatalog.vue'
import ApButton from './ApButton.vue'
import ApCard from './ApCard.vue'
import ApEmptyState from './ApEmptyState.vue'
import ApIcon from './ApIcon.vue'
import ApNotice from './ApNotice.vue'
import ApTabs from './ApTabs.vue'
import type { GmCatalogItem, GmCharacterOption, GmHistoryEntry, GmSubmitPayload, GmWorkspaceTab } from './gm-types'

interface Props {
    embedded?: boolean
    ready: boolean
    busy?: boolean
    revision?: number | null
    items: GmCatalogItem[]
    characters: GmCharacterOption[]
    history: GmHistoryEntry[]
    error?: string | null
    success?: string | null
}

interface AttachmentDraft {
    key: number
    itemId: string
    num: number | null
}

const props = withDefaults(defineProps<Props>(), {
    embedded: false,
    busy: false,
    revision: null,
    error: null,
    success: null,
})

const emit = defineEmits<{
    submit: [payload: GmSubmitPayload]
    refresh: []
}>()

const tabs = [
    { id: 'mail', label: '自定义邮件' },
    { id: 'message', label: '修正者消息' },
    { id: 'history', label: '发送记录' },
]

const activeTab = ref<GmWorkspaceTab>('mail')
const mailTitle = ref('')
const mailSender = ref('Masurca Regulus')
const mailBody = ref('')
const expiryDays = ref<number | null>(30)
const attachments = ref<AttachmentDraft[]>([])
const characterId = ref('')
const messageBody = ref('')
const submissionLocked = ref(false)
let nextAttachmentKey = 1

const formDisabled = computed(() => props.busy || submissionLocked.value)
const selectedItemIds = computed(() => attachments.value.map(attachment => attachment.itemId).filter(Boolean))
const itemById = computed(() => new Map(props.items.map(item => [item.id, item])))
function selectAttachment(item: GmCatalogItem): void {
    if (formDisabled.value || selectedItemIds.value.includes(item.id) || selectedItemIds.value.length >= 12) return
    const empty = attachments.value.find(attachment => !attachment.itemId)
    if (empty) {
        empty.itemId = item.id
    } else if (attachments.value.length < 12) {
        attachments.value.push({ key: nextAttachmentKey++, itemId: item.id, num: 1 })
    }
}
const characterOptions = computed(() => {
    return [
        { value: '', label: '请选择发信修正者' },
        ...props.characters.map((character) => ({
            value: character.id,
            label: character.name,
        })),
    ]
})

const mailAttachmentPreview = computed(() => {
    return attachments.value
        .filter((attachment) => attachment.itemId)
        .map((attachment) => {
            const item = itemById.value.get(attachment.itemId)
            return {
                id: attachment.itemId,
                name: item?.name ?? '目录中的物品',
                num: attachment.num,
            }
        })
})
const selectedCharacter = computed(() => {
    return props.characters.find((character) => character.id === characterId.value) ?? null
})
const mailFormValid = computed(() => {
    const validExpiry = Number.isInteger(expiryDays.value)
        && expiryDays.value !== null
        && expiryDays.value >= 1
        && expiryDays.value <= 365
    const validAttachments = attachments.value.every((attachment) => {
        return !attachment.itemId
            || (Number.isInteger(attachment.num)
                && attachment.num !== null
                && attachment.num >= 1
                && attachment.num <= 1_000_000)
    })
    const chosenIds = attachments.value
        .map((attachment) => attachment.itemId)
        .filter(Boolean)
    const uniqueAttachments = new Set(chosenIds).size === chosenIds.length

    return Boolean(
        mailTitle.value.trim()
        && mailSender.value.trim()
        && mailBody.value.trim()
        && validExpiry
        && validAttachments
        && uniqueAttachments,
    )
})
const messageFormValid = computed(() => {
    return Boolean(characterId.value && messageBody.value.trim())
})
const canSubmitMail = computed(() => props.ready && !formDisabled.value && mailFormValid.value)
const canSubmitMessage = computed(() => props.ready && !formDisabled.value && messageFormValid.value)

function removeAttachment(key: number): void {
    if (formDisabled.value) return
    attachments.value = attachments.value.filter((attachment) => attachment.key !== key)
}

function releaseSubmissionLockIfUnclaimed(): void {
    window.setTimeout(() => {
        if (!props.busy) {
            submissionLocked.value = false
        }
    }, 700)
}

function submitMail(): void {
    if (!canSubmitMail.value) return

    const payload: GmSubmitPayload = {
        kind: 'mail',
        title: mailTitle.value.trim(),
        sender: mailSender.value.trim(),
        body: mailBody.value.trim(),
        expiryDays: expiryDays.value as number,
        attachments: attachments.value
            .filter((attachment) => attachment.itemId)
            .map((attachment) => ({
                id: attachment.itemId,
                num: attachment.num as number,
            })),
    }

    submissionLocked.value = true
    emit('submit', payload)
    releaseSubmissionLockIfUnclaimed()
}

function submitMessage(): void {
    if (!canSubmitMessage.value) return

    const payload: GmSubmitPayload = {
        kind: 'message',
        characterId: characterId.value,
        body: messageBody.value.trim(),
    }

    submissionLocked.value = true
    emit('submit', payload)
    releaseSubmissionLockIfUnclaimed()
}

watch(
    () => props.busy,
    (busy) => {
        if (!busy) {
            submissionLocked.value = false
        }
    },
)

function historyKindLabel(entry: GmHistoryEntry): string {
    return entry.kind === 'mail' ? '邮件' : '修正者消息'
}

function historyTime(createdAt: number): string {
    return new Intl.DateTimeFormat('zh-HK', {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false,
    }).format(new Date(createdAt))
}

function historyResultClass(delivery: GmHistoryEntry['delivery']): string {
    return delivery === 'saved'
        ? 'ap-gm-workspace__history-result--success'
        : 'ap-gm-workspace__history-result--failed'
}

function historyResultLabel(delivery: GmHistoryEntry['delivery']): string {
    return delivery === 'saved' ? '已保存' : '未完成'
}
</script>

<template>
    <div class="ap-gm-workspace" :class="{ 'ap-gm-workspace--embedded': props.embedded }">
        <header class="ap-gm-workspace__masthead">
            <div class="ap-gm-workspace__brand">
                <div class="ap-gm-workspace__monogram" aria-hidden="true">MR</div>
                <div class="ap-gm-workspace__brand-copy">
                    <span>MASURCA REGULUS</span>
                    <small>LOCAL GAME MASTER</small>
                </div>
            </div>
            <div class="ap-gm-workspace__masthead-meta">
                <span class="ap-gm-workspace__edition">本地存档工作台</span>
                <ApBadge :tone="props.ready ? 'success' : 'warning'">
                    {{ props.ready ? '存档已就绪' : '离线编辑' }}
                </ApBadge>
            </div>
        </header>

        <div class="ap-gm-workspace__body">
            <main class="ap-gm-workspace__editor" aria-label="GM 工作台编辑区">
                <div class="ap-gm-workspace__editor-scroll">
                    <div class="ap-gm-workspace__intro">
                        <div>
                            <p class="ap-gm-workspace__eyebrow">GM · LOCAL ARCHIVE</p>
                            <h1>GM 工作台</h1>
                            <p>管理系统邮件与修正者消息，并查看本地发送记录。</p>
                        </div>
                        <div class="ap-gm-workspace__revision">
                            <span>存档修订</span>
                            <strong>{{ props.revision === null ? '—' : 'REV ' + props.revision }}</strong>
                        </div>
                    </div>

                    <ApNotice
                        v-if="props.error"
                        class="ap-gm-workspace__feedback"
                        tone="danger"
                        title="操作未完成"
                    >
                        {{ props.error }}
                    </ApNotice>
                    <ApNotice
                        v-else-if="props.success"
                        class="ap-gm-workspace__feedback"
                        tone="success"
                        title="操作完成"
                    >
                        {{ props.success }}
                    </ApNotice>
                    <ApNotice
                        v-else-if="!props.ready"
                        class="ap-gm-workspace__feedback"
                        tone="neutral"
                        title="当前可离线编辑"
                    >
                        草稿会保留在当前界面；发送操作需要本地存档就绪。
                    </ApNotice>

                    <ApTabs
                        v-model="activeTab"
                        :items="tabs"
                        label="GM 工作台功能"
                    >
                        <template #default="{ activeId }">
                            <section v-if="activeId === 'mail'" class="ap-gm-workspace__tab-panel">
                                <div class="ap-gm-workspace__section-heading">
                                    <div>
                                        <p class="ap-gm-workspace__eyebrow">MAIL COMPOSITION</p>
                                        <h2>自定义邮件</h2>
                                    </div>
                                    <span class="ap-gm-workspace__section-note">目标固定为当前本地存档</span>
                                </div>

                                <ApCard
                                    class="ap-gm-workspace__form-card"
                                    title="邮件内容"
                                    description="撰写标题、发件人和正文，设置邮件有效期。"
                                >
                                    <div class="ap-gm-workspace__form-stack">
                                        <UTextField
                                            v-model="mailTitle"
                                            label="邮件标题"
                                            placeholder="输入邮件标题"
                                            maxlength="80"
                                            :disabled="formDisabled"
                                            required
                                        />
                                        <div class="ap-gm-workspace__form-row">
                                            <UTextField
                                                v-model="mailSender"
                                                label="发件人"
                                                placeholder="输入发件人名称"
                                                maxlength="40"
                                                :disabled="formDisabled"
                                                required
                                            />
                                            <UNumberInput
                                                v-model="expiryDays"
                                                label="有效天数"
                                                :min="1"
                                                :max="365"
                                                :step="1"
                                                suffix="天"
                                                :disabled="formDisabled"
                                                required
                                            />
                                        </div>
                                        <UTextarea
                                            v-model="mailBody"
                                            label="邮件正文"
                                            placeholder="写下要发送给玩家的内容"
                                            :rows="5"
                                            maxlength="1000"
                                            :disabled="formDisabled"
                                            required
                                        />
                                    </div>
                                </ApCard>

                                <ApCard
                                    class="ap-gm-workspace__form-card"
                                    title="附件"
                                    description="按名称、ID 或分类查找物品，最多添加 12 项附件。"
                                >
                                    <div v-if="props.items.length" class="ap-gm-workspace__attachment-list">
                                        <div
                                            v-for="attachment in attachments"
                                            :key="attachment.key"
                                            class="ap-gm-workspace__attachment-row"
                                        >
                                            <div class="ap-gm-workspace__attachment-item ap-gm-workspace__selected-item">
                                                <strong>{{ itemById.get(attachment.itemId)?.name ?? '请从下方目录添加物品' }}</strong>
                                                <small v-if="attachment.itemId">ID {{ attachment.itemId }} · {{ itemById.get(attachment.itemId)?.categoryName ?? '其他物品' }}</small>
                                            </div>
                                            <UNumberInput
                                                v-model="attachment.num"
                                                class="ap-gm-workspace__attachment-quantity"
                                                label="数量"
                                                :min="1"
                                                :max="1_000_000"
                                                :step="1"
                                                :disabled="formDisabled || !attachment.itemId"
                                            />
                                            <ApButton
                                                v-if="attachment.itemId || attachments.length > 1"
                                                class="ap-gm-workspace__remove-attachment"
                                                variant="ghost"
                                                :disabled="formDisabled"
                                                :aria-label="'移除第 ' + (attachment.key) + ' 个附件行'"
                                                @click="removeAttachment(attachment.key)"
                                            >
                                                移除
                                            </ApButton>
                                        </div>
                                        <ApGmItemCatalog
                                            :items="props.items"
                                            :selected-ids="selectedItemIds"
                                            :disabled="formDisabled"
                                            @select="selectAttachment"
                                        />
                                        <p class="ap-gm-workspace__catalog-note">未开封礼包可作为附件入库；使用或开箱以已支持的游戏功能为准。</p>
                                    </div>
                                    <ApEmptyState
                                        v-else
                                        title="物品目录暂不可用"
                                        description="物品选项将在目录载入后显示。"
                                    />
                                </ApCard>

                                <div class="ap-gm-workspace__submit-row">
                                    <div class="ap-gm-workspace__submit-hint">
                                        <ApIcon name="archive" :size="18" />
                                        <span>
                                            {{ props.ready ? '发送至当前本地存档' : '等待本地存档就绪后发送' }}
                                        </span>
                                    </div>
                                    <ApButton
                                        class="ap-gm-workspace__submit-button"
                                        :busy="props.busy"
                                        :disabled="!canSubmitMail"
                                        aria-label="发送邮件到当前本地存档"
                                        @click="submitMail"
                                    >
                                        发送邮件
                                    </ApButton>
                                </div>
                            </section>

                            <section v-else-if="activeId === 'message'" class="ap-gm-workspace__tab-panel">
                                <div class="ap-gm-workspace__section-heading">
                                    <div>
                                        <p class="ap-gm-workspace__eyebrow">CHARACTER MESSAGE</p>
                                        <h2>修正者消息</h2>
                                    </div>
                                            <span class="ap-gm-workspace__section-note">选择消息发信者</span>
                                </div>

                                <ApCard
                                    class="ap-gm-workspace__form-card"
                                    title="消息内容"
                                    description="以选定修正者身份，向当前本地管理员发送消息。"
                                >
                                    <div class="ap-gm-workspace__form-stack">
                                        <USelect
                                            v-model="characterId"
                                            :items="characterOptions"
                                            label="发信修正者"
                                            :disabled="formDisabled || !props.characters.length"
                                            required
                                        />
                                        <p v-if="!props.characters.length" class="ap-gm-workspace__field-help">
                                            修正者目录暂不可用。
                                        </p>
                                        <UTextarea
                                            v-model="messageBody"
                                            label="消息正文"
                                            placeholder="输入修正者消息"
                                            :rows="8"
                                            maxlength="1000"
                                            :disabled="formDisabled"
                                            required
                                        />
                                    </div>
                                </ApCard>

                                <div class="ap-gm-workspace__submit-row">
                                    <div class="ap-gm-workspace__submit-hint">
                                        <ApIcon name="archive" :size="18" />
                                        <span>
                                            {{ props.ready ? '发送至当前本地存档' : '等待本地存档就绪后发送' }}
                                        </span>
                                    </div>
                                    <ApButton
                                        class="ap-gm-workspace__submit-button"
                                        :busy="props.busy"
                                        :disabled="!canSubmitMessage"
                                            aria-label="以选定修正者身份发送消息到当前本地存档"
                                        @click="submitMessage"
                                    >
                                        发送消息
                                    </ApButton>
                                </div>
                            </section>

                            <section v-else class="ap-gm-workspace__tab-panel">
                                <div class="ap-gm-workspace__section-heading">
                                    <div>
                                        <p class="ap-gm-workspace__eyebrow">LOCAL SEND HISTORY</p>
                                        <h2>发送记录</h2>
                                    </div>
                                    <ApButton
                                        variant="secondary"
                                        :disabled="props.busy"
                                        aria-label="刷新发送记录"
                                        @click="emit('refresh')"
                                    >
                                        <ApIcon name="refresh" :size="16" />
                                        刷新
                                    </ApButton>
                                </div>

                                <table v-if="props.history.length" class="ap-gm-workspace__history-table">
                                    <caption class="ap-gm-workspace__sr-only">GM 发送记录</caption>
                                    <thead>
                                        <tr>
                                            <th scope="col">类型</th>
                                            <th scope="col">摘要</th>
                                            <th scope="col">时间</th>
                                            <th scope="col">结果</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <tr v-for="entry in props.history" :key="entry.id">
                                            <td data-label="类型">
                                                <ApBadge :tone="entry.kind === 'mail' ? 'accent' : 'neutral'">
                                                    {{ historyKindLabel(entry) }}
                                                </ApBadge>
                                            </td>
                                            <td class="ap-gm-workspace__history-summary" data-label="摘要">
                                                {{ entry.title }}
                                            </td>
                                            <td data-label="时间">
                                                <time :datetime="new Date(entry.createdAt).toISOString()">{{ historyTime(entry.createdAt) }}</time>
                                            </td>
                                            <td data-label="结果">
                                                <span
                                                    class="ap-gm-workspace__history-result"
                                                    :class="historyResultClass(entry.delivery)"
                                                >
                                                    {{ historyResultLabel(entry.delivery) }}
                                                </span>
                                            </td>
                                        </tr>
                                    </tbody>
                                </table>
                                <ApEmptyState
                                    v-else
                                    title="还没有发送记录"
                                    description="提交邮件或修正者消息后，记录会显示在这里。"
                                />
                            </section>
                        </template>
                    </ApTabs>
                </div>
            </main>

            <aside class="ap-gm-workspace__preview" aria-label="即时预览与发送目标">
                <div class="ap-gm-workspace__preview-scroll">
                    <div class="ap-gm-workspace__preview-heading">
                        <div>
                            <p class="ap-gm-workspace__eyebrow">LIVE PREVIEW</p>
                            <h2>{{ activeTab === 'history' ? '最近发送' : '即时预览' }}</h2>
                        </div>
                        <div class="ap-gm-workspace__preview-seal" aria-hidden="true">MR</div>
                    </div>

                    <article v-if="activeTab === 'mail'" class="ap-gm-workspace__mail-preview">
                        <div class="ap-gm-workspace__preview-paperline">
                            <span>系统邮件</span>
                            <span>LOCAL ARCHIVE</span>
                        </div>
                        <p class="ap-gm-workspace__mail-kicker">来自 {{ mailSender.trim() || '发件人' }}</p>
                        <h3>{{ mailTitle.trim() || '邮件标题' }}</h3>
                        <div class="ap-gm-workspace__mail-body">
                            {{ mailBody.trim() || '邮件正文会在此处即时呈现。' }}
                        </div>
                        <div class="ap-gm-workspace__mail-meta">
                            <span>有效期</span>
                            <strong>{{ expiryDays ?? '—' }} 天</strong>
                        </div>
                        <div v-if="mailAttachmentPreview.length" class="ap-gm-workspace__mail-attachments">
                            <span>附件</span>
                            <div
                                v-for="attachment in mailAttachmentPreview"
                                :key="attachment.id"
                                class="ap-gm-workspace__mail-attachment"
                            >
                                <span>{{ attachment.name }}</span>
                                <strong>× {{ attachment.num ?? '—' }}</strong>
                            </div>
                        </div>
                    </article>

                    <article v-else-if="activeTab === 'message'" class="ap-gm-workspace__message-preview">
                        <div class="ap-gm-workspace__message-avatar" aria-hidden="true">
                            {{ selectedCharacter?.name.slice(0, 1) ?? '修' }}
                        </div>
                        <p class="ap-gm-workspace__message-recipient">
                            发信人 <strong>{{ selectedCharacter?.name ?? '尚未选择修正者' }}</strong>
                        </p>
                        <div class="ap-gm-workspace__message-bubble">
                            {{ messageBody.trim() || '消息正文会在此处即时呈现。' }}
                        </div>
                        <span class="ap-gm-workspace__message-caption">发送给当前本地管理员 · 本地存档</span>
                    </article>

                    <article v-else class="ap-gm-workspace__recent-preview">
                        <template v-if="props.history.length">
                            <div
                                v-for="entry in props.history.slice(0, 3)"
                                :key="entry.id"
                                class="ap-gm-workspace__recent-entry"
                            >
                                <span class="ap-gm-workspace__recent-marker" aria-hidden="true"></span>
                                <div>
                                    <div class="ap-gm-workspace__recent-title">
                                        <strong>{{ historyKindLabel(entry) }}</strong>
                                        <span>{{ historyTime(entry.createdAt) }}</span>
                                    </div>
                                    <p>{{ entry.title }}</p>
                                    <small>{{ historyResultLabel(entry.delivery) }}</small>
                                </div>
                            </div>
                        </template>
                        <ApEmptyState
                            v-else
                            title="尚无发送记录"
                            description="最近的记录会显示在这里。"
                        />
                    </article>

                    <section class="ap-gm-workspace__target-card" aria-label="固定发送目标">
                        <div class="ap-gm-workspace__target-icon" aria-hidden="true">
                            <ApIcon name="archive" :size="18" />
                        </div>
                        <div>
                            <span>发送目标</span>
                            <strong>当前本地存档</strong>
                            <small>{{ props.revision === null ? '修订版本待读取' : 'Revision ' + props.revision }}</small>
                        </div>
                        <ApBadge :tone="props.ready ? 'success' : 'neutral'">
                            {{ props.ready ? '就绪' : '离线' }}
                        </ApBadge>
                    </section>

                    <ApNotice
                        class="ap-gm-workspace__preview-note"
                        tone="neutral"
                        title="由你手动提交"
                    >
                        当前内容只用于预览，只有点击发送按钮才会进入提交流程。
                    </ApNotice>
                </div>
            </aside>
        </div>
    </div>
</template>

<style scoped>
.ap-gm-workspace__catalog-note {
    margin: 0;
    color: var(--ap-color-muted);
    font-size: 0.72rem;
    line-height: 1.6;
}
.ap-gm-workspace__selected-item {
    display: grid;
    min-width: 0;
    align-content: center;
    gap: 6px;
    overflow-wrap: anywhere;
}
.ap-gm-workspace__selected-item strong { font-size: 0.8rem; font-weight: 500; }
.ap-gm-workspace__selected-item small { font-size: 0.65rem; color: var(--ap-color-muted); }

.ap-gm-workspace {
    display: grid;
    width: 100%;
    height: 100dvh;
    min-width: 320px;
    min-height: 0;
    grid-template-rows: auto minmax(0, 1fr);
    overflow: hidden;
    background: var(--ap-color-page);
    color: var(--ap-color-text);
}

.ap-gm-workspace__masthead {
    display: flex;
    min-width: 0;
    min-height: 76px;
    align-items: center;
    justify-content: space-between;
    gap: 20px;
    padding: 14px clamp(20px, 3.1vw, 46px);
    border-bottom: 1px solid var(--ap-color-border);
    background: var(--ap-color-surface);
}

.ap-gm-workspace__brand,
.ap-gm-workspace__masthead-meta {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 13px;
}

.ap-gm-workspace__monogram {
    display: grid;
    width: 38px;
    height: 38px;
    flex: 0 0 auto;
    place-items: center;
    border: 1px solid color-mix(in srgb, var(--ap-color-accent) 42%, var(--ap-color-border));
    border-radius: 50%;
    color: var(--ap-color-accent);
    font-family: var(--ap-console-font-editorial);
    font-size: 13px;
    letter-spacing: 0.06em;
}

.ap-gm-workspace__brand-copy {
    display: grid;
    gap: 3px;
}

.ap-gm-workspace__brand-copy > span {
    font-size: 0.71rem;
    font-weight: 700;
    letter-spacing: 0.14em;
}

.ap-gm-workspace__brand-copy small,
.ap-gm-workspace__edition {
    color: var(--ap-color-muted);
    font-size: 0.68rem;
    letter-spacing: 0.11em;
}

.ap-gm-workspace__masthead-meta {
    justify-content: flex-end;
}

.ap-gm-workspace__body {
    display: grid;
    min-width: 0;
    min-height: 0;
    grid-template-columns: minmax(0, 2.05fr) minmax(280px, 0.95fr);
    gap: clamp(20px, 2.4vw, 36px);
    padding: 24px clamp(20px, 3.1vw, 46px) 26px;
    overflow: hidden;
}

.ap-gm-workspace__editor,
.ap-gm-workspace__preview {
    min-width: 0;
    min-height: 0;
    overflow: hidden;
}

.ap-gm-workspace__editor-scroll,
.ap-gm-workspace__preview-scroll {
    min-width: 0;
    min-height: 0;
    height: 100%;
    overflow-x: hidden;
    overflow-y: auto;
    overscroll-behavior: contain;
    scrollbar-gutter: stable;
}

.ap-gm-workspace__editor-scroll {
    padding: 0 4px 24px 0;
}

.ap-gm-workspace__intro {
    display: flex;
    min-width: 0;
    align-items: flex-end;
    justify-content: space-between;
    gap: 24px;
    margin: 0 0 22px;
}

.ap-gm-workspace__eyebrow {
    margin: 0 0 8px;
    color: var(--ap-color-accent);
    font-size: 0.67rem;
    font-weight: 700;
    letter-spacing: 0.13em;
    text-transform: uppercase;
}

.ap-gm-workspace__intro h1,
.ap-gm-workspace__preview-heading h2,
.ap-gm-workspace__section-heading h2 {
    margin: 0;
    font-family: var(--ap-console-font-editorial);
    font-weight: 600;
    letter-spacing: -0.025em;
}

.ap-gm-workspace__intro h1 {
    font-size: clamp(1.8rem, 3vw, 2.25rem);
    line-height: 1.18;
}

.ap-gm-workspace__intro > div:first-child > p:last-child {
    margin: 9px 0 0;
    color: var(--ap-color-muted);
    font-size: 0.85rem;
    line-height: 1.55;
}

.ap-gm-workspace__revision {
    display: grid;
    flex: 0 0 auto;
    gap: 4px;
    padding-bottom: 3px;
    text-align: right;
}

.ap-gm-workspace__revision span {
    color: var(--ap-color-muted);
    font-size: 0.7rem;
}

.ap-gm-workspace__revision strong {
    font-size: 0.8rem;
    letter-spacing: 0.04em;
}

.ap-gm-workspace__feedback {
    margin-bottom: 18px;
}

.ap-gm-workspace__tab-panel {
    display: grid;
    min-width: 0;
    gap: 14px;
    padding-top: 15px;
}

.ap-gm-workspace__section-heading {
    display: flex;
    min-width: 0;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
    padding: 3px 0 2px;
}

.ap-gm-workspace__section-heading .ap-gm-workspace__eyebrow {
    margin-bottom: 5px;
}

.ap-gm-workspace__section-heading h2 {
    font-size: 1.15rem;
}

.ap-gm-workspace__section-note {
    color: var(--ap-color-muted);
    font-size: 0.74rem;
    text-align: right;
}

.ap-gm-workspace__form-card {
    min-width: 0;
}

.ap-gm-workspace__form-stack {
    display: grid;
    min-width: 0;
    gap: 15px;
}

.ap-gm-workspace__form-row {
    display: grid;
    min-width: 0;
    grid-template-columns: minmax(0, 1.4fr) minmax(150px, 0.8fr);
    gap: 14px;
}

.ap-gm-workspace__attachment-list {
    display: grid;
    gap: 12px;
}

.ap-gm-workspace__attachment-row {
    display: grid;
    min-width: 0;
    grid-template-columns: minmax(0, 1fr) minmax(112px, 0.33fr) auto;
    align-items: end;
    gap: 10px;
}

.ap-gm-workspace__field-help {
    margin: -7px 0 0;
    color: var(--ap-color-muted);
    font-size: 0.76rem;
}

.ap-gm-workspace__submit-row {
    display: flex;
    min-width: 0;
    align-items: center;
    justify-content: space-between;
    gap: 18px;
    padding-top: 2px;
}

.ap-gm-workspace__submit-hint {
    display: flex;
    min-width: 0;
    align-items: center;
    gap: 9px;
    color: var(--ap-color-muted);
    font-size: 0.76rem;
}

.ap-gm-workspace__submit-hint svg {
    color: var(--ap-color-accent);
}

.ap-gm-workspace__submit-button {
    flex: 0 0 auto;
}

.ap-gm-workspace__preview {
    border-left: 1px solid var(--ap-color-border);
}

.ap-gm-workspace__preview-scroll {
    padding: 3px 0 22px clamp(20px, 2vw, 30px);
}

.ap-gm-workspace__preview-heading {
    display: flex;
    min-width: 0;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin: 0 0 17px;
}

.ap-gm-workspace__preview-heading .ap-gm-workspace__eyebrow {
    margin-bottom: 5px;
}

.ap-gm-workspace__preview-heading h2 {
    font-size: 1.25rem;
}

.ap-gm-workspace__preview-seal {
    display: grid;
    width: 35px;
    height: 35px;
    flex: 0 0 auto;
    place-items: center;
    border: 1px solid var(--ap-color-border);
    border-radius: 50%;
    color: var(--ap-color-accent);
    font-family: var(--ap-console-font-editorial);
    font-size: 0.7rem;
}

.ap-gm-workspace__mail-preview,
.ap-gm-workspace__message-preview {
    min-height: 305px;
    padding: 20px;
    border: 1px solid var(--ap-color-border);
    border-radius: 12px;
    background:
        linear-gradient(135deg, color-mix(in srgb, var(--ap-color-accent) 4%, transparent), transparent 54%),
        var(--ap-color-surface);
    box-shadow: 0 12px 32px color-mix(in srgb, #221710 7%, transparent);
}

.ap-gm-workspace__preview-paperline {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--ap-color-border);
    color: var(--ap-color-muted);
    font-size: 0.63rem;
    font-weight: 700;
    letter-spacing: 0.09em;
}

.ap-gm-workspace__mail-kicker {
    margin: 17px 0 5px;
    color: var(--ap-color-muted);
    font-size: 0.72rem;
}

.ap-gm-workspace__mail-preview h3 {
    margin: 0 0 13px;
    font-family: var(--ap-console-font-editorial);
    font-size: 1.05rem;
    line-height: 1.4;
    overflow-wrap: anywhere;
}

.ap-gm-workspace__mail-body {
    min-height: 74px;
    color: var(--ap-color-text);
    font-size: 0.82rem;
    line-height: 1.7;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
}

.ap-gm-workspace__mail-meta {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    margin-top: 17px;
    padding-top: 12px;
    border-top: 1px solid var(--ap-color-border);
    color: var(--ap-color-muted);
    font-size: 0.72rem;
}

.ap-gm-workspace__mail-meta strong {
    color: var(--ap-color-text);
    font-weight: 600;
}

.ap-gm-workspace__mail-attachments {
    display: grid;
    gap: 7px;
    margin-top: 13px;
    color: var(--ap-color-muted);
    font-size: 0.71rem;
}

.ap-gm-workspace__mail-attachment {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    color: var(--ap-color-text);
}

.ap-gm-workspace__mail-attachment strong {
    flex: 0 0 auto;
    color: var(--ap-color-accent);
}

.ap-gm-workspace__message-preview {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    background:
        radial-gradient(ellipse at top left, color-mix(in srgb, var(--ap-color-accent) 8%, transparent), transparent 55%),
        var(--ap-color-surface);
}

.ap-gm-workspace__message-avatar {
    display: grid;
    width: 39px;
    height: 39px;
    place-items: center;
    border: 1px solid var(--ap-color-border);
    border-radius: 50%;
    color: var(--ap-color-accent);
    font-family: var(--ap-console-font-editorial);
}

.ap-gm-workspace__message-recipient {
    margin: 13px 0 11px;
    color: var(--ap-color-muted);
    font-size: 0.74rem;
}

.ap-gm-workspace__message-recipient strong {
    color: var(--ap-color-text);
}

.ap-gm-workspace__message-bubble {
    max-width: 100%;
    padding: 12px 14px;
    border: 1px solid var(--ap-color-border);
    border-radius: 4px 13px 13px;
    background: var(--ui-theme-soft);
    font-size: 0.82rem;
    line-height: 1.7;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
}

.ap-gm-workspace__message-caption {
    margin-top: auto;
    padding-top: 18px;
    color: var(--ap-color-muted);
    font-size: 0.68rem;
}

.ap-gm-workspace__target-card {
    display: grid;
    min-width: 0;
    grid-template-columns: 37px minmax(0, 1fr) auto;
    align-items: center;
    gap: 11px;
    margin-top: 14px;
    padding: 13px 14px;
    border: 1px solid var(--ap-color-border);
    border-radius: 10px;
    background: var(--ap-color-surface);
}

.ap-gm-workspace__target-icon {
    display: grid;
    width: 36px;
    height: 36px;
    place-items: center;
    border-radius: 9px;
    background: var(--ui-theme-selected);
    color: var(--ap-color-accent);
}

.ap-gm-workspace__target-card > div:nth-child(2) {
    display: grid;
    min-width: 0;
    gap: 2px;
}

.ap-gm-workspace__target-card span,
.ap-gm-workspace__target-card small {
    color: var(--ap-color-muted);
    font-size: 0.66rem;
}

.ap-gm-workspace__target-card strong {
    overflow: hidden;
    font-size: 0.76rem;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.ap-gm-workspace__preview-note {
    margin-top: 14px;
}

.ap-gm-workspace__recent-preview {
    display: grid;
    gap: 0;
    min-height: 250px;
    padding: 8px 18px;
    border: 1px solid var(--ap-color-border);
    border-radius: 12px;
    background: var(--ap-color-surface);
}

.ap-gm-workspace__recent-entry {
    display: grid;
    grid-template-columns: 9px minmax(0, 1fr);
    gap: 12px;
    padding: 15px 0;
    border-bottom: 1px solid var(--ap-color-border);
}

.ap-gm-workspace__recent-entry:last-child {
    border-bottom: 0;
}

.ap-gm-workspace__recent-marker {
    width: 7px;
    height: 7px;
    margin-top: 5px;
    border-radius: 50%;
    background: var(--ap-color-accent);
}

.ap-gm-workspace__recent-title {
    display: flex;
    justify-content: space-between;
    gap: 8px;
    font-size: 0.74rem;
}

.ap-gm-workspace__recent-title span,
.ap-gm-workspace__recent-entry small {
    color: var(--ap-color-muted);
    font-size: 0.67rem;
}

.ap-gm-workspace__recent-entry p {
    margin: 6px 0 5px;
    font-size: 0.77rem;
    line-height: 1.45;
    overflow-wrap: anywhere;
}

.ap-gm-workspace__history-table {
    width: 100%;
    border-collapse: collapse;
    table-layout: fixed;
}

.ap-gm-workspace__history-table th {
    padding: 10px 10px;
    border-bottom: 1px solid var(--ap-color-border);
    color: var(--ap-color-muted);
    font-size: 0.69rem;
    font-weight: 600;
    text-align: left;
}

.ap-gm-workspace__history-table td {
    padding: 13px 10px;
    border-bottom: 1px solid var(--ap-color-border);
    font-size: 0.76rem;
    vertical-align: middle;
}

.ap-gm-workspace__history-table th:first-child,
.ap-gm-workspace__history-table td:first-child {
    width: 114px;
    padding-left: 0;
}

.ap-gm-workspace__history-table th:nth-child(3),
.ap-gm-workspace__history-table td:nth-child(3) {
    width: 100px;
}

.ap-gm-workspace__history-table th:last-child,
.ap-gm-workspace__history-table td:last-child {
    width: 74px;
    padding-right: 0;
}

.ap-gm-workspace__history-summary {
    overflow-wrap: anywhere;
}

.ap-gm-workspace__history-result {
    font-weight: 600;
    white-space: nowrap;
}

.ap-gm-workspace__history-result--success {
    color: var(--ap-color-success);
}

.ap-gm-workspace__history-result--failed {
    color: var(--ap-color-danger);
}

.ap-gm-workspace__sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
}

@media (max-width: 900px) {
    .ap-gm-workspace__body {
        grid-template-columns: minmax(0, 1.65fr) minmax(260px, 0.95fr);
        gap: 18px;
        padding-inline: 22px;
    }

    .ap-gm-workspace__preview-scroll {
        padding-left: 18px;
    }

    .ap-gm-workspace__attachment-row {
        grid-template-columns: minmax(0, 1fr) minmax(105px, 0.4fr);
    }

    .ap-gm-workspace__remove-attachment {
        grid-column: 2;
        justify-self: end;
        margin-top: -8px;
    }
}

@media (max-width: 680px) {
    .ap-gm-workspace__masthead {
        min-height: 69px;
        padding: 12px 16px;
    }

    .ap-gm-workspace__brand {
        gap: 9px;
    }

    .ap-gm-workspace__monogram {
        width: 33px;
        height: 33px;
        font-size: 11px;
    }

    .ap-gm-workspace__brand-copy > span {
        font-size: 0.61rem;
    }

    .ap-gm-workspace__brand-copy small {
        font-size: 0.57rem;
    }

    .ap-gm-workspace__edition {
        display: none;
    }

    .ap-gm-workspace__masthead-meta {
        gap: 0;
    }

    .ap-gm-workspace__body {
        grid-template-columns: minmax(0, 1fr);
        grid-template-rows: minmax(0, 1.65fr) minmax(190px, 0.85fr);
        gap: 12px;
        padding: 16px 15px 18px;
    }

    .ap-gm-workspace__editor {
        border-bottom: 1px solid var(--ap-color-border);
    }

    .ap-gm-workspace__editor-scroll {
        padding-right: 2px;
        padding-bottom: 16px;
    }

    .ap-gm-workspace__intro {
        align-items: flex-start;
        gap: 10px;
        margin-bottom: 15px;
    }

    .ap-gm-workspace__intro h1 {
        font-size: 1.65rem;
    }

    .ap-gm-workspace__intro > div:first-child > p:last-child {
        max-width: 250px;
        font-size: 0.76rem;
    }

    .ap-gm-workspace__revision {
        padding-top: 22px;
    }

    .ap-gm-workspace__revision span {
        font-size: 0.62rem;
    }

    .ap-gm-workspace__revision strong {
        font-size: 0.7rem;
    }

    .ap-gm-workspace__section-heading {
        align-items: center;
    }

    .ap-gm-workspace__section-note {
        max-width: 130px;
        font-size: 0.66rem;
    }

    .ap-gm-workspace__form-row {
        grid-template-columns: minmax(0, 1fr);
        gap: 12px;
    }

    .ap-gm-workspace__submit-row {
        align-items: flex-start;
        flex-direction: column;
        gap: 10px;
    }

    .ap-gm-workspace__submit-button {
        width: 100%;
    }

    .ap-gm-workspace__preview {
        border-left: 0;
    }

    .ap-gm-workspace__preview-scroll {
        padding: 0 2px 14px 0;
    }

    .ap-gm-workspace__preview-heading {
        margin-bottom: 11px;
    }

    .ap-gm-workspace__preview-heading .ap-gm-workspace__eyebrow {
        margin-bottom: 2px;
        font-size: 0.6rem;
    }

    .ap-gm-workspace__preview-heading h2 {
        font-size: 1.08rem;
    }

    .ap-gm-workspace__preview-seal {
        width: 29px;
        height: 29px;
        font-size: 0.62rem;
    }

    .ap-gm-workspace__mail-preview,
    .ap-gm-workspace__message-preview {
        min-height: 245px;
        padding: 15px;
    }

    .ap-gm-workspace__mail-body {
        min-height: 46px;
    }

    .ap-gm-workspace__target-card {
        margin-top: 10px;
        padding: 10px 12px;
    }

    .ap-gm-workspace__preview-note {
        margin-top: 10px;
    }

    .ap-gm-workspace__history-table {
        display: block;
    }

    .ap-gm-workspace__history-table thead {
        position: absolute;
        width: 1px;
        height: 1px;
        padding: 0;
        margin: -1px;
        overflow: hidden;
        clip: rect(0, 0, 0, 0);
        white-space: nowrap;
        border: 0;
    }

    .ap-gm-workspace__history-table tbody {
        display: grid;
        gap: 10px;
    }

    .ap-gm-workspace__history-table tbody tr {
        display: grid;
        grid-template-columns: minmax(0, 1fr) auto;
        gap: 8px 12px;
        padding: 12px;
        border: 1px solid var(--ap-color-border);
        border-radius: 9px;
        background: var(--ap-color-surface);
    }

    .ap-gm-workspace__history-table td,
    .ap-gm-workspace__history-table th:first-child,
    .ap-gm-workspace__history-table td:first-child,
    .ap-gm-workspace__history-table th:nth-child(3),
    .ap-gm-workspace__history-table td:nth-child(3),
    .ap-gm-workspace__history-table th:last-child,
    .ap-gm-workspace__history-table td:last-child {
        width: auto;
        padding: 0;
        border: 0;
    }

    .ap-gm-workspace__history-table td::before {
        display: block;
        margin-bottom: 4px;
        color: var(--ap-color-muted);
        content: attr(data-label);
        font-size: 0.62rem;
    }

    .ap-gm-workspace__history-table td:nth-child(2) {
        grid-column: 1 / -1;
        grid-row: 2;
    }

    .ap-gm-workspace__history-table td:nth-child(3) {
        grid-column: 1;
        grid-row: 3;
    }

    .ap-gm-workspace__history-table td:nth-child(4) {
        grid-column: 2;
        grid-row: 3;
        justify-self: end;
    }
}

.ap-gm-workspace--embedded {
    display: block;
    height: auto;
    min-width: 0;
    min-height: 0;
    overflow: visible;
}

.ap-gm-workspace--embedded .ap-gm-workspace__masthead {
    display: none;
}

.ap-gm-workspace--embedded .ap-gm-workspace__body {
    min-height: 0;
    grid-template-columns: minmax(0, 2.05fr) minmax(260px, 0.95fr);
    gap: clamp(16px, 2vw, 28px);
    padding: 0;
    overflow: visible;
}

.ap-gm-workspace--embedded .ap-gm-workspace__editor,
.ap-gm-workspace--embedded .ap-gm-workspace__preview {
    min-height: 0;
    overflow: visible;
}

.ap-gm-workspace--embedded .ap-gm-workspace__editor-scroll,
.ap-gm-workspace--embedded .ap-gm-workspace__preview-scroll {
    height: auto;
    min-height: 0;
    overflow: visible;
    overscroll-behavior: auto;
    scrollbar-gutter: auto;
}

.ap-gm-workspace--embedded .ap-gm-workspace__editor-scroll {
    padding-bottom: 18px;
}

.ap-gm-workspace--embedded .ap-gm-workspace__preview {
    position: sticky;
    top: 16px;
    align-self: start;
}

@media (max-width: 900px) {
    .ap-gm-workspace--embedded .ap-gm-workspace__body {
        grid-template-columns: minmax(0, 1.65fr) minmax(250px, 0.95fr);
        gap: 16px;
        padding: 0;
    }
}

@media (max-width: 680px) {
    .ap-gm-workspace--embedded .ap-gm-workspace__body {
        grid-template-columns: minmax(0, 1fr);
        grid-template-rows: auto auto;
        gap: 16px;
    }

    .ap-gm-workspace--embedded .ap-gm-workspace__editor {
        border-bottom: 1px solid var(--ap-color-border);
    }

    .ap-gm-workspace--embedded .ap-gm-workspace__preview {
        position: static;
        border-left: 0;
    }

    .ap-gm-workspace--embedded .ap-gm-workspace__preview-scroll {
        padding: 0 2px 14px 0;
    }
}
</style>
