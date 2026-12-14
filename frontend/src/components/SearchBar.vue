<template>
  <div ref="containerRef" class="search-container" :class="{ expanded: showResults }">
    <div class="search-input-wrap">
      <svg class="search-icon" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <circle cx="9" cy="9" r="6" />
        <path d="M16.5 16.5L13.4 13.4" />
      </svg>
      <input
        ref="inputRef"
        v-model="query"
        type="text"
        placeholder="搜索全部聊天记录"
        aria-label="搜索全部聊天记录"
        @input="onInput"
        @focus="showResults = results.length > 0"
        @keydown.escape="closeResults"
      />
      <button
        v-if="query"
        type="button"
        class="search-clear"
        aria-label="清空搜索"
        @click="clear"
      >
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round">
          <path d="M4 4l8 8M12 4l-8 8" />
        </svg>
      </button>
    </div>

    <div v-if="showResults" class="search-results" role="listbox" aria-label="搜索结果">
      <div class="search-results-header">
        <span v-if="loading">正在搜索...</span>
        <span v-else>找到 {{ total.toLocaleString() }} 条结果</span>
      </div>

      <div
        v-for="item in results"
        :key="item.msg_id"
        class="search-result-item"
        role="option"
        @click="selectResult(item)"
      >
        <div class="result-top">
          <span class="result-sender">{{ item.sender_display_name || item.sender_name || '未知发送者' }}</span>
          <span class="result-time">{{ formatTime(item.timestamp) }}</span>
        </div>
        <div class="result-content" v-html="highlight(item.content)"></div>
        <div class="result-conv">{{ item.conv_name || '未知会话' }}</div>
      </div>

      <div v-if="results.length === 0 && !loading" class="search-empty">
        未找到匹配消息
      </div>
    </div>
  </div>
</template>

<script setup>
import { ref, onMounted, onUnmounted } from 'vue'

const emit = defineEmits(['navigate'])

const query = ref('')
const results = ref([])
const total = ref(0)
const loading = ref(false)
const showResults = ref(false)
const containerRef = ref(null)
const inputRef = ref(null)
let debounceTimer = null

function onClickOutside(e) {
  if (containerRef.value && !containerRef.value.contains(e.target)) {
    showResults.value = false
  }
}

function onShortcut(e) {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
    e.preventDefault()
    inputRef.value?.focus()
    inputRef.value?.select()
  }
}

onMounted(() => {
  document.addEventListener('click', onClickOutside)
  window.addEventListener('keydown', onShortcut)
})

onUnmounted(() => {
  document.removeEventListener('click', onClickOutside)
  window.removeEventListener('keydown', onShortcut)
  clearTimeout(debounceTimer)
})

async function search(q) {
  const trimmed = (q || '').trim()
  if (!trimmed) {
    results.value = []
    total.value = 0
    showResults.value = false
    return
  }
  loading.value = true
  showResults.value = true
  try {
    const res = await fetch(`/api/search?q=${encodeURIComponent(trimmed)}&page_size=50`)
    if (!res.ok) {
      results.value = []
      total.value = 0
      return
    }
    const data = await res.json()
    results.value = data.items || []
    total.value = data.total || 0
  } catch {
    results.value = []
    total.value = 0
  } finally {
    loading.value = false
  }
}

function onInput() {
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => search(query.value), 350)
}

function clear() {
  query.value = ''
  results.value = []
  total.value = 0
  showResults.value = false
  inputRef.value?.focus()
}

function closeResults() {
  showResults.value = false
}

function selectResult(item) {
  showResults.value = false
  emit('navigate', item)
}

function escapeHtml(text) {
  const div = document.createElement('div')
  div.textContent = text
  return div.innerHTML
}

function highlight(text) {
  if (!text || !query.value.trim()) return escapeHtml(text || '')
  const safe = escapeHtml(text)
  const escaped = query.value.trim().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return safe.replace(
    new RegExp(`(${escaped})`, 'gi'),
    '<mark style="background:var(--highlight);color:var(--highlight-text);padding:0 3px;border-radius:2px">$1</mark>'
  )
}

function formatTime(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const pad = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}/${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}
</script>

<style scoped>
.search-container {
  position: relative;
  width: 100%;
}

.search-input-wrap {
  display: flex;
  align-items: center;
  gap: 8px;
  background-color: var(--bg-subtle);
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 7px 11px;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
}

.search-input-wrap:focus-within {
  background-color: var(--bg-surface);
  border-color: var(--accent);
}

.search-icon {
  width: 16px;
  height: 16px;
  color: var(--text-muted);
  flex-shrink: 0;
}

.search-input-wrap input {
  flex: 1;
  min-width: 0;
  border: none;
  background: transparent;
  color: var(--text-primary);
  font-size: var(--text-base);
  line-height: 1.4;
}

.search-input-wrap input::placeholder {
  color: var(--text-muted);
}

.search-clear {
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

.search-clear svg {
  width: 14px;
  height: 14px;
}

.search-clear:hover {
  background-color: var(--bg-hover);
  color: var(--text-primary);
}

.search-results {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  right: 0;
  max-height: min(440px, 65vh);
  overflow-y: auto;
  background-color: var(--bg-surface);
  border: 1px solid var(--border-strong);
  border-radius: 8px;
  box-shadow: var(--shadow-popover);
  z-index: 120;
}

.search-results-header {
  position: sticky;
  top: 0;
  padding: 9px 14px;
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  background-color: var(--bg-surface);
  border-bottom: 1px solid var(--border);
}

.search-result-item {
  padding: 11px 14px;
  cursor: pointer;
  border-bottom: 1px solid var(--border);
  transition: background-color var(--dur-fast) var(--ease-out);
}

.search-result-item:hover {
  background-color: var(--bg-hover);
}

.search-result-item:last-child {
  border-bottom: none;
}

.result-top {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 3px;
}

.result-sender {
  font-size: var(--text-sm);
  font-weight: 600;
  color: var(--accent);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.result-time {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  flex-shrink: 0;
}

.result-content {
  font-size: var(--text-base);
  line-height: 1.45;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.result-conv {
  font-size: var(--text-sm);
  color: var(--text-muted);
  margin-top: 3px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.search-empty {
  padding: 24px 16px;
  text-align: center;
  color: var(--text-muted);
  font-size: var(--text-sm);
}
</style>
