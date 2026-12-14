<template>
  <div class="conv-list">
    <div class="conv-header">
      <h2>会话</h2>
      <span class="conv-count">{{ total.toLocaleString() }} 个会话</span>
    </div>

    <div class="conv-search">
      <div class="conv-search-wrap">
        <svg class="conv-search-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <circle cx="9" cy="9" r="6" />
          <path d="M16.5 16.5L13.4 13.4" />
        </svg>
        <input
          v-model="searchQuery"
          type="text"
          placeholder="筛选会话名称"
          aria-label="筛选会话名称"
          @input="onSearch"
        />
        <button
          v-if="searchQuery"
          type="button"
          class="conv-search-clear"
          aria-label="清空筛选"
          @click="clearSearch"
        >
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round">
            <path d="M4 4l8 8M12 4l-8 8" />
          </svg>
        </button>
      </div>
    </div>

    <div class="conv-items" ref="listRef">
      <div
        v-for="conv in conversations"
        :key="conv.conv_id"
        class="conv-item"
        :class="{ active: conv.conv_id === activeId }"
        @click="$emit('select', conv)"
      >
        <div class="conv-avatar" :class="{ active: conv.conv_id === activeId }">
          <img
            v-if="getConvAvatar(conv) && !failedAvatars[conv.conv_id]"
            :src="getConvAvatar(conv)"
            :alt="conv.name || '头像'"
            loading="lazy"
            @error="failedAvatars[conv.conv_id] = true"
          />
          <span v-else>{{ (conv.name || '?')[0] }}</span>
        </div>

        <div class="conv-info">
          <div class="conv-row-top">
            <div class="conv-name">{{ conv.name || '未命名' }}</div>
            <span v-if="conv.last_message_time" class="conv-date">
              {{ formatConvDate(conv.last_message_time) }}
            </span>
          </div>
          <div class="conv-meta">
            {{ (conv.message_count || 0).toLocaleString() }} 条消息
          </div>
        </div>

        <button
          type="button"
          class="conv-delete"
          title="删除该会话数据"
          aria-label="删除该会话数据"
          @click.stop="requestDelete(conv)"
        >
          <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round">
            <path d="M4.5 4.5l7 7M11.5 4.5l-7 7" />
          </svg>
        </button>
      </div>

      <div v-if="conversations.length === 0" class="conv-empty">
        {{ searchQuery ? '无匹配会话' : '暂无会话数据' }}
      </div>
    </div>

    <!-- Delete confirm modal -->
    <div v-if="pendingDelete" class="modal-backdrop" @click.self="cancelDelete">
      <div class="modal-box" role="dialog" aria-modal="true" aria-labelledby="delete-modal-title">
        <div id="delete-modal-title" class="modal-title">删除会话数据</div>
        <div class="modal-body">
          确定删除会话「<strong>{{ pendingDelete.name || '未命名' }}</strong>」的全部本地记录？
          <div class="modal-sub">
            共 {{ (pendingDelete.message_count || 0).toLocaleString() }} 条消息，删除后不可恢复。
          </div>
        </div>
        <div class="modal-actions">
          <button type="button" class="btn btn-cancel" @click="cancelDelete" :disabled="deleting">取消</button>
          <button type="button" class="btn btn-danger" @click="confirmDelete" :disabled="deleting">
            {{ deleting ? '删除中...' : '确认删除' }}
          </button>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, onMounted, onUnmounted } from 'vue'

defineProps({
  activeId: String,
})
const emit = defineEmits(['select', 'deleted'])

const conversations = ref([])
const total = ref(0)
const searchQuery = ref('')
const pendingDelete = ref(null)
const deleting = ref(false)
const failedAvatars = reactive({})
let searchTimeout = null

function getConvAvatar(conv) {
  const url = conv.avatar_url
  if (!url) return null
  if (url.startsWith('avatars/')) return `/media/${url}`
  if (url.startsWith('http')) return url
  return null
}

function formatConvDate(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const now = new Date()
  const pad = n => String(n).padStart(2, '0')
  if (d.toDateString() === now.toDateString()) {
    return `${pad(d.getHours())}:${pad(d.getMinutes())}`
  }
  if (d.getFullYear() === now.getFullYear()) {
    return `${pad(d.getMonth() + 1)}/${pad(d.getDate())}`
  }
  return `${d.getFullYear()}/${pad(d.getMonth() + 1)}`
}

async function fetchConversations(search = '') {
  try {
    const params = new URLSearchParams({ page_size: '200' })
    if (search) params.set('search', search)
    const res = await fetch(`/api/conversations?${params}`)
    if (!res.ok) return
    const data = await res.json()
    conversations.value = data.items || []
    total.value = data.total || 0
  } catch {}
}

function onSearch() {
  clearTimeout(searchTimeout)
  searchTimeout = setTimeout(() => {
    fetchConversations(searchQuery.value.trim())
  }, 260)
}

function clearSearch() {
  searchQuery.value = ''
  clearTimeout(searchTimeout)
  fetchConversations('')
}

function requestDelete(conv) {
  pendingDelete.value = conv
}

function cancelDelete() {
  if (deleting.value) return
  pendingDelete.value = null
}

async function confirmDelete() {
  const conv = pendingDelete.value
  if (!conv) return
  deleting.value = true
  try {
    // Use POST alias to avoid reverse proxies that block DELETE
    const res = await fetch(`/api/conversations/${encodeURIComponent(conv.conv_id)}/delete`, {
      method: 'POST',
    })
    if (!res.ok) {
      const body = await res.text().catch(() => '')
      alert(`删除失败：${res.status} ${body}`)
      return
    }
    conversations.value = conversations.value.filter(c => c.conv_id !== conv.conv_id)
    total.value = Math.max(0, total.value - 1)
    emit('deleted', conv.conv_id)
    pendingDelete.value = null
  } catch (e) {
    alert(`删除失败：${e.message || e}`)
  } finally {
    deleting.value = false
  }
}

function onKeydown(e) {
  if (e.key === 'Escape' && pendingDelete.value) {
    cancelDelete()
  }
}

onMounted(() => {
  fetchConversations()
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  clearTimeout(searchTimeout)
  window.removeEventListener('keydown', onKeydown)
})
</script>

<style scoped>
.conv-list {
  display: flex;
  flex-direction: column;
  height: 100%;
  background-color: var(--bg-surface);
  border-right: 1px solid var(--border);
}

.conv-header {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  padding: 15px 16px 11px;
  flex-shrink: 0;
}

.conv-header h2 {
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--text-primary);
  letter-spacing: -0.015em;
}

.conv-count {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
}

.conv-search {
  padding: 0 14px 12px;
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.conv-search-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 10px;
  background-color: var(--bg-subtle);
  border: 1px solid transparent;
  border-radius: 6px;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
}

.conv-search-wrap:focus-within {
  background-color: var(--bg-surface);
  border-color: var(--accent);
}

.conv-search-icon {
  width: 15px;
  height: 15px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.conv-search-wrap input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font-size: var(--text-base);
  line-height: 1.4;
}

.conv-search-wrap input::placeholder {
  color: var(--text-muted);
}

.conv-search-clear {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 20px;
  height: 20px;
  border: none;
  border-radius: 4px;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  flex-shrink: 0;
  transition: background-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.conv-search-clear svg {
  width: 13px;
  height: 13px;
}

.conv-search-clear:hover {
  background-color: var(--bg-hover);
  color: var(--text-primary);
}

.conv-items {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
}

.conv-item {
  display: flex;
  align-items: center;
  gap: 11px;
  padding: 11px 14px 11px 13px;
  border-left: 3px solid transparent;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
}

.conv-item:hover {
  background-color: var(--bg-hover);
}

.conv-item.active {
  background-color: var(--bg-active);
  border-left-color: var(--accent);
}

.conv-avatar {
  width: 38px;
  height: 38px;
  border-radius: 50%;
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--text-base);
  font-weight: 600;
  flex-shrink: 0;
  color: var(--text-secondary);
  overflow: hidden;
}

.conv-avatar.active {
  background-color: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}

.conv-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.conv-avatar span {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.conv-info {
  flex: 1;
  min-width: 0;
}

.conv-row-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.conv-name {
  font-size: var(--text-base);
  font-weight: 500;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.conv-item.active .conv-name {
  font-weight: 600;
}

.conv-date {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  flex-shrink: 0;
}

.conv-meta {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  margin-top: 2px;
}

.conv-delete {
  flex-shrink: 0;
  width: 26px;
  height: 26px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  opacity: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: opacity var(--dur-fast) var(--ease-out), background-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.conv-delete svg {
  width: 14px;
  height: 14px;
}

.conv-item:hover .conv-delete,
.conv-delete:focus-visible {
  opacity: 1;
}

.conv-delete:hover {
  background-color: var(--accent-soft);
  color: var(--accent);
}

.conv-empty {
  padding: 36px 20px;
  text-align: center;
  color: var(--text-muted);
  font-size: var(--text-base);
}

/* Confirm modal */
.modal-backdrop {
  position: fixed;
  inset: 0;
  background-color: var(--backdrop);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  z-index: 2000;
  animation: fadeIn var(--dur-fast) var(--ease-out);
}

@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

.modal-box {
  background-color: var(--bg-surface);
  border: 1px solid var(--border-strong);
  border-radius: 10px;
  width: 380px;
  max-width: 100%;
  box-shadow: var(--shadow-popover);
  overflow: hidden;
  animation: popIn var(--dur-fast) var(--ease-out);
}

@keyframes popIn {
  from { transform: translateY(6px); opacity: 0; }
  to { transform: translateY(0); opacity: 1; }
}

.modal-title {
  padding: 16px 20px;
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--text-primary);
  border-bottom: 1px solid var(--border);
}

.modal-body {
  padding: 20px;
  font-size: var(--text-base);
  color: var(--text-primary);
  line-height: 1.6;
}

.modal-body strong {
  color: var(--accent);
  font-weight: 600;
  word-break: break-all;
}

.modal-sub {
  margin-top: 8px;
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
}

.modal-actions {
  display: flex;
  gap: 10px;
  padding: 14px 20px;
  justify-content: flex-end;
  border-top: 1px solid var(--border);
}

.btn {
  padding: 8px 16px;
  border-radius: 6px;
  font-size: var(--text-base);
  font-weight: 500;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.btn:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}

.btn-cancel {
  background-color: transparent;
  border: 1px solid var(--border-strong);
  color: var(--text-primary);
}

.btn-cancel:hover:not(:disabled) {
  background-color: var(--bg-hover);
}

.btn-danger {
  background-color: var(--accent);
  border: 1px solid var(--accent);
  color: #ffffff;
}

.btn-danger:hover:not(:disabled) {
  background-color: var(--accent-hover);
  border-color: var(--accent-hover);
}

@media (hover: none) {
  .conv-delete {
    opacity: 0.65;
  }
}
</style>
