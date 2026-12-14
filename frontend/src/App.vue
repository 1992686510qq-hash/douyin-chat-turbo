<script setup>
import { ref, onMounted, onUnmounted } from 'vue'
import ConversationList from './components/ConversationList.vue'
import MessageList from './components/MessageList.vue'
import SearchBar from './components/SearchBar.vue'

const activeConversation = ref(null)
const searchHighlight = ref('')
const jumpToSeq = ref(null)
const sidebarOpen = ref(false)

// Auth
const authChecking = ref(true)
const authenticated = ref(false)
const loginPassword = ref('')
const loginError = ref('')
const authToken = ref(localStorage.getItem('authToken') || '')

async function checkAuth() {
  try {
    const headers = authToken.value ? { Authorization: `Bearer ${authToken.value}` } : {}
    const res = await fetch('/api/auth/check', { headers })
    const data = await res.json()
    if (!data.need_password || data.authenticated) {
      authenticated.value = true
    }
  } catch {}
  authChecking.value = false
}

async function doLogin() {
  loginError.value = ''
  try {
    const res = await fetch('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password: loginPassword.value }),
    })
    if (!res.ok) {
      loginError.value = '密码错误，请重试'
      return
    }
    const data = await res.json()
    authToken.value = data.token
    localStorage.setItem('authToken', data.token)
    authenticated.value = true
  } catch {
    loginError.value = '登录请求失败，请检查服务状态'
  }
}

// Inject auth token into all /api/ fetch requests
const _origFetch = window.fetch
window.fetch = function (url, opts = {}) {
  if (authToken.value && typeof url === 'string' && url.startsWith('/api/')) {
    opts.headers = opts.headers || {}
    if (opts.headers instanceof Headers) {
      opts.headers.set('Authorization', `Bearer ${authToken.value}`)
    } else {
      opts.headers['Authorization'] = `Bearer ${authToken.value}`
    }
  }
  return _origFetch.call(this, url, opts)
}

// Shared Swiss Editorial themes (synced with /panel via `dct_theme`)
const THEME_MAP = {
  light: 'light',
  wechat: 'light',
  dark: 'dark',
  purple: 'dark',
  slate: 'slate',
  ocean: 'slate',
  parchment: 'parchment',
  warm: 'parchment',
}

const themes = [
  { id: 'light',     label: '建筑白',   swatch: '#F7F6F3' },
  { id: 'dark',      label: '炭墨深色', swatch: '#171A20' },
  { id: 'slate',     label: '静谧海',   swatch: '#16283A' },
  { id: 'parchment', label: '暖羊皮',   swatch: '#EDE4D4' },
]

function normalizeTheme(raw) {
  return THEME_MAP[raw] || 'light'
}

const currentTheme = ref(normalizeTheme(localStorage.getItem('dct_theme') || localStorage.getItem('theme')))
applyTheme(currentTheme.value)

function applyTheme(id, persist = true) {
  const next = normalizeTheme(id)
  currentTheme.value = next
  document.documentElement.setAttribute('data-theme', next)
  if (persist) {
    localStorage.setItem('dct_theme', next)
  }
}

function onStorageSync(e) {
  if (e.key === 'dct_theme' && e.newValue) {
    applyTheme(e.newValue, false)
  }
}

function onGlobalKeydown(e) {
  if (e.key === 'Escape' && sidebarOpen.value) {
    sidebarOpen.value = false
  }
}

onMounted(() => {
  checkAuth()
  window.addEventListener('storage', onStorageSync)
  window.addEventListener('keydown', onGlobalKeydown)
})

onUnmounted(() => {
  window.removeEventListener('storage', onStorageSync)
  window.removeEventListener('keydown', onGlobalKeydown)
})

function resetView() {
  activeConversation.value = null
  searchHighlight.value = ''
  sidebarOpen.value = false
}

function selectConversation(conv) {
  activeConversation.value = conv
  searchHighlight.value = ''
  sidebarOpen.value = false
}

function onConversationDeleted(convId) {
  if (activeConversation.value?.conv_id === convId) {
    activeConversation.value = null
  }
}

function navigateToMessage(item) {
  activeConversation.value = {
    conv_id: item.conv_id,
    name: item.conv_name || '未知会话',
  }
  searchHighlight.value = item.content?.substring(0, 20) || ''
  jumpToSeq.value = item.seq || null
  sidebarOpen.value = false
}
</script>

<template>
  <!-- Auth checking -->
  <div v-if="authChecking" class="login-screen">
    <div class="login-box login-box-loading">
      <div class="login-loading">正在验证访问状态...</div>
    </div>
  </div>

  <!-- Password gate -->
  <div v-else-if="!authenticated" class="login-screen">
    <div class="login-box">
      <div class="login-brand">
        <svg class="brand-mark" viewBox="0 0 64 64" fill="none" aria-hidden="true">
          <rect width="64" height="64" rx="12" fill="currentColor" />
          <path
            d="M14 18C14 15.7909 15.7909 14 18 14H46C48.2091 14 50 15.7909 50 18V38C50 40.2091 48.2091 42 46 42H26L17 50V42H18C15.7909 42 14 40.2091 14 38V18Z"
            fill="var(--bg-surface)"
          />
          <rect x="21" y="22" width="22" height="4" rx="1" fill="var(--accent)" />
          <rect x="21" y="30" width="14" height="4" rx="1" fill="currentColor" />
        </svg>
        <h1 class="login-title">Douyin Chat Turbo</h1>
      </div>
      <p class="login-subtitle">输入访问密码以打开本地聊天档案</p>
      <form @submit.prevent="doLogin" class="login-form">
        <input
          v-model="loginPassword"
          type="password"
          placeholder="请输入密码"
          autocomplete="current-password"
          class="login-input"
          autofocus
        />
        <button type="submit" class="login-btn">解锁进入</button>
      </form>
      <div v-if="loginError" class="login-error" role="alert">{{ loginError }}</div>
    </div>
  </div>

  <!-- Main workspace -->
  <div v-else class="app-shell">
    <header class="app-masthead">
      <div class="masthead-left">
        <button
          type="button"
          class="sidebar-toggle"
          :aria-expanded="sidebarOpen"
          aria-label="切换会话列表"
          @click="sidebarOpen = !sidebarOpen"
        >
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round">
            <path d="M3 5.5h14M3 10h14M3 14.5h14" />
          </svg>
        </button>

        <a href="/" class="brand" @click.prevent="resetView">
          <svg class="brand-mark" viewBox="0 0 64 64" fill="none" aria-hidden="true">
            <rect width="64" height="64" rx="12" fill="currentColor" />
            <path
              d="M14 18C14 15.7909 15.7909 14 18 14H46C48.2091 14 50 15.7909 50 18V38C50 40.2091 48.2091 42 46 42H26L17 50V42H18C15.7909 42 14 40.2091 14 38V18Z"
              fill="var(--bg-surface)"
            />
            <rect x="21" y="22" width="22" height="4" rx="1" fill="var(--accent)" />
            <rect x="21" y="30" width="14" height="4" rx="1" fill="currentColor" />
          </svg>
          <span class="brand-name">Douyin Chat Turbo</span>
        </a>

        <span class="masthead-sep" aria-hidden="true"></span>

        <a href="/panel" class="masthead-link">
          <svg class="masthead-link-icon" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M3 5h12M3 9h12M3 13h12" />
            <circle cx="6.5" cy="5" r="1.6" fill="var(--bg-surface)" />
            <circle cx="11.5" cy="9" r="1.6" fill="var(--bg-surface)" />
            <circle cx="7.5" cy="13" r="1.6" fill="var(--bg-surface)" />
          </svg>
          <span>控制面板</span>
        </a>
      </div>

      <div class="masthead-search">
        <SearchBar @navigate="navigateToMessage" />
      </div>

      <div class="theme-switcher" role="radiogroup" aria-label="界面主题">
        <button
          v-for="t in themes"
          :key="t.id"
          type="button"
          role="radio"
          class="theme-swatch"
          :class="{ active: currentTheme === t.id }"
          :aria-checked="currentTheme === t.id"
          :aria-label="t.label"
          :title="t.label"
          :style="{ backgroundColor: t.swatch }"
          @click="applyTheme(t.id)"
        />
      </div>
    </header>

    <div class="app-workspace">
      <div
        class="sidebar-overlay"
        :class="{ visible: sidebarOpen }"
        @click="sidebarOpen = false"
      ></div>

      <aside class="app-sidebar" :class="{ open: sidebarOpen }" aria-label="会话列表">
        <ConversationList
          :activeId="activeConversation?.conv_id"
          @select="selectConversation"
          @deleted="onConversationDeleted"
        />
      </aside>

      <main class="app-main">
        <MessageList
          :conversation="activeConversation"
          :searchHighlight="searchHighlight"
          :jumpToSeq="jumpToSeq"
          @jumped="jumpToSeq = null"
        />
      </main>
    </div>
  </div>
</template>

<style scoped>
/* Login / Password Gate */
.login-screen {
  display: flex;
  align-items: center;
  justify-content: center;
  height: 100%;
  padding: 20px;
  background-color: var(--bg-canvas);
}

.login-box {
  width: 360px;
  max-width: 100%;
  padding: 36px 32px;
  background-color: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 10px;
}

.login-box-loading {
  text-align: center;
  padding: 28px 24px;
}

.login-brand {
  display: flex;
  align-items: center;
  gap: 10px;
  margin-bottom: 10px;
}

.login-title {
  font-size: 18px;
  font-weight: 700;
  letter-spacing: -0.025em;
  color: var(--text-primary);
}

.login-subtitle {
  font-size: var(--text-base);
  color: var(--text-secondary);
  margin-bottom: 24px;
}

.login-form {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.login-input {
  width: 100%;
  padding: 10px 14px;
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  background-color: var(--bg-canvas);
  color: var(--text-primary);
  font-size: var(--text-base);
  transition: border-color var(--dur-fast) var(--ease-out), background-color var(--dur-fast) var(--ease-out);
}

.login-input:focus {
  background-color: var(--bg-surface);
  border-color: var(--accent);
}

.login-btn {
  padding: 10px 16px;
  border: none;
  border-radius: 6px;
  background-color: var(--accent);
  color: #ffffff;
  font-size: var(--text-base);
  font-weight: 600;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out);
}

.login-btn:hover {
  background-color: var(--accent-hover);
}

.login-error {
  margin-top: 12px;
  color: var(--accent);
  font-size: var(--text-sm);
}

.login-loading {
  color: var(--text-muted);
  font-size: var(--text-base);
}

/* Main Shell */
.app-shell {
  display: flex;
  flex-direction: column;
  height: 100%;
  width: 100%;
  background-color: var(--bg-canvas);
  overflow: hidden;
}

/* Single-line Swiss Masthead */
.app-masthead {
  display: flex;
  align-items: center;
  gap: 16px;
  height: 56px;
  padding: 0 20px;
  background-color: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
  z-index: 40;
}

.masthead-left {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 0;
  flex-shrink: 0;
}

.sidebar-toggle {
  display: none;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background-color: transparent;
  color: var(--text-primary);
  cursor: pointer;
  flex-shrink: 0;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
}

.sidebar-toggle svg {
  width: 18px;
  height: 18px;
}

.sidebar-toggle:hover {
  background-color: var(--bg-hover);
  border-color: var(--border-strong);
}

.brand {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  text-decoration: none;
  color: var(--text-primary);
  min-width: 0;
}

.brand-mark {
  width: 24px;
  height: 24px;
  flex-shrink: 0;
  color: var(--text-primary);
}

.brand-name {
  font-size: 17px;
  font-weight: 700;
  letter-spacing: -0.025em;
  line-height: 1.1;
  white-space: nowrap;
  color: var(--text-primary);
}

.masthead-sep {
  width: 1px;
  height: 18px;
  background-color: var(--border-strong);
  flex-shrink: 0;
}

.masthead-link {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 6px 10px;
  border-radius: 6px;
  font-size: var(--text-base);
  font-weight: 500;
  color: var(--text-secondary);
  text-decoration: none;
  white-space: nowrap;
  flex-shrink: 0;
  transition: background-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.masthead-link:hover {
  background-color: var(--bg-hover);
  color: var(--text-primary);
}

.masthead-link-icon {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
}

.masthead-search {
  flex: 1 1 280px;
  max-width: 400px;
  margin-left: auto;
  min-width: 180px;
}

.theme-switcher {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  padding: 5px 8px;
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
  border-radius: 999px;
  flex-shrink: 0;
}

.theme-swatch {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 1px solid rgba(128, 128, 128, 0.35);
  cursor: pointer;
  padding: 0;
  transition: transform var(--dur-fast) var(--ease-out), box-shadow var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
}

.theme-swatch:hover {
  transform: scale(1.1);
}

.theme-swatch.active {
  border-color: var(--accent);
  box-shadow: 0 0 0 2px var(--bg-surface), 0 0 0 3.5px var(--accent);
}

/* Workspace */
.app-workspace {
  flex: 1;
  min-height: 0;
  display: flex;
  position: relative;
  overflow: hidden;
}

.app-sidebar {
  width: 312px;
  flex-shrink: 0;
  height: 100%;
  min-height: 0;
}

.app-main {
  flex: 1;
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.sidebar-overlay {
  display: none;
}

/* Mobile Responsive (390x844 verified) */
@media (max-width: 768px) {
  .app-masthead {
    height: auto;
    flex-wrap: wrap;
    padding: 0;
    gap: 0;
  }

  .masthead-left {
    flex: 1;
    min-width: 0;
    gap: 8px;
    padding: 9px 0 9px 12px;
  }

  .sidebar-toggle {
    display: inline-flex;
    width: 32px;
    height: 32px;
  }

  .brand-name {
    font-size: 15px;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .masthead-sep {
    display: none;
  }

  .masthead-link {
    margin-left: auto;
    padding: 5px 8px;
    font-size: var(--text-sm);
    gap: 4px;
  }

  .masthead-link-icon {
    display: none;
  }

  .theme-switcher {
    margin: 9px 12px 9px 6px;
    padding: 4px 6px;
    gap: 5px;
  }

  .theme-swatch {
    width: 16px;
    height: 16px;
  }

  .masthead-search {
    order: 3;
    flex: 0 0 100%;
    max-width: none;
    margin-left: 0;
    padding: 8px 12px;
    border-top: 1px solid var(--border);
    background-color: var(--bg-surface);
  }

  .app-sidebar {
    position: fixed;
    left: 0;
    top: 0;
    bottom: 0;
    width: 300px;
    max-width: 84vw;
    z-index: 1000;
    transform: translateX(-100%);
    transition: transform var(--dur-panel) var(--ease-out);
    box-shadow: var(--shadow-popover);
  }

  .app-sidebar.open {
    transform: translateX(0);
  }

  .sidebar-overlay {
    display: block;
    position: fixed;
    inset: 0;
    background-color: var(--backdrop);
    z-index: 999;
    opacity: 0;
    pointer-events: none;
    transition: opacity var(--dur-panel) var(--ease-out);
  }

  .sidebar-overlay.visible {
    opacity: 1;
    pointer-events: auto;
  }
}

@media (max-width: 480px) {
  .brand-mark {
    display: none;
  }
}
</style>
