<template>
  <div class="msg-panel">
    <!-- Empty / Welcome workspace state -->
    <div v-if="!conversation" class="msg-empty">
      <div class="msg-empty-inner">
        <svg class="msg-empty-icon" viewBox="0 0 40 40" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M8 10.5A2.5 2.5 0 0 1 10.5 8h19A2.5 2.5 0 0 1 32 10.5v14a2.5 2.5 0 0 1-2.5 2.5H17l-6.5 5v-5h0A2.5 2.5 0 0 1 8 24.5v-14Z" />
          <path d="M14 15.5h12M14 20.5h8" />
        </svg>
        <h2 class="msg-empty-title">选择一个会话开始阅读</h2>
        <p class="msg-empty-desc">从左侧列表选取对话，或使用顶部搜索框定位任意聊天记录。</p>
        <div v-if="archiveStats && archiveStats.messages > 0" class="msg-empty-stats">
          <span>{{ archiveStats.conversations.toLocaleString() }} 个会话</span>
          <span class="stats-dot" aria-hidden="true">·</span>
          <span>{{ archiveStats.messages.toLocaleString() }} 条消息</span>
          <span class="stats-dot" aria-hidden="true">·</span>
          <span>{{ archiveStats.users.toLocaleString() }} 位联系人</span>
        </div>
        <a v-else-if="archiveStats && archiveStats.conversations === 0" href="/panel" class="msg-empty-cta">
          前往控制面板同步记录
        </a>
      </div>
    </div>

    <!-- Active conversation view -->
    <template v-else>
      <div class="msg-header">
        <div class="msg-header-main">
          <h2>{{ conversation.name || '未命名' }}</h2>
          <span class="msg-total">{{ total.toLocaleString() }} 条消息</span>
        </div>

        <button
          v-if="!selfUid && senders.length >= 2"
          type="button"
          class="msg-pick-self"
          @click="showPicker = true"
        >
          设置己方视角
        </button>
        <button
          v-else-if="selfUid"
          type="button"
          class="msg-pick-self picked"
          @click="showPicker = true"
        >
          我 · {{ selfLabel }}
        </button>
      </div>

      <!-- Self UID Picker Modal -->
      <div v-if="showPicker" class="picker-overlay" @click.self="showPicker = false">
        <div class="picker-dialog" role="dialog" aria-modal="true" aria-labelledby="picker-title">
          <div class="picker-header">
            <h3 id="picker-title" class="picker-title">选择己方账号</h3>
            <button type="button" class="picker-close" aria-label="关闭" @click="showPicker = false">
              <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round">
                <path d="M4 4l8 8M12 4l-8 8" />
              </svg>
            </button>
          </div>
          <p class="picker-hint">指定后，您的消息将显示在右侧以便区分对话双方。</p>
          <div class="picker-options">
            <button
              v-for="s in senders"
              :key="s.sender_uid"
              type="button"
              class="picker-option"
              :class="{ active: selfUid === s.sender_uid }"
              @click="pickSelf(s.sender_uid)"
            >
              <span class="picker-uid">{{ userCache[s.sender_uid]?.nickname || ('UID ' + s.sender_uid.slice(-6)) }}</span>
              <span class="picker-count">{{ s.msg_count.toLocaleString() }} 条消息</span>
            </button>
          </div>
          <button v-if="selfUid" type="button" class="picker-clear" @click="pickSelf(null)">
            清除己方选择
          </button>
        </div>
      </div>

      <!-- Floating Jump Controls -->
      <button
        v-if="hasMore && atLatest"
        type="button"
        class="msg-jump-fab"
        @click="jumpToTop"
      >
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M8 13V3M3.5 7.5L8 3l4.5 4.5" />
        </svg>
        <span>最早消息</span>
      </button>
      <button
        v-if="!atLatest"
        type="button"
        class="msg-jump-fab"
        @click="jumpToBottom"
      >
        <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
          <path d="M8 3v10M3.5 8.5L8 13l4.5-4.5" />
        </svg>
        <span>最新消息</span>
      </button>

      <!-- Message Stream -->
      <div class="msg-list" ref="listRef" @scroll.passive="onListScroll">
        <div class="msg-stream">
          <div v-if="loading" class="msg-loading">正在加载消息...</div>
          <button
            v-if="hasMore && !loading && atLatest"
            type="button"
            class="msg-load-more"
            @click="loadMore"
          >
            加载更早消息
          </button>

          <template v-for="(msg, idx) in visibleMessages" :key="msg.msg_id">
            <!-- Editorial Date Separator Rule -->
            <div v-if="shouldShowDateSep(idx)" class="msg-date-sep">
              <span class="msg-date-sep-line" aria-hidden="true"></span>
              <span class="msg-date-sep-label">{{ formatDateSep(msg.timestamp) }}</span>
              <span class="msg-date-sep-line" aria-hidden="true"></span>
            </div>

            <div
              class="msg-item"
              :data-msgid="msg.msg_id"
              :class="{
                'msg-self': isSelf(msg),
                'msg-system': isSystemRow(msg),
                'msg-highlight': highlightMsgId === msg.msg_id,
              }"
            >
              <!-- System message -->
              <template v-if="isSystemRow(msg)">
                <div class="msg-system-block">
                  <div class="msg-system-text" @contextmenu="selectSystemContent">
                    {{ renderSystemMsg(msg) }}
                  </div>
                  <div
                    v-if="sysRefCache[msg.msg_id]"
                    class="msg-system-ref"
                    @click="openVideoById(sysRefCache[msg.msg_id].itemId)"
                  >
                    <img
                      v-if="sysRefCache[msg.msg_id].cover"
                      :src="sysRefCache[msg.msg_id].cover"
                      class="msg-system-ref-cover"
                      alt="视频封面"
                      @error="onImgError"
                    />
                    <span class="msg-system-ref-title">{{ sysRefCache[msg.msg_id].title }}</span>
                  </div>
                </div>
              </template>

              <!-- Normal message -->
              <template v-else>
                <div class="msg-avatar" :class="{ 'msg-avatar-self': isSelf(msg) }">
                  <img
                    v-if="getAvatarUrl(msg) && !failedUserAvatars[msg.sender_uid]"
                    :src="getAvatarUrl(msg)"
                    :alt="displayName(msg)"
                    loading="lazy"
                    @error="failedUserAvatars[msg.sender_uid] = true"
                  />
                  <span v-else>{{ displayName(msg)[0] }}</span>
                </div>

                <div class="msg-body" @contextmenu="selectMsgContent">
                  <div class="msg-sender">{{ displayName(msg) }}</div>

                  <!-- Reply / Quote bar -->
                  <div
                    v-if="getRefMsg(msg)"
                    class="msg-ref-quote"
                    @click="jumpToRefMsg(getRefMsg(msg))"
                  >
                    <span v-if="getRefNickname(getRefMsg(msg))" class="msg-ref-name">
                      {{ getRefNickname(getRefMsg(msg)) }}：
                    </span>
                    <span class="msg-ref-content">{{ getRefContent(getRefMsg(msg)) }}</span>
                  </div>

                  <!-- Emoji -->
                  <div v-if="msg.msg_type === 2 && getEmojiSrc(msg)" class="msg-media">
                    <img
                      :src="getEmojiSrc(msg)"
                      :alt="msg.content || '表情'"
                      loading="lazy"
                      @click="openLightbox(getEmojiSrc(msg))"
                      @error="onImgError"
                    />
                  </div>

                  <!-- Image / Local MP4 Video -->
                  <div v-else-if="msg.msg_type === 3" class="msg-media">
                    <video
                      v-if="isVideoMsg(msg)"
                      :src="'/media/' + msg.media_local_path"
                      controls
                      preload="metadata"
                      :poster="getInlinePic(msg)"
                    />
                    <img
                      v-else-if="getImageSrc(msg)"
                      :src="getImageSrc(msg)"
                      alt="图片"
                      loading="lazy"
                      @click="openLightbox(getImageSrc(msg))"
                    />
                    <div v-else class="msg-media-missing">图片已失效</div>
                  </div>

                  <!-- Share Card (msg_type=4) -->
                  <div v-else-if="msg.msg_type === 4" class="msg-share-card" @click="openShare(msg)">
                    <div v-if="getShareInfo(msg).comment || getShareInfo(msg).commentImg" class="msg-share-comment">
                      <span v-if="getShareInfo(msg).commentUser" class="msg-share-comment-user">{{ getShareInfo(msg).commentUser }}：</span>{{ getShareInfo(msg).comment }}
                      <img
                        v-if="getShareInfo(msg).commentImg"
                        :src="getShareInfo(msg).commentImg"
                        class="msg-share-comment-img"
                        alt="评论配图"
                        loading="lazy"
                        @error="onImgError"
                      />
                    </div>
                    <div class="msg-share-card-inner">
                      <div class="msg-share-card-body">
                        <div class="msg-share-card-title">{{ getShareInfo(msg).title || '分享内容' }}</div>
                        <div v-if="getShareInfo(msg).author" class="msg-share-card-author">
                          @{{ getShareInfo(msg).author }}
                        </div>
                      </div>
                      <img
                        v-if="getShareInfo(msg).cover"
                        :src="getShareInfo(msg).cover"
                        class="msg-share-card-cover"
                        alt="封面"
                        loading="lazy"
                        @error="onImgError"
                      />
                    </div>
                  </div>

                  <!-- JSON Video (local .mp4 player or poster + duration) -->
                  <div v-else-if="isJsonVideo(msg)" class="msg-media msg-video-poster">
                    <video
                      v-if="hasLocalVideo(msg)"
                      :src="'/media/' + msg.media_local_path"
                      :poster="getVideoPoster(msg)"
                      controls
                      preload="none"
                      class="msg-video-player"
                    />
                    <template v-else>
                      <img
                        v-if="getVideoPoster(msg)"
                        :src="getVideoPoster(msg)"
                        alt="视频封面"
                        loading="lazy"
                        @click="openLightbox(getVideoPoster(msg))"
                      />
                      <div v-else class="msg-media-missing">视频</div>
                      <div class="msg-video-overlay">
                        <span class="msg-video-play" aria-hidden="true">
                          <svg viewBox="0 0 24 24" fill="currentColor">
                            <path d="M8 5.5v13l10-6.5-10-6.5z" />
                          </svg>
                        </span>
                        <span v-if="getVideoDuration(msg)" class="msg-video-dur">{{ getVideoDuration(msg) }}</span>
                      </div>
                    </template>
                  </div>

                  <!-- JSON Sticker -->
                  <div v-else-if="isJsonSticker(msg)" class="msg-media">
                    <img
                      v-if="getStickerUrl(msg)"
                      :src="getStickerUrl(msg)"
                      alt="贴纸"
                      loading="lazy"
                      @click="openLightbox(getStickerUrl(msg))"
                      @error="onImgError"
                    />
                    <div v-else class="msg-media-missing">贴纸</div>
                  </div>

                  <!-- JSON Share Card -->
                  <div v-else-if="isJsonShare(msg)" class="msg-share-card" @click="openShare(msg)">
                    <div v-if="getShareInfo(msg).comment || getShareInfo(msg).commentImg" class="msg-share-comment">
                      <span v-if="getShareInfo(msg).commentUser" class="msg-share-comment-user">{{ getShareInfo(msg).commentUser }}：</span>{{ getShareInfo(msg).comment }}
                      <img
                        v-if="getShareInfo(msg).commentImg"
                        :src="getShareInfo(msg).commentImg"
                        class="msg-share-comment-img"
                        alt="评论配图"
                        loading="lazy"
                        @error="onImgError"
                      />
                    </div>
                    <div class="msg-share-card-inner">
                      <div class="msg-share-card-body">
                        <div class="msg-share-card-title">{{ getShareInfo(msg).title || '分享内容' }}</div>
                        <div v-if="getShareInfo(msg).author" class="msg-share-card-author">
                          @{{ getShareInfo(msg).author }}
                        </div>
                      </div>
                      <img
                        v-if="getShareInfo(msg).cover"
                        :src="getShareInfo(msg).cover"
                        class="msg-share-card-cover"
                        alt="封面"
                        loading="lazy"
                        @error="onImgError"
                      />
                    </div>
                  </div>

                  <!-- Voice message -->
                  <div v-else-if="isVoiceMsg(msg)" class="msg-voice">
                    <audio controls preload="none" :src="getVoiceUrl(msg)"></audio>
                    <span class="msg-voice-dur">{{ getVoiceDuration(msg) }}″</span>
                  </div>

                  <!-- Video Comment (aweType=700) -->
                  <div v-else-if="isVideoComment(msg)" class="msg-share-card" @click="openShare(msg)">
                    <div class="msg-share-comment" v-html="highlightText(msg.content)"></div>
                    <div class="msg-share-card-ref">
                      <svg class="msg-share-card-ref-icon" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
                        <path d="M5 3.5v9l7.5-4.5L5 3.5z" />
                      </svg>
                      <span>查看关联视频</span>
                    </div>
                  </div>

                  <!-- Plain text bubble -->
                  <div v-else class="msg-bubble" v-html="highlightText(msg.content)"></div>

                  <!-- Timestamp & recalled notice -->
                  <div class="msg-time" :title="formatFullTime(msg.timestamp)">
                    <template v-if="isRecalled(msg)">
                      <span class="msg-recalled-label">已撤回</span>
                      <span class="msg-time-sep" aria-hidden="true">·</span>
                    </template>
                    <span>{{ formatTime(msg.timestamp) }}</span>
                  </div>
                </div>
              </template>
            </div>
          </template>

          <button
            v-if="hasMore && !loading && !atLatest"
            type="button"
            class="msg-load-more"
            @click="loadMore"
          >
            加载更新消息
          </button>

          <div v-if="visibleMessages.length === 0 && !loading" class="msg-no-data">
            暂无消息记录
          </div>
        </div>
      </div>
    </template>

    <!-- Sharp Image Lightbox -->
    <div v-if="lightboxSrc" class="lightbox-overlay" @click.self="closeLightbox">
      <img class="lightbox-img" :src="lightboxSrc" alt="原图预览" @click.self="closeLightbox" />
      <button type="button" class="lightbox-close" aria-label="关闭预览" @click="closeLightbox">
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">
          <path d="M5 5l10 10M15 5L5 15" />
        </svg>
      </button>
    </div>
  </div>
</template>

<script setup>
import { ref, reactive, computed, watch, nextTick, onMounted, onUnmounted } from 'vue'

const props = defineProps({
  conversation: Object,
  searchHighlight: String,
  jumpToSeq: Number,
})
const emit = defineEmits(['jumped'])

const messages = ref([])
const total = ref(0)
const loading = ref(false)
let scrollLocked = false
const hasMore = ref(false)
const atLatest = ref(true)
const listRef = ref(null)
const senders = ref([])
const selfUid = ref(localStorage.getItem('selfUid') || '')
const showPicker = ref(false)
const archiveStats = ref(null)

// Caches
const userCache = reactive({})
const failedUserAvatars = reactive({})
const cjCache = new Map()
const sysRefCache = reactive({})

const visibleMessages = computed(() => messages.value.filter(shouldShow))

const selfLabel = computed(() => {
  if (!selfUid.value) return ''
  return userCache[selfUid.value]?.nickname || selfUid.value.slice(-4)
})

function isSystemRow(msg) {
  return (msg.msg_type === 0 && !isVoiceMsg(msg)) || isJsonSystemMsg(msg)
}

function getDayKey(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  return `${d.getFullYear()}-${d.getMonth() + 1}-${d.getDate()}`
}

function shouldShowDateSep(index) {
  const cur = visibleMessages.value[index]
  if (!cur?.timestamp) return false
  const curDay = getDayKey(cur.timestamp)
  if (!curDay) return false
  if (index === 0) return true
  const prev = visibleMessages.value[index - 1]
  return getDayKey(prev?.timestamp) !== curDay
}

function formatDateSep(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const now = new Date()
  if (d.toDateString() === now.toDateString()) return '今天'
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (d.toDateString() === yesterday.toDateString()) return '昨天'
  if (d.getFullYear() === now.getFullYear()) {
    return `${d.getMonth() + 1}月${d.getDate()}日`
  }
  return `${d.getFullYear()}年${d.getMonth() + 1}月${d.getDate()}日`
}

function getContentJson(msg) {
  if (cjCache.has(msg.msg_id)) return cjCache.get(msg.msg_id)
  let cj = null
  try {
    if (msg.raw_data) {
      const raw = typeof msg.raw_data === 'string' ? JSON.parse(msg.raw_data) : msg.raw_data
      if (raw.content_json) {
        cj = typeof raw.content_json === 'string' ? JSON.parse(raw.content_json) : raw.content_json
      }
    }
  } catch {}
  cjCache.set(msg.msg_id, cj)
  return cj
}

function isSelf(msg) {
  if (!selfUid.value) return false
  return msg.sender_uid === selfUid.value
}

function displayName(msg) {
  if (selfUid.value && msg.sender_uid === selfUid.value) {
    const u = userCache[msg.sender_uid]
    return u?.nickname || '我'
  }
  const u = userCache[msg.sender_uid]
  if (u?.nickname) return u.nickname
  if (msg.sender_name && msg.sender_name !== '__self__') return msg.sender_name
  return props.conversation?.name || '对方'
}

function getAvatarUrl(msg) {
  const u = userCache[msg.sender_uid]
  if (!u?.avatar_url) return null
  if (u.avatar_url.startsWith('avatars/')) return `/media/${u.avatar_url}`
  if (u.avatar_url.startsWith('http')) return u.avatar_url
  return null
}

async function fetchUserInfo(uid) {
  if (!uid || userCache[uid]) return
  try {
    const res = await fetch(`/api/users/${uid}`)
    if (res.ok) {
      userCache[uid] = await res.json()
    }
  } catch {}
}

async function loadUserInfoForMessages(msgList) {
  const uids = new Set()
  for (const msg of msgList) {
    if (msg.sender_uid && !userCache[msg.sender_uid]) uids.add(msg.sender_uid)
  }
  await Promise.all(Array.from(uids).map(uid => fetchUserInfo(uid)))
}

function pickSelf(uid) {
  selfUid.value = uid || ''
  if (uid) {
    localStorage.setItem('selfUid', uid)
  } else {
    localStorage.removeItem('selfUid')
  }
  showPicker.value = false
}

function isJsonSystemMsg(msg) {
  if (msg.msg_type !== 1) return false
  if (!msg.content || !msg.content.startsWith('{')) return false
  if (isJsonSticker(msg)) return false
  return msg.content.includes('"tips"') && msg.content.includes('"aweType"')
}

function isJsonSticker(msg) {
  if (msg.msg_type !== 1) return false
  if (!msg.content || !msg.content.startsWith('{')) return false
  if (msg.content.includes('"stickers"') || msg.content.includes('"joker_stickers"')) return true
  const cj = getContentJson(msg)
  if (cj && (cj.stickers || cj.joker_stickers)) return true
  return false
}

function getStickerUrl(msg) {
  const cj = getContentJson(msg)
  const source = cj || tryParseShareContent(msg.content)
  if (!source) return null
  if (source.stickers?.length > 0) {
    return source.stickers[0].static_url?.url_list?.[0] || null
  }
  if (source.joker_stickers?.length > 0) {
    return source.joker_stickers[0].static_url?.url_list?.[0] || null
  }
  return null
}

function shouldShow(msg) {
  if (msg.msg_type === 0 && !isVoiceMsg(msg)) return !!renderSystemMsg(msg)
  if (isJsonSystemMsg(msg)) return !!renderSystemMsg(msg)
  return true
}

function renderSystemMsg(msg) {
  const cj = getContentJson(msg)
  const source = cj || tryParseJson(msg.content)
  if (!source) {
    return (msg.content && msg.content !== '{}') ? msg.content : ''
  }
  if (source.tips) {
    let text = source.tips
    if (source.template) {
      for (const t of source.template) {
        text = text.replace(`{{${t.key}}}`, t.name || '')
      }
    }
    return text
  }
  if (source.hint_text) return source.hint_text
  if (Object.keys(source).length <= 1) return ''
  return (msg.content && msg.content !== '{}') ? msg.content : ''
}

function extractServerMsgIds(msg) {
  const ids = []
  try {
    const raw = typeof msg.raw_data === 'string' ? msg.raw_data : JSON.stringify(msg.raw_data)
    const re = /server_message_id\\?"?\s*:\s*(\d{15,})/g
    let match
    while ((match = re.exec(raw)) !== null) {
      ids.push(match[1])
    }
  } catch {}
  return ids
}

async function loadSysRefs(msgList) {
  for (const msg of msgList) {
    if (msg.msg_type !== 0 || sysRefCache[msg.msg_id]) continue
    const smids = extractServerMsgIds(msg)
    if (!smids.length) continue
    for (const smid of smids) {
      try {
        const res = await fetch(`/api/messages/srv_${smid}`)
        if (!res.ok) continue
        const refMsg = await res.json()
        const info = getShareInfo(refMsg)
        if (info.title || info.cover) {
          sysRefCache[msg.msg_id] = info
          break
        }
      } catch {}
    }
  }
}

function openVideoById(itemId) {
  if (itemId) window.open(`https://www.douyin.com/video/${itemId}`, '_blank')
}

function tryParseJson(str) {
  if (!str || !str.startsWith('{')) return null
  try { return JSON.parse(str) } catch { return null }
}

function isVideoComment(msg) {
  const cj = getContentJson(msg)
  if (!cj) return false
  return cj.aweType === 700 && !!cj.related_share_video?.itemId
}

function isJsonShare(msg) {
  if (msg.msg_type === 4) return false
  if (!msg.content || !msg.content.startsWith('{')) return false
  return msg.content.includes('content_title') || msg.content.includes('cover_url')
}

function getShareInfo(msg) {
  const cj = getContentJson(msg)
  const source = cj || tryParseShareContent(msg.content)
  if (!source) return { title: '', author: '', cover: '', itemId: '', productUrl: '', comment: '', commentUser: '', commentImg: '' }

  const patch = source.im_dynamic_patch
  if (patch?.raw_data) {
    try {
      const pr = typeof patch.raw_data === 'string' ? JSON.parse(patch.raw_data) : patch.raw_data
      const title = pr.content_top?.content || extractShareTitle(msg.content) || ''
      const cover = pr.top?.content || ''
      let productUrl = ''
      const actions = pr.whole_card?.action_info
      if (actions?.[0]?.params?.schema) {
        const m = actions[0].params.schema.match(/commodity_id=(\d+)/)
        if (m) productUrl = 'https://www.douyin.com/product/' + m[1]
      }
      return { title, author: '', cover, itemId: '', productUrl, comment: '', commentUser: '', commentImg: '' }
    } catch {}
  }

  const comment = source.comment || source.text || ''
  const commentUser = source.comment_user_name || ''
  const commentImg = source.comment_url?.url_list?.[0] || ''
  const relatedVideo = source.related_share_video || {}
  return {
    title: source.content_title || source.aweme_title || extractShareTitle(msg.content) || '',
    author: source.content_name || '',
    cover: source.cover_url?.url_list?.[0] || '',
    itemId: source.itemId || relatedVideo.itemId || '',
    productUrl: '',
    comment,
    commentUser,
    commentImg,
  }
}

function tryParseShareContent(content) {
  if (!content || !content.startsWith('{')) return null
  try {
    const obj = JSON.parse(content)
    if (obj.content_title || obj.cover_url) return obj
  } catch {}
  return null
}

function extractShareTitle(content) {
  if (!content) return ''
  const m = content.match(/^(?:分享\[.+?\][:：]\s*|^\[分享视频\])(.+)/s)
  return m ? m[1].trim() : ''
}

function getInlinePic(msg) {
  const cj = getContentJson(msg)
  if (cj?.inline_pic) {
    return 'data:image/webp;base64,' + cj.inline_pic.replace(/\r?\n/g, '')
  }
  return null
}

function isVideoMsg(msg) {
  return msg.media_local_path && /\.mp4$/i.test(msg.media_local_path)
}

function isJsonVideo(msg) {
  if (msg.msg_type === 5) return true
  if (msg.msg_type !== 1) return false
  const cj = getContentJson(msg)
  return !!(cj && cj.video && cj.video.vid)
}

function hasLocalVideo(msg) {
  return msg.media_local_path && /\.mp4$/i.test(msg.media_local_path)
}

function getVideoPoster(msg) {
  return getInlinePic(msg)
}

function getVideoDuration(msg) {
  const cj = getContentJson(msg)
  const d = cj?.duration
  if (d === undefined || d === null) return ''
  const n = typeof d === 'string' ? parseFloat(d) : Number(d)
  if (!n || isNaN(n)) return ''
  return Math.round(n) + '″'
}

function getImageSrc(msg) {
  if (msg.media_local_path && !isVideoMsg(msg)) return '/media/' + msg.media_local_path
  return getInlinePic(msg)
}

function selectMsgContent(e) {
  const body = e.currentTarget
  if (!body) return
  const content = body.querySelector(
    ':scope > .msg-bubble, :scope > .msg-share-card, :scope > .msg-share-comment, :scope > .msg-media, :scope > .msg-voice'
  )
  const target = content || body
  const range = document.createRange()
  range.selectNodeContents(target)
  const sel = window.getSelection()
  sel.removeAllRanges()
  sel.addRange(range)
}

function selectSystemContent(e) {
  const el = e.currentTarget
  if (!el) return
  const range = document.createRange()
  range.selectNodeContents(el)
  const sel = window.getSelection()
  sel.removeAllRanges()
  sel.addRange(range)
}

function getEmojiSrc(msg) {
  if (msg.media_local_path) return '/media/' + msg.media_local_path
  return msg.media_url || null
}

function isRecalled(msg) {
  const cj = getContentJson(msg)
  if (cj?.is_recalled) return true
  if (!msg.raw_data) return false
  try {
    const raw = typeof msg.raw_data === 'string' ? JSON.parse(msg.raw_data) : msg.raw_data
    return !!raw.is_recalled
  } catch { return false }
}

function isVoiceMsg(msg) {
  const cj = getContentJson(msg)
  if (cj?.resource_url?.url_list?.length) return true
  if (msg.content?.startsWith('{') && msg.content.includes('resource_url')) {
    try { const o = JSON.parse(msg.content); return !!o.resource_url?.url_list?.length } catch {}
  }
  return false
}

function getVoiceUrl(msg) {
  const cj = getContentJson(msg)
  const source = cj || tryParseJson(msg.content)
  if (!source?.resource_url?.url_list?.length) return ''
  if (msg.media_local_path) return `/media/${msg.media_local_path}`
  return source.resource_url.url_list[0]
}

function getVoiceDuration(msg) {
  const cj = getContentJson(msg)
  const source = cj || tryParseJson(msg.content)
  if (!source?.duration) return '?'
  return Math.round(source.duration / 1000)
}

function getRefMsg(msg) {
  if (!msg.ref_msg) return null
  try {
    const ref = typeof msg.ref_msg === 'string' ? JSON.parse(msg.ref_msg) : msg.ref_msg
    if (ref.content || ref.nickname) return ref
    if (ref.server_id && String(ref.server_id).length >= 15) return ref
    if (ref.content_json) return ref
  } catch {}
  return null
}

function getRefContent(ref) {
  if (!ref) return ''
  if (ref.content) return ref.content
  if (ref.refmsg_content) {
    try {
      const cj = JSON.parse(ref.refmsg_content)
      if (cj.text) return cj.text
    } catch {}
  }
  if (ref.content_json) {
    try {
      const cj = JSON.parse(ref.content_json)
      if (cj.text) return cj.text
      if (cj.content_title) return `[分享] ${cj.content_title}`
      if (cj.aweType === 501 || cj.aweType === 507) return '[表情]'
    } catch {}
    if (!ref.content_json.startsWith('{')) return ref.content_json
  }
  return '[消息]'
}

function getRefNickname(ref) {
  if (!ref) return ''
  return ref.nickname || ''
}

const highlightMsgId = ref(null)
const lightboxSrc = ref(null)

function openLightbox(src) {
  if (!src) return
  lightboxSrc.value = src
}

function closeLightbox() {
  lightboxSrc.value = null
}

function onKeydown(e) {
  if (e.key === 'Escape') {
    if (lightboxSrc.value) closeLightbox()
    else if (showPicker.value) showPicker.value = false
  }
}

async function jumpToRefMsg(ref) {
  if (!ref || !ref.server_id || !props.conversation) return
  const msgId = `srv_${ref.server_id}`
  scrollLocked = true
  try {
    const existing = listRef.value?.querySelector(`[data-msgid="${msgId}"]`)
    if (existing) {
      existing.scrollIntoView({ block: 'center' })
      highlightMsgId.value = msgId
      setTimeout(() => { highlightMsgId.value = null }, 2200)
      return
    }
    const res = await fetch(`/api/messages/${msgId}`)
    if (!res.ok) return
    const msg = await res.json()
    if (!msg.seq) return
    const targetSeq = Math.max(0, msg.seq - 50)
    messages.value = []
    cjCache.clear()
    loading.value = true
    const url = `/api/conversations/${props.conversation.conv_id}/messages?page_size=100&after_seq=${targetSeq}`
    const res2 = await fetch(url)
    const data = await res2.json()
    loading.value = false
    messages.value = data.items
    total.value = data.total
    hasMore.value = messages.value.length < data.total
    atLatest.value = false
    loadUserInfoForMessages(data.items)
    loadSysRefs(data.items)
    await nextTick()
    const el = listRef.value?.querySelector(`[data-msgid="${msgId}"]`)
    if (el) {
      el.scrollIntoView({ block: 'center' })
      highlightMsgId.value = msgId
      setTimeout(() => { highlightMsgId.value = null }, 2200)
    }
  } catch {} finally {
    loading.value = false
    setTimeout(() => { scrollLocked = false }, 300)
  }
}

function openShare(msg) {
  const info = getShareInfo(msg)
  if (info.productUrl) {
    window.open(info.productUrl, '_blank')
  } else if (info.itemId) {
    window.open(`https://www.douyin.com/video/${info.itemId}`, '_blank')
  }
}

async function fetchSenders(convId) {
  try {
    const res = await fetch(`/api/conversations/${convId}/senders`)
    if (!res.ok) return
    senders.value = await res.json()
    for (const s of senders.value) {
      fetchUserInfo(s.sender_uid)
    }
  } catch {}
}

async function fetchStats() {
  try {
    const res = await fetch('/api/stats')
    if (res.ok) {
      archiveStats.value = await res.json()
    }
  } catch {}
}

async function fetchMessages(convId, beforeSeq = null, afterSeq = null) {
  loading.value = true
  try {
    let url = `/api/conversations/${convId}/messages?page_size=100`
    if (beforeSeq !== null) url += `&before_seq=${beforeSeq}`
    if (afterSeq !== null) url += `&after_seq=${afterSeq}`
    const res = await fetch(url)
    if (!res.ok) return
    const data = await res.json()

    cjCache.clear()
    scrollLocked = true

    if (beforeSeq === null && afterSeq === null) {
      messages.value = data.items
      atLatest.value = true
      await nextTick()
      if (listRef.value) listRef.value.scrollTop = listRef.value.scrollHeight
    } else if (afterSeq !== null && afterSeq === 0) {
      messages.value = data.items
      atLatest.value = false
      await nextTick()
      if (listRef.value) listRef.value.scrollTop = 0
    } else if (afterSeq !== null) {
      messages.value = [...messages.value, ...data.items]
      if (data.items.length === 0 || messages.value.length >= data.total) {
        atLatest.value = true
      }
    } else {
      const list = listRef.value
      const prevHeight = list ? list.scrollHeight : 0
      messages.value = [...data.items, ...messages.value]
      await nextTick()
      if (list) list.scrollTop = list.scrollHeight - prevHeight
    }
    setTimeout(() => { scrollLocked = false }, 200)

    total.value = data.total
    hasMore.value = messages.value.length < data.total
    loadUserInfoForMessages(data.items)
    loadSysRefs(data.items)
  } finally {
    loading.value = false
  }
}

function loadMore() {
  if (props.conversation && messages.value.length > 0) {
    if (atLatest.value) {
      const minSeq = Math.min(...messages.value.map(m => m.seq))
      fetchMessages(props.conversation.conv_id, minSeq)
    } else {
      const maxSeq = Math.max(...messages.value.map(m => m.seq))
      fetchMessages(props.conversation.conv_id, null, maxSeq)
    }
  }
}

async function jumpToTop() {
  if (!props.conversation) return
  await fetchMessages(props.conversation.conv_id, null, 0)
}

async function jumpToBottom() {
  if (!props.conversation) return
  await fetchMessages(props.conversation.conv_id)
}

let scrollDebounce = false
function onListScroll() {
  if (scrollDebounce || scrollLocked) return
  const list = listRef.value
  if (!list || loading.value || !hasMore.value) return
  const threshold = 100
  if (list.scrollTop < threshold) {
    const minSeq = Math.min(...messages.value.map(m => m.seq))
    if (minSeq > 1) {
      scrollDebounce = true
      fetchMessages(props.conversation.conv_id, minSeq)
      setTimeout(() => { scrollDebounce = false }, 500)
    }
  }
  if (list.scrollHeight - list.scrollTop - list.clientHeight < threshold && !atLatest.value) {
    scrollDebounce = true
    const maxSeq = Math.max(...messages.value.map(m => m.seq))
    fetchMessages(props.conversation.conv_id, null, maxSeq)
    setTimeout(() => { scrollDebounce = false }, 500)
  }
}

onMounted(() => {
  fetchStats()
  if (selfUid.value) fetchUserInfo(selfUid.value)
  window.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
  window.removeEventListener('keydown', onKeydown)
})

function formatTime(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const pad = n => String(n).padStart(2, '0')
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function formatFullTime(ts) {
  if (!ts) return ''
  const d = new Date(ts * 1000)
  const pad = n => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`
}

function escapeHtml(text) {
  const div = document.createElement('div')
  div.textContent = text
  return div.innerHTML
}

function highlightText(text) {
  if (!text) return ''
  const safe = escapeHtml(text)
  if (!props.searchHighlight) return safe
  const escaped = props.searchHighlight.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  return safe.replace(
    new RegExp(`(${escaped})`, 'gi'),
    '<mark style="background:var(--highlight);color:var(--highlight-text);padding:0 3px;border-radius:2px">$1</mark>'
  )
}

function onImgError(e) {
  e.target.style.display = 'none'
}

watch(() => props.conversation, (conv) => {
  if (conv) {
    messages.value = []
    cjCache.clear()
    fetchSenders(conv.conv_id)
    if (!props.jumpToSeq) {
      fetchMessages(conv.conv_id)
    }
  }
})

watch(() => props.jumpToSeq, async (seq) => {
  if (seq && props.conversation) {
    messages.value = []
    cjCache.clear()
    const targetSeq = Math.max(0, seq - 50)
    await fetchMessages(props.conversation.conv_id, null, targetSeq)
    await nextTick()
    const targetMsg = messages.value.find(m => m.seq === seq)
    if (targetMsg && listRef.value) {
      const el = listRef.value.querySelector(`[data-msgid="${targetMsg.msg_id}"]`)
      if (el) {
        el.scrollIntoView({ block: 'center' })
        highlightMsgId.value = targetMsg.msg_id
        setTimeout(() => { highlightMsgId.value = null }, 3000)
      }
    }
    emit('jumped')
  }
})
</script>

<style scoped>
.msg-panel {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  background-color: var(--bg-canvas);
  position: relative;
}

/* Empty workspace state */
.msg-empty {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 32px 24px;
}

.msg-empty-inner {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  max-width: 380px;
}

.msg-empty-icon {
  width: 40px;
  height: 40px;
  color: var(--text-muted);
  margin-bottom: 14px;
}

.msg-empty-title {
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--text-primary);
  letter-spacing: -0.015em;
  margin-bottom: 8px;
}

.msg-empty-desc {
  font-size: var(--text-base);
  color: var(--text-secondary);
  line-height: 1.6;
}

.msg-empty-stats {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  align-items: center;
  gap: 8px;
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--border);
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
}

.stats-dot {
  color: var(--border-strong);
}

.msg-empty-cta {
  margin-top: 20px;
  padding: 9px 18px;
  border-radius: 6px;
  background-color: var(--accent);
  color: #ffffff;
  font-size: var(--text-base);
  font-weight: 500;
  text-decoration: none;
  transition: background-color var(--dur-fast) var(--ease-out);
}

.msg-empty-cta:hover {
  background-color: var(--accent-hover);
}

/* Active conversation header */
.msg-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 13px 24px;
  background-color: var(--bg-surface);
  border-bottom: 1px solid var(--border);
  flex-shrink: 0;
}

.msg-header-main {
  display: flex;
  align-items: baseline;
  gap: 12px;
  min-width: 0;
}

.msg-header h2 {
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--text-primary);
  letter-spacing: -0.015em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.msg-total {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  white-space: nowrap;
  flex-shrink: 0;
}

.msg-pick-self {
  padding: 5px 11px;
  border: 1px solid var(--border-strong);
  border-radius: 6px;
  background-color: transparent;
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
  flex-shrink: 0;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.msg-pick-self:hover {
  background-color: var(--bg-hover);
  border-color: var(--accent);
  color: var(--text-primary);
}

.msg-pick-self.picked {
  border-color: var(--accent);
  background-color: var(--accent-soft);
  color: var(--accent);
}

/* Self UID Picker Modal */
.picker-overlay {
  position: fixed;
  inset: 0;
  background-color: var(--backdrop);
  z-index: 1500;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
}

.picker-dialog {
  background-color: var(--bg-surface);
  border: 1px solid var(--border-strong);
  border-radius: 10px;
  padding: 20px;
  width: 360px;
  max-width: 100%;
  box-shadow: var(--shadow-popover);
}

.picker-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.picker-title {
  font-size: var(--text-lg);
  font-weight: 600;
  color: var(--text-primary);
}

.picker-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-muted);
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.picker-close svg {
  width: 15px;
  height: 15px;
}

.picker-close:hover {
  background-color: var(--bg-hover);
  color: var(--text-primary);
}

.picker-hint {
  font-size: var(--text-sm);
  color: var(--text-muted);
  margin-bottom: 16px;
  line-height: 1.5;
}

.picker-options {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.picker-option {
  width: 100%;
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12px;
  padding: 11px 14px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background-color: var(--bg-canvas);
  color: var(--text-primary);
  cursor: pointer;
  text-align: left;
  transition: border-color var(--dur-fast) var(--ease-out), background-color var(--dur-fast) var(--ease-out);
}

.picker-option:hover {
  border-color: var(--border-strong);
  background-color: var(--bg-hover);
}

.picker-option.active {
  border-color: var(--accent);
  background-color: var(--accent-soft);
}

.picker-uid {
  font-size: var(--text-base);
  font-weight: 500;
  font-variant-numeric: tabular-nums;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.picker-count {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  flex-shrink: 0;
}

.picker-clear {
  width: 100%;
  margin-top: 12px;
  padding: 8px 12px;
  border: none;
  border-radius: 6px;
  background: transparent;
  color: var(--text-muted);
  font-size: var(--text-sm);
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.picker-clear:hover {
  background-color: var(--bg-hover);
  color: var(--accent);
}

/* Message Scroll Canvas */
.msg-list {
  flex: 1;
  min-height: 0;
  overflow-y: auto;
  padding: 16px 24px 76px;
}

.msg-stream {
  max-width: 880px;
  margin: 0 auto;
}

.msg-loading,
.msg-no-data {
  text-align: center;
  color: var(--text-muted);
  padding: 24px 16px;
  font-size: var(--text-sm);
}

.msg-load-more {
  display: block;
  margin: 4px auto 16px;
  padding: 7px 16px;
  border: 1px solid var(--border);
  border-radius: 6px;
  background-color: var(--bg-surface);
  color: var(--text-secondary);
  font-size: var(--text-sm);
  font-weight: 500;
  cursor: pointer;
  transition: border-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out), background-color var(--dur-fast) var(--ease-out);
}

.msg-load-more:hover {
  border-color: var(--accent);
  color: var(--accent);
  background-color: var(--bg-hover);
}

/* Floating Jump FAB (anchored to message panel) */
.msg-jump-fab {
  position: absolute;
  right: 24px;
  bottom: 24px;
  z-index: 30;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 8px 15px;
  background-color: var(--bg-surface);
  color: var(--text-primary);
  border: 1px solid var(--border-strong);
  border-radius: 999px;
  font-size: var(--text-sm);
  font-weight: 500;
  cursor: pointer;
  box-shadow: var(--shadow-fab);
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out), color var(--dur-fast) var(--ease-out);
}

.msg-jump-fab svg {
  width: 14px;
  height: 14px;
  color: var(--accent);
}

.msg-jump-fab:hover {
  border-color: var(--accent);
  color: var(--accent);
  background-color: var(--bg-surface);
}

/* Date Separator Rule Line */
.msg-date-sep {
  display: flex;
  align-items: center;
  gap: 14px;
  margin: 22px 0 16px;
}

.msg-date-sep-line {
  flex: 1;
  height: 1px;
  background-color: var(--border);
}

.msg-date-sep-label {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  white-space: nowrap;
}

/* System message */
.msg-item.msg-system {
  max-width: 100%;
  justify-content: center;
  margin: 14px 0;
}

.msg-system-block {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  max-width: 82%;
}

.msg-system-text {
  font-size: var(--text-sm);
  color: var(--text-muted);
  line-height: 1.5;
  text-align: center;
  padding: 2px 8px;
}

.msg-system-ref {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background-color: var(--bg-surface);
  border: 1px solid var(--border);
  border-radius: 8px;
  cursor: pointer;
  max-width: 300px;
  transition: border-color var(--dur-fast) var(--ease-out), background-color var(--dur-fast) var(--ease-out);
}

.msg-system-ref:hover {
  border-color: var(--accent);
  background-color: var(--bg-hover);
}

.msg-system-ref-cover {
  width: 38px;
  height: 38px;
  border-radius: 4px;
  object-fit: cover;
  flex-shrink: 0;
}

.msg-system-ref-title {
  font-size: var(--text-sm);
  color: var(--text-secondary);
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  line-height: 1.4;
}

/* Message Item Row */
.msg-item {
  display: flex;
  gap: 11px;
  margin-bottom: 16px;
  max-width: 68%;
  padding: 4px 6px;
  border-radius: 8px;
  transition: background-color 240ms var(--ease-out);
}

.msg-item.msg-self {
  flex-direction: row-reverse;
  margin-left: auto;
}

.msg-item.msg-highlight {
  background-color: var(--accent-soft);
  animation: highlight-fade 2.2s var(--ease-out);
}

@keyframes highlight-fade {
  0% { background-color: var(--accent-soft); }
  70% { background-color: var(--accent-soft); }
  100% { background-color: transparent; }
}

.msg-avatar {
  width: 34px;
  height: 34px;
  border-radius: 50%;
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: var(--text-base);
  font-weight: 600;
  flex-shrink: 0;
  margin-top: 2px;
  overflow: hidden;
}

.msg-avatar-self {
  background-color: var(--accent-soft);
  border-color: var(--accent);
  color: var(--accent);
}

.msg-avatar img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.msg-avatar span {
  width: 100%;
  height: 100%;
  display: flex;
  align-items: center;
  justify-content: center;
}

.msg-body {
  min-width: 0;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
}

.msg-item.msg-self .msg-body {
  align-items: flex-end;
}

.msg-sender {
  font-size: var(--text-sm);
  color: var(--text-muted);
  margin-bottom: 4px;
}

/* Quote / Reply Accent Bar */
.msg-ref-quote {
  padding: 6px 10px;
  margin-bottom: 6px;
  background-color: var(--bg-subtle);
  border-left: 3px solid var(--accent);
  border-radius: 0 6px 6px 0;
  font-size: var(--text-sm);
  line-height: 1.45;
  color: var(--text-secondary);
  max-width: 360px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out);
}

.msg-ref-quote:hover {
  background-color: var(--bg-hover);
}

.msg-ref-name {
  font-weight: 600;
  color: var(--text-primary);
}

.msg-ref-content {
  color: var(--text-secondary);
}

/* Text Bubble */
.msg-bubble {
  background-color: var(--bg-msg-other);
  border: 1px solid var(--bg-msg-other-border);
  color: var(--text-primary);
  padding: 10px 14px;
  border-radius: 10px;
  border-top-left-radius: 3px;
  font-size: var(--text-base);
  line-height: 1.62;
  word-break: break-word;
  white-space: pre-wrap;
}

.msg-item.msg-self .msg-bubble {
  background-color: var(--bg-msg-self);
  border-color: var(--bg-msg-self-border);
  border-top-left-radius: 10px;
  border-top-right-radius: 3px;
}

/* Share Card */
.msg-share-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  background-color: var(--bg-msg-other);
  border: 1px solid var(--bg-msg-other-border);
  border-left: 3px solid var(--accent);
  border-radius: 8px;
  padding: 11px 13px;
  cursor: pointer;
  max-width: 340px;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
}

.msg-item.msg-self .msg-share-card {
  background-color: var(--bg-msg-self);
  border-color: var(--bg-msg-self-border);
  border-left: 3px solid var(--accent);
}

.msg-share-card:hover {
  background-color: var(--bg-hover);
  border-color: var(--border-strong);
  border-left-color: var(--accent);
}

.msg-share-comment {
  font-size: var(--text-base);
  line-height: 1.55;
  color: var(--text-primary);
  word-break: break-word;
}

.msg-share-comment-user {
  font-weight: 600;
  color: var(--accent);
}

.msg-share-comment-img {
  display: block;
  max-width: 190px;
  max-height: 190px;
  border-radius: 6px;
  margin-top: 6px;
  object-fit: contain;
  border: 1px solid var(--border);
}

.msg-share-card-inner {
  display: flex;
  gap: 11px;
  align-items: center;
}

.msg-share-card-body {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.msg-share-card-title {
  font-size: var(--text-base);
  font-weight: 500;
  line-height: 1.45;
  color: var(--text-primary);
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
  word-break: break-word;
}

.msg-share-card-author {
  font-size: var(--text-sm);
  color: var(--text-muted);
}

.msg-share-card-cover {
  width: 60px;
  height: 60px;
  border-radius: 6px;
  object-fit: cover;
  flex-shrink: 0;
  border: 1px solid var(--border);
}

.msg-share-card-ref {
  display: flex;
  align-items: center;
  gap: 6px;
  padding-top: 8px;
  border-top: 1px solid var(--border);
  font-size: var(--text-sm);
  color: var(--text-secondary);
}

.msg-share-card-ref-icon {
  width: 14px;
  height: 14px;
  color: var(--accent);
  flex-shrink: 0;
}

/* Voice Audio Bar */
.msg-voice {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 8px 12px;
  background-color: var(--bg-msg-other);
  border: 1px solid var(--bg-msg-other-border);
  border-radius: 10px;
}

.msg-item.msg-self .msg-voice {
  background-color: var(--bg-msg-self);
  border-color: var(--bg-msg-self-border);
}

.msg-voice audio {
  height: 34px;
  max-width: 240px;
}

.msg-voice-dur {
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-secondary);
  white-space: nowrap;
}

/* Image & Video Media */
.msg-media img {
  display: block;
  max-width: 260px;
  max-height: 260px;
  border-radius: 8px;
  border: 1px solid var(--border);
  cursor: zoom-in;
}

.msg-media video,
.msg-video-player {
  display: block;
  max-width: 280px;
  max-height: 360px;
  border-radius: 8px;
  border: 1px solid var(--border);
  background-color: #000000;
}

.msg-media-missing {
  font-size: var(--text-sm);
  color: var(--text-muted);
  padding: 9px 14px;
  background-color: var(--bg-subtle);
  border: 1px solid var(--border);
  border-radius: 8px;
}

.msg-video-poster {
  position: relative;
  display: inline-block;
  cursor: pointer;
}

.msg-video-overlay {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
  border-radius: 8px;
  background: linear-gradient(rgba(0, 0, 0, 0) 55%, rgba(0, 0, 0, 0.55));
}

.msg-video-play {
  width: 44px;
  height: 44px;
  border-radius: 50%;
  background-color: rgba(20, 22, 26, 0.65);
  color: #ffffff;
  display: flex;
  align-items: center;
  justify-content: center;
}

.msg-video-play svg {
  width: 22px;
  height: 22px;
  margin-left: 2px;
}

.msg-video-dur {
  position: absolute;
  right: 8px;
  bottom: 8px;
  background-color: rgba(20, 22, 26, 0.72);
  color: #ffffff;
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  padding: 2px 7px;
  border-radius: 4px;
}

/* Timestamp & Recalled */
.msg-time {
  display: flex;
  align-items: center;
  gap: 5px;
  font-size: var(--text-sm);
  font-variant-numeric: tabular-nums;
  color: var(--text-muted);
  margin-top: 4px;
}

.msg-recalled-label {
  color: var(--accent);
  font-weight: 500;
}

.msg-time-sep {
  color: var(--border-strong);
}

/* Sharp Image Lightbox */
.lightbox-overlay {
  position: fixed;
  inset: 0;
  z-index: 9999;
  background-color: rgba(10, 12, 16, 0.88);
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  cursor: zoom-out;
  animation: lightboxIn var(--dur-fast) var(--ease-out);
}

@keyframes lightboxIn {
  from { opacity: 0; }
  to { opacity: 1; }
}

.lightbox-img {
  max-width: 92vw;
  max-height: 90vh;
  object-fit: contain;
  border-radius: 6px;
  box-shadow: 0 16px 48px rgba(0, 0, 0, 0.55);
  cursor: zoom-out;
}

.lightbox-close {
  position: absolute;
  top: 20px;
  right: 24px;
  width: 40px;
  height: 40px;
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 50%;
  background-color: rgba(20, 22, 26, 0.72);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color var(--dur-fast) var(--ease-out), border-color var(--dur-fast) var(--ease-out);
}

.lightbox-close svg {
  width: 18px;
  height: 18px;
}

.lightbox-close:hover {
  background-color: rgba(255, 255, 255, 0.16);
  border-color: rgba(255, 255, 255, 0.45);
}

/* Mobile Responsive */
@media (max-width: 768px) {
  .msg-header {
    padding: 11px 14px;
  }

  .msg-header-main {
    gap: 8px;
  }

  .msg-list {
    padding: 12px 12px 72px;
  }

  .msg-item {
    max-width: 88%;
    gap: 8px;
    padding: 2px 2px;
  }

  .msg-avatar {
    width: 30px;
    height: 30px;
  }

  .msg-ref-quote {
    max-width: 240px;
  }

  .msg-media img,
  .msg-media video,
  .msg-video-player {
    max-width: min(240px, 68vw);
  }

  .msg-voice audio {
    max-width: 190px;
  }

  .msg-jump-fab {
    right: 14px;
    bottom: 16px;
    padding: 7px 13px;
  }
}
</style>
