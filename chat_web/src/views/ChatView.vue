<script setup lang="ts">
/**
 * 群聊主界面 - 两栏布局中的聊天区
 * 微信风格气泡 + 消息分组 + 流式渲染
 */
import { ref, reactive, computed, onMounted, nextTick, watch } from 'vue';
import { useRoute, onBeforeRouteLeave } from 'vue-router';
import client from '../api/client';
import { useChatStore } from '../stores/chatStore';
import { useSSE } from '../composables/useSSE';
import type { Message, Group, Agent, ApiResponse } from '../types';
import { avatarGradient } from '../utils/avatar';
import StreamMessage from '../components/StreamMessage.vue';
import ChatInput from '../components/ChatInput.vue';
import MentionPanel from '../components/MentionPanel.vue';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';

const store = useChatStore();
const sse = useSSE();
const route = useRoute();
let loadSeq = 0;
const messagesEl = ref<HTMLElement | null>(null);
const chatInputRef = ref<InstanceType<typeof ChatInput> | null>(null);
const mentionPanelRef = ref<InstanceType<typeof MentionPanel> | null>(null);
/** 首次滚到底完成后再允许触发向上加载，避免初始化时 scrollTop=0 误触发 */
const historyScrollReady = ref(false);

const groups = ref<Group[]>([]);
const activeGroupId = ref('');
const loadingMessages = ref(false);
const showMention = ref(false);
const mentionFilter = ref('');
const showEditGroup = ref(false);
const showAddMember = ref(false);
const showMyProfile = ref(false);
const showGroupList = ref(false);
const myPersonas = ref<Agent[]>([]);
const activePersonaId = ref<number | null>(null);
const activePersonaName = ref('');
const editForm = reactive({ name: '', topic: '', scenario: '', max_parallel_responders: 3, history_message_limit: 10 });
const editAllAgents = ref<Agent[]>([]);
const editSelectedIds = ref<Set<number>>(new Set());
const editMembersLoading = ref(false);
const addMemberCandidates = ref<Agent[]>([]);
const addMemberSelected = ref<Set<number>>(new Set());
const disbandingGroup = ref(false);

const FREE_CHAT_TOPIC = '自由对话';

const activeGroup = computed(() => groups.value.find(g => g.groupId === activeGroupId.value));
/** 与角色的一对一自由对话，无需 @ 指定发言人 */
const isFreeChat = computed(() => activeGroup.value?.topic === FREE_CHAT_TOPIC);
const topbarTitle = computed(() => {
  if (isFreeChat.value) {
    const aiMembers = store.agents.filter(a => a.charType !== 'USER');
    if (aiMembers.length === 1) return aiMembers[0].nickname || aiMembers[0].name;
  }
  return groups.value.find(g => g.groupId === activeGroupId.value)?.name || '';
});
const inputPlaceholder = computed(() =>
  isFreeChat.value ? '输入消息，直接对话...' : '输入消息，@ 选择角色，@all 提及所有人...'
);

// ============ 初始化 ============
async function refreshGroupList() {
  try {
    const res = await client.get<ApiResponse<Group[]>>('/groups');
    if (res.data.code === 200 && Array.isArray(res.data.data)) groups.value = res.data.data;
  } catch (e) { console.error(e); }
}

async function initChatView() {
  try {
    await client.post('/bootstrap', { session_id: sid() });
  } catch (e) { console.warn('bootstrap', e); }
  await refreshGroupList();
  if (store.currentGroupId && groups.value.some(g => g.groupId === store.currentGroupId)) {
    await loadGroup(store.currentGroupId);
  }
}

useModal(showEditGroup, () => { showEditGroup.value = false; });
useModal(showAddMember, () => { showAddMember.value = false; });
useModal(showMyProfile, () => { showMyProfile.value = false; });

onMounted(initChatView);

onBeforeRouteLeave(() => {
  sse.disconnect();
});

function normalizeAgent(a: Agent): Agent {
  return {
    ...a,
    charType: (a.charType || (a as unknown as { char_type?: string }).char_type || 'AI') as 'AI' | 'USER',
    tags: typeof a.tags === 'string' ? (a.tags as unknown as string).split(/[,，]/).map((t: string) => t.trim()).filter(Boolean) : (a.tags || []),
    hobbies: typeof a.hobbies === 'string' ? (a.hobbies as unknown as string).split(/[,，]/).map((t: string) => t.trim()).filter(Boolean) : (a.hobbies || []),
  };
}

async function loadMyPersonaForGroup(groupId: string) {
  try {
    const res = await client.get(`/groups/${groupId}/my-persona`, { params: { session_id: sid() } });
    if (res.data.code === 200 && res.data.data) {
      const d = res.data.data as { personas?: Agent[]; active_agent_id?: number };
      myPersonas.value = (d.personas || []).map(normalizeAgent);
      activePersonaId.value = d.active_agent_id ?? null;
      const active = myPersonas.value.find(p => p.id === activePersonaId.value);
      activePersonaName.value = active ? (active.nickname || active.name) : '';
    }
  } catch (e) { console.error(e); }
}

// ============ 加载群聊 ============
async function loadGroup(groupId: string) {
  if (!groupId) return;
  sse.disconnect();
  const seq = ++loadSeq;
  activeGroupId.value = groupId;
  showGroupList.value = false;
  showMention.value = false;
  const group = groups.value.find(g => g.groupId === groupId);
  store.setCurrentGroup(groupId, group);
  historyScrollReady.value = false;
  loadingMessages.value = true;
  try {
    const [histRes, memRes] = await Promise.all([
      client.get<ApiResponse<Message[]>>(`/groups/${groupId}/history`, { params: { limit: 50 } }),
      client.get<ApiResponse<Agent[]>>(`/groups/${groupId}/members`),
    ]);
    if (seq !== loadSeq) return;
    if (histRes.data.code === 200 && Array.isArray(histRes.data.data)) {
      store.setInitialMessages([...histRes.data.data].reverse());
    }
    if (memRes.data.code === 200 && Array.isArray(memRes.data.data)) {
      store.setAgents(memRes.data.data.map(normalizeAgent));
    }
    // FP11：加载历史总结
    store.loadRoundSummaries(groupId);
    await loadMyPersonaForGroup(groupId);
  } catch (e) { console.error(e); }
  finally {
    if (seq === loadSeq) {
      loadingMessages.value = false;
      scrollToBottom();
      await nextTick();
      historyScrollReady.value = true;
    }
  }
}

// ============ 消息分组 ============
function groupedMessages(): { senderName: string; senderType: string; msgs: Message[] }[] {
  const list = store.messages;
  if (!list.length) return [];
  const groups: any[] = [];
  let cur: any = null;
  for (const m of list) {
    if (!cur || cur.senderName !== m.senderName || cur.senderType !== m.senderType) {
      cur = { senderName: m.senderName, senderType: m.senderType, msgs: [m] };
      groups.push(cur);
    } else {
      cur.msgs.push(m);
    }
  }
  return groups;
}

// ============ 发送消息 ============
async function handleSendMessage(text: string) {
  if (!activeGroupId.value) return;
  const senderName = activePersonaName.value || '我';
  try {
    await client.post(`/groups/${activeGroupId.value}/message`, { content: text, session_id: sid() });
    store.addMessage({ id: Date.now(), senderType: 'USER', senderName, content: text, round: 0, createdAt: new Date().toISOString() });
    scrollToBottom(); sse.connect(activeGroupId.value, text, 10, senderName);
  } catch (e) { console.error(e); }
}

// ============ Mention ============
function handleMention(text: string, cursorPos?: number) {
  if (isFreeChat.value) {
    showMention.value = false;
    return;
  }
  const pos = cursorPos ?? text.length;
  const before = text.substring(0, pos);
  const idx = Math.max(before.lastIndexOf('@'), before.lastIndexOf('＠'));
  if (idx === -1) {
    showMention.value = false;
    return;
  }
  if (idx > 0 && before.charAt(idx - 1) !== ' ' && before.charAt(idx - 1) !== '\n') {
    showMention.value = false;
    return;
  }
  const afterAt = before.substring(idx + 1);
  if (/\s/.test(afterAt)) {
    showMention.value = false;
    return;
  }
  mentionFilter.value = afterAt;
  showMention.value = true;
}
function handleMentionSelect(name: string) { chatInputRef.value?.insertMention(name); showMention.value = false; }
function handleMentionKeydown(e: KeyboardEvent) { mentionPanelRef.value?.onKeydown(e); }

// ============ 群操作 ============
async function handleDeleteMsg(m: Message) {
  try {
    await client.delete(`/groups/${activeGroupId.value}/messages/${m.id}`);
    store.setMessages(store.messages.filter(x => x.id !== m.id));
  } catch (e) { console.error(e); }
}
async function handleDeleteGroup(g: Group) {
  if (!confirm(`删除"${g.name}"？此操作不可撤销。`)) return;
  try {
    await client.delete(`/groups/${g.groupId}`);
    if (activeGroupId.value === g.groupId) { activeGroupId.value = ''; store.setCurrentGroup(''); store.setMessages([]); store.setAgents([]); }
    groups.value = groups.value.filter(gr => gr.groupId !== g.groupId);
  } catch (e) { console.error(e); toast.error('删除群聊失败'); }
}
async function openEditGroup() {
  const g = groups.value.find(gr => gr.groupId === activeGroupId.value);
  if (!g) return;
  editForm.name = g.name;
  editForm.topic = g.topic;
  editForm.scenario = g.scenario || '';
  editForm.max_parallel_responders = (g as any).max_parallel_responders || 3;
  editForm.history_message_limit = (g as any).history_message_limit || 10;
  editSelectedIds.value = new Set(store.agents.map(a => a.id));
  editMembersLoading.value = true;
  showEditGroup.value = true;
  try {
    const res = await client.get<ApiResponse<Agent[]>>('/agents', { params: { session_id: sid(), char_type: 'AI' } });
    if (res.data.code === 200 && Array.isArray(res.data.data)) {
      editAllAgents.value = (res.data.data as unknown as Record<string, unknown>[]).map((a: Record<string, unknown>) => ({
        ...a,
        id: a.id as number,
        name: (a.name as string) || '',
        nickname: (a.nickname as string) || '',
        avatar: (a.avatar as string) || '',
        gender: (a.gender as string) || '',
        personality: (a.personality as string) || '',
        tags: typeof a.tags === 'string' ? (a.tags as string).split(',').filter(Boolean) : (a.tags as string[] || []),
      })) as unknown as Agent[];
    }
  } catch (e) { console.error(e); }
  finally { editMembersLoading.value = false; }
}

async function handleEditGroup() {
  try {
    const res = await client.put(`/groups/${activeGroupId.value}`, editForm);
    if (res.data.code !== 200) return;

    // 成员增删
    const currentIds = new Set(store.agents.map(a => a.id));
    const toAdd = [...editSelectedIds.value].filter(id => !currentIds.has(id));
    const toRemove = [...currentIds].filter(id => !editSelectedIds.value.has(id));

    if (toAdd.length > 0) {
      await client.post(`/groups/${activeGroupId.value}/members`, { agent_ids: toAdd });
    }
    for (const agentId of toRemove) {
      await client.delete(`/groups/${activeGroupId.value}/members/${agentId}`);
    }

    showEditGroup.value = false;
    const r = await client.get<ApiResponse<Group[]>>('/groups');
    if (r.data.code === 200 && Array.isArray(r.data.data)) groups.value = r.data.data;
    if (activeGroupId.value) await loadGroup(activeGroupId.value);
  } catch (e) { console.error(e); }
}

/** 打开添加成员弹窗，候选项为 AI 角色但不在当前群聊中的 */
function openAddMember() {
  addMemberSelected.value = new Set();
  addMemberCandidates.value = editAllAgents.value.filter(a => !editSelectedIds.value.has(a.id));
  showAddMember.value = true;
}

/** 确认添加成员：将选中的角色加入 editSelectedIds */
function confirmAddMembers() {
  editSelectedIds.value = new Set([...editSelectedIds.value, ...addMemberSelected.value]);
  showAddMember.value = false;
}

/** 移除单个成员：从 editSelectedIds 中删除 */
function removeMemberFromGroup(agentId: number) {
  editSelectedIds.value.delete(agentId);
  editSelectedIds.value = new Set(editSelectedIds.value);
}

/** 解散群聊 */
async function handleDisbandGroup() {
  if (!activeGroupId.value) return;
  if (!confirm('确定要解散该群聊吗？此操作不可撤销，所有消息将被清除。')) return;
  disbandingGroup.value = true;
  try {
    await client.delete(`/groups/${activeGroupId.value}`);
    groups.value = groups.value.filter(g => g.groupId !== activeGroupId.value);
    activeGroupId.value = '';
    store.setCurrentGroup('');
    store.setMessages([]);
    store.setAgents([]);
    showEditGroup.value = false;
  } catch (e) { console.error(e); toast.error('解散群聊失败'); }
  finally { disbandingGroup.value = false; }
}

/** 同步群档案到 Redis（智能体基础素材） */
async function handleSyncProfile() {
  if (!activeGroupId.value) return;
  try {
    const res = await client.post(`/groups/${activeGroupId.value}/sync-profile`);
    if (res.data.code === 200) {
      const d = res.data.data as { member_count?: number };
      toast.success(`群档案已同步到智能体（成员数: ${d.member_count ?? '?'}）`);
    }
  } catch (e) { console.error(e); toast.error('同步失败'); }
}
async function handleOpenProfile() {
  if (activeGroupId.value) await loadMyPersonaForGroup(activeGroupId.value);
  showMyProfile.value = true;
}

async function handleSelectPersona(agentId: number) {
  if (!activeGroupId.value) return;
  try {
    const res = await client.put(`/groups/${activeGroupId.value}/my-persona`, { session_id: sid(), agent_id: agentId });
    if (res.data.code === 200) {
      activePersonaId.value = agentId;
      activePersonaName.value = res.data.data?.display_name || '';
      showMyProfile.value = false;
    }
  } catch (e) { console.error(e); toast.error('切换身份失败'); }
}

async function handleClearMessages() {
  if (!activeGroupId.value) return;
  if (!confirm('确定要清除本群聊的全部会话内容吗？此操作不可撤销。')) return;
  try {
    await client.delete(`/groups/${activeGroupId.value}/messages`);
    store.setMessages([]);
  } catch (e) { console.error(e); toast.error('清除失败'); }
}

function scrollToBottom() { nextTick(() => { const el = messagesEl.value; if (el) el.scrollTop = el.scrollHeight; }); }

/** 仅当用户已在底部附近时才自动滚到底（避免用户看历史时被打断） */
function autoScrollToBottom() {
  const el = messagesEl.value;
  if (!el) return;
  const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
  if (distanceFromBottom < 150) {
    nextTick(() => { el.scrollTop = el.scrollHeight; });
  }
}

/** 监听滚动：滑到顶部附近时加载历史消息 */
let _historyTimer: ReturnType<typeof setTimeout> | null = null;
function handleScroll() {
  const el = messagesEl.value;
  if (!el || !historyScrollReady.value || store.isLoadingHistory || !store.hasMoreHistory) return;
  if (el.scrollTop < 80) {
    if (_historyTimer) clearTimeout(_historyTimer);
    _historyTimer = setTimeout(async () => {
      const oldHeight = el.scrollHeight;
      await store.loadHistory();
      // 加载完成后保持滚动位置：新内容在顶部插入，需要补偿高度差
      await nextTick();
      el.scrollTop = el.scrollHeight - oldHeight;
    }, 300);
  }
}
function getAgentAvatar(senderName: string): string | undefined {
  // 先查群成员（AI 角色），再查我的身份角色
  const agent = store.agents.find(a => a.name === senderName || a.nickname === senderName);
  if (agent?.avatar) return agent.avatar;
  const persona = myPersonas.value.find(p => p.name === senderName || p.nickname === senderName);
  return persona?.avatar;
}
/** 获取当前登录用户在本群使用的角色头像 */
function getActivePersonaAvatar(): string | undefined {
  return myPersonas.value.find(p => p.id === activePersonaId.value)?.avatar;
}
function formatTime(iso: string): string {
  try { const d = new Date(iso); if (isNaN(d.getTime())) return ''; return `${d.getHours().toString().padStart(2,'0')}:${d.getMinutes().toString().padStart(2,'0')}`; } catch { return ''; }
}
function sid(): string {
  let id = localStorage.getItem('chat_session_id');
  if (!id) { id = crypto.randomUUID(); localStorage.setItem('chat_session_id', id); }
  return id;
}
watch(() => store.messages.length, autoScrollToBottom);
watch(() => route.path, (path, prev) => {
  if (path === '/chat' && prev && prev !== '/chat') initChatView();
});
</script>

<template>
  <div class="chat-layout">
    <!-- 左侧群列表 -->
    <aside class="group-sidebar" :class="{ 'group-sidebar--open': showGroupList }">
      <div class="group-sidebar__header">
        <span>群聊列表</span>
        <router-link to="/groups/create" class="group-sidebar__add" title="新建群聊">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/></svg>
        </router-link>
      </div>
      <div class="group-list" data-lenis-prevent>
        <div
          v-for="g in groups" :key="g.groupId"
          class="group-item"
          :class="{ 'group-item--active': g.groupId === activeGroupId }"
          @click="loadGroup(g.groupId)"
        >
          <span class="group-item__avatar" :style="{ background: avatarGradient(g.name) }">{{ g.name.charAt(0) }}</span>
          <div class="group-item__info">
            <span class="group-item__name">{{ g.name }}</span>
            <span class="group-item__topic">{{ g.topic }}</span>
          </div>
          <button class="group-item__action" @click.stop="handleDeleteGroup(g)" title="删除群聊">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
          </button>
        </div>
        <div v-if="groups.length === 0" class="group-list__empty">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
          <p>暂无群聊</p>
          <router-link to="/groups/create" class="group-list__create-link">创建你的第一个群聊</router-link>
        </div>
      </div>
    </aside>

    <!-- 右侧聊天区 -->
    <div class="chat-main">
      <!-- 顶部栏 -->
      <header class="chat-topbar" v-if="activeGroupId">
        <button class="chat-topbar__menu-btn" @click="showGroupList = !showGroupList" title="群聊列表">
          <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="18" x2="21" y2="18"/></svg>
        </button>
        <div class="chat-topbar__info">
          <h2>{{ topbarTitle }}</h2>
          <div class="chat-topbar__members">
            <template v-for="a in store.agents.slice(0, 6)" :key="a.id">
              <div class="chat-topbar__member-avatar" :title="a.nickname || a.name">
                <img v-if="a.avatar" :src="a.avatar" :alt="a.name" />
                <span v-else :style="{ background: avatarGradient(a.name) }">{{ a.name.charAt(0) }}</span>
              </div>
            </template>
            <span v-if="store.agents.length > 6" class="chat-topbar__members-more">+{{ store.agents.length - 6 }}</span>
            <span v-if="store.agents.length === 0" class="chat-topbar__members-text">加载中...</span>
          </div>
        </div>
        <div class="chat-topbar__actions">
          <button class="topbar-btn" @click="handleOpenProfile">
            <span class="topbar-btn__persona-avatar">
              <img v-if="getActivePersonaAvatar()" :src="getActivePersonaAvatar()" />
              <span v-else :style="{ background: avatarGradient(activePersonaName || '我') }">{{ (activePersonaName || '我').charAt(0) }}</span>
            </span>
            {{ activePersonaName || '我的角色' }}
          </button>
          <button class="topbar-btn" @click="openEditGroup">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>
            编辑
          </button>
          <button class="topbar-btn topbar-btn--danger" @click="handleClearMessages">
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
            清除
          </button>
        </div>
      </header>

      <!-- 消息区 -->
      <main class="chat-messages" ref="messagesEl" data-lenis-prevent @scroll="handleScroll">
        <!-- 历史加载指示器 -->
        <div v-if="store.isLoadingHistory" class="history-loading">加载历史中...</div>
        <div v-else-if="!store.hasMoreHistory && store.messages.length" class="history-end">— 已加载全部消息 —</div>
        <div v-else-if="store.hasMoreHistory && store.messages.length" class="history-tip">↑ 向上滚动加载历史</div>
        <!-- 移动端群列表遮罩 -->
        <div v-if="showGroupList" class="chat-messages__overlay" @click="showGroupList = false"></div>

        <div v-if="!activeGroupId" class="empty-chat">
          <div class="empty-chat__icon">
            <svg width="56" height="56" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.4"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
          </div>
          <p>选择一个群聊开始对话</p>
        </div>
        <div v-else-if="loadingMessages" class="loading">
          <span class="loading__spinner"></span> 加载中...
        </div>
        <template v-else>
          <div v-for="(grp, gi) in groupedMessages()" :key="gi" class="msg-group" :class="{ 'msg-group--user': grp.senderType === 'USER' }">
            <div v-if="grp.senderType === 'AGENT'" class="msg-group__header">
              <span class="msg-group__avatar" :style="getAgentAvatar(grp.senderName) ? { backgroundImage: `url(${getAgentAvatar(grp.senderName)})`, backgroundSize: 'cover' } : { background: avatarGradient(grp.senderName) }">
                <img v-if="getAgentAvatar(grp.senderName)" :src="getAgentAvatar(grp.senderName)" :alt="grp.senderName" class="msg-group__avatar-img" />
                <span v-else>{{ grp.senderName.charAt(0) }}</span>
              </span>
              <span class="msg-group__name">{{ grp.senderName }}</span>
            </div>
            <div v-else class="msg-group__header msg-group__header--user">
              <span class="msg-group__name">{{ grp.senderName }}</span>
              <span class="msg-group__avatar" :style="getAgentAvatar(grp.senderName) ? { backgroundImage: `url(${getAgentAvatar(grp.senderName)})`, backgroundSize: 'cover' } : { background: avatarGradient(grp.senderName) }">
                <img v-if="getAgentAvatar(grp.senderName)" :src="getAgentAvatar(grp.senderName)" :alt="grp.senderName" class="msg-group__avatar-img" />
                <span v-else>{{ grp.senderName.charAt(0) }}</span>
              </span>
            </div>
            <div v-for="m in grp.msgs" :key="m.id" class="msg-bubble" :class="{ 'msg-bubble--user': grp.senderType === 'USER', 'msg-bubble--agent': grp.senderType === 'AGENT' }">
              <div class="msg-bubble__content">{{ m.content }}</div>
              <div class="msg-bubble__meta">
                <span class="msg-bubble__time">{{ formatTime(m.createdAt) }}</span>
                <button class="msg-bubble__del" @click="handleDeleteMsg(m)" title="删除">
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
                </button>
              </div>
            </div>
          </div>
          <StreamMessage v-for="a in store.streamingAgents" :key="'s-'+a" :agent-name="a" :agent-avatar="getAgentAvatar(a)" />
        </template>
      </main>

      <!-- 输入区 -->
      <footer class="chat-footer" v-if="activeGroupId">
        <MentionPanel v-if="!isFreeChat" ref="mentionPanelRef" :visible="showMention" :loading="loadingMessages" :filter-text="mentionFilter" @select="handleMentionSelect" @close="showMention = false" />
        <ChatInput ref="chatInputRef" :placeholder="inputPlaceholder" :mention-enabled="!isFreeChat" :mention-active="showMention" @send="handleSendMessage" @mention="handleMention" @mention-keydown="handleMentionKeydown" />
      </footer>
    </div>

    <!-- 编辑群弹窗 -->
    <Teleport to="body">
    <div v-if="showEditGroup" class="modal-overlay" data-lenis-prevent @click.self="showEditGroup = false">
      <div class="modal modal--edit-group">
        <div class="modal__header">
          <h2>编辑群聊</h2>
          <button class="modal__close" @click="showEditGroup = false">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </div>
        <form @submit.prevent="handleEditGroup">
          <!-- 群聊信息 -->
          <div class="edit-section">
            <div class="edit-section__title">群聊信息</div>
            <div class="form-field"><label>名称</label><input v-model="editForm.name" required class="form-input" /></div>
            <div class="form-field"><label>主题</label><input v-model="editForm.topic" required class="form-input" /></div>
            <div class="form-field"><label>场景</label><textarea v-model="editForm.scenario" rows="3" class="form-input" placeholder="描述讨论场景与氛围…" /></div>
          </div>

          <!-- 讨论策略 -->
          <div class="edit-section">
            <div class="edit-section__title">讨论策略</div>
            <div class="form-field form-field--slider">
              <div class="form-field__head">
                <label>最大并行回复数</label>
                <span class="form-field__val">{{ editForm.max_parallel_responders }}</span>
              </div>
              <input type="range" v-model.number="editForm.max_parallel_responders" min="1" max="10" class="slider" />
              <p class="field-hint">同一轮次最多允许多少个 AI 同时回复（建议 2-4）</p>
            </div>
            <div class="form-field form-field--slider">
              <div class="form-field__head">
                <label>历史消息上限</label>
                <span class="form-field__val">{{ editForm.history_message_limit }}</span>
              </div>
              <input type="range" v-model.number="editForm.history_message_limit" min="1" max="50" class="slider" />
              <p class="field-hint">AI 做发言判断时能看到多少条最近消息（建议 10-20）</p>
            </div>
          </div>

          <!-- 群成员 -->
          <div class="edit-section">
            <div class="edit-section__head">
              <div class="edit-section__title">群成员</div>
              <button type="button" class="btn-ghost btn-sm" @click="openAddMember">+ 添加成员</button>
            </div>
            <div v-if="editMembersLoading" class="edit-members-loading">加载角色列表...</div>
            <div v-else class="edit-members-chips">
              <div
                v-for="a in editAllAgents.filter(x => editSelectedIds.has(x.id))"
                :key="a.id"
                class="member-chip"
              >
                <div class="member-chip__avatar">
                  <img v-if="a.avatar" :src="a.avatar" :alt="a.name" />
                  <span v-else :style="{ background: avatarGradient(a.name) }">{{ a.name.charAt(0) }}</span>
                </div>
                <span class="member-chip__name">{{ a.nickname || a.name }}</span>
                <button type="button" class="member-chip__remove" @click="removeMemberFromGroup(a.id)" title="移出群聊">
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
                </button>
              </div>
              <div v-if="editSelectedIds.size === 0" class="edit-members-empty">暂无成员</div>
            </div>
          </div>

          <!-- 操作按钮 -->
          <div class="modal-actions modal-actions--split">
            <div class="modal-actions__left">
              <button type="button" class="btn-ghost btn-ghost--danger" :disabled="disbandingGroup" @click="handleDisbandGroup">
                解散群聊
              </button>
              <button type="button" class="btn-ghost" @click="handleSyncProfile" title="将群信息和成员同步到智能体">
                同步到智能体
              </button>
            </div>
            <div class="modal-actions__right">
              <button type="button" class="btn-ghost" @click="showEditGroup = false">取消</button>
              <button type="submit" class="btn-primary">保存</button>
            </div>
          </div>
        </form>
      </div>
    </div>
    </Teleport>

    <!-- 添加成员子弹窗 -->
    <Teleport to="body">
    <div v-if="showAddMember" class="modal-overlay" data-lenis-prevent @click.self="showAddMember = false">
      <div class="modal modal--add-member">
        <div class="modal__header">
          <h3>添加成员</h3>
          <button class="modal__close" @click="showAddMember = false">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </div>
        <div v-if="addMemberCandidates.length === 0" class="add-member-empty">暂无可添加的角色</div>
        <div v-else class="add-member-list">
          <button
            v-for="a in addMemberCandidates"
            :key="a.id"
            type="button"
            class="add-member-item"
            :class="{ 'add-member-item--selected': addMemberSelected.has(a.id) }"
            @click="addMemberSelected.has(a.id) ? addMemberSelected.delete(a.id) : addMemberSelected.add(a.id); addMemberSelected = new Set(addMemberSelected)"
          >
            <div class="add-member-item__check">
              <svg v-if="addMemberSelected.has(a.id)" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"><polyline points="20 6 9 17 4 12"/></svg>
              <div v-else class="add-member-item__radio" />
            </div>
            <div class="member-chip__avatar">
              <img v-if="a.avatar" :src="a.avatar" :alt="a.name" />
              <span v-else :style="{ background: avatarGradient(a.name) }">{{ a.name.charAt(0) }}</span>
            </div>
            <span class="add-member-item__name">{{ a.nickname || a.name }}</span>
          </button>
        </div>
        <div class="modal-actions">
          <button type="button" class="btn-ghost" @click="showAddMember = false">取消</button>
          <button type="button" class="btn-primary" :disabled="addMemberSelected.size === 0" @click="confirmAddMembers">添加 ({{ addMemberSelected.size }})</button>
        </div>
      </div>
    </div>
    </Teleport>

    <!-- 我的角色选择弹窗 -->
    <Teleport to="body">
    <div v-if="showMyProfile" class="modal-overlay" data-lenis-prevent @click.self="showMyProfile = false">
      <div class="modal">
        <div class="modal__header">
          <h2>选择本群身份</h2>
          <button class="modal__close" @click="showMyProfile = false">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg>
          </button>
        </div>
        <p class="form-hint">从「我的角色」列表中选择你在本群使用的身份，无需 @ 自己</p>
        <div v-if="!myPersonas.length" class="persona-empty">
          <p>还没有用户身份</p>
          <router-link to="/my" class="link-btn" @click="showMyProfile=false">去创建</router-link>
        </div>
        <div v-else class="persona-pick-list">
          <button
            v-for="p in myPersonas" :key="p.id"
            type="button"
            class="persona-pick-item"
            :class="{ 'persona-pick-item--active': p.id === activePersonaId }"
            @click="handleSelectPersona(p.id)"
          >
            <span class="persona-pick-item__avatar" :style="{ background: avatarGradient(p.name) }">{{ p.name.charAt(0) }}</span>
            <span class="persona-pick-item__name">{{ p.nickname || p.name }}</span>
            <span v-if="p.isDefault" class="persona-pick-item__tag">默认</span>
            <span v-if="p.id === activePersonaId" class="persona-pick-item__check">✓</span>
          </button>
        </div>
      </div>
    </div>
    </Teleport>
  </div>
</template>

<style scoped>
.chat-layout { display: flex; flex: 1; min-height: 0; position: relative; }

/* ---- 群列表侧栏 ---- */
.group-sidebar {
  width: 260px; flex-shrink: 0;
  background: var(--bg-primary);
  border-right: 1px solid var(--border);
  display: flex; flex-direction: column;
  overflow: hidden;
}
.group-sidebar__header {
  padding: 18px 16px 12px;
  display: flex; align-items: center; justify-content: space-between;
  font-size: 12px; font-weight: 600;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.06em;
}
.group-sidebar__add {
  color: var(--text-muted);
  display: flex; align-items: center; justify-content: center;
  width: 28px; height: 28px;
  border-radius: var(--radius-sm);
  transition: all 0.15s ease;
  text-decoration: none;
}
.group-sidebar__add:hover {
  background: var(--glass);
  color: var(--accent);
}

.group-list { flex: 1; overflow-y: auto; padding: 0 8px 8px; }
.group-item {
  display: flex; align-items: center; gap: 10px;
  padding: 10px 12px; border-radius: var(--radius-sm);
  cursor: pointer;
  transition: background 0.12s ease;
  position: relative;
}
.group-item:hover { background: var(--glass); }
.group-item--active { background: var(--accent-soft); }
.group-item__avatar {
  width: 38px; height: 38px; border-radius: var(--radius-full);
  display: flex; align-items: center; justify-content: center;
  color: #fff; font-size: 16px; font-weight: 700; flex-shrink: 0;
  box-shadow: 0 2px 8px rgba(0,0,0,0.2);
}
.group-item__info { flex: 1; min-width: 0; }
.group-item__name {
  display: block; font-size: 14px; font-weight: 600;
  color: var(--text-primary);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.group-item__topic {
  display: block; font-size: 12px; color: var(--text-muted);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
  margin-top: 1px;
}
.group-item__action {
  opacity: 0; background: none; border: none;
  color: var(--text-muted); cursor: pointer;
  padding: 4px; border-radius: var(--radius-xs);
  transition: all 0.15s ease;
  display: flex; align-items: center; justify-content: center;
}
.group-item:hover .group-item__action { opacity: 1; }
.group-item__action:hover { color: var(--error); background: rgba(var(--error-rgb), 0.1); }

.group-list__empty {
  display: flex; flex-direction: column; align-items: center;
  padding: 40px 16px; text-align: center;
  color: var(--text-muted); font-size: 13px; gap: 8px;
}
.group-list__create-link {
  color: var(--accent); font-size: 12px; font-weight: 500;
  text-decoration: none; margin-top: 4px;
}
.group-list__create-link:hover { text-decoration: underline; }

/* ---- 聊天主区 ---- */
.chat-main { flex: 1; display: flex; flex-direction: column; min-width: 0; min-height: 0; overflow: hidden; }

.chat-topbar {
  padding: 14px 20px;
  background: var(--bg-secondary);
  border-bottom: 1px solid var(--border);
  display: flex; align-items: center; gap: 14px;
  flex-shrink: 0;
}
.chat-topbar__menu-btn {
  display: none; background: none; border: none;
  color: var(--text-secondary); cursor: pointer;
  padding: 6px; border-radius: var(--radius-sm);
  transition: all 0.15s ease;
}
.chat-topbar__menu-btn:hover { background: var(--glass); color: var(--text-primary); }
.chat-topbar__info { flex: 1; min-width: 0; }
.chat-topbar__info h2 {
  font-size: 16px; font-weight: 700;
  color: var(--text-primary);
  white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}
.chat-topbar__members {
  display: flex; align-items: center; gap: 0;
}
.chat-topbar__member-avatar {
  width: 26px; height: 26px; border-radius: 50%; overflow: hidden; flex-shrink: 0;
  border: 2px solid var(--bg-surface); margin-left: -8px; transition: transform 0.15s;
  display: flex; align-items: center; justify-content: center;
}
.chat-topbar__member-avatar:first-child { margin-left: 0; }
.chat-topbar__member-avatar:hover { transform: translateY(-2px); z-index: 1; }
.chat-topbar__member-avatar img { width: 100%; height: 100%; object-fit: cover; }
.chat-topbar__member-avatar span {
  width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;
  font-size: 10px; font-weight: 700; color: #fff;
}
.chat-topbar__members-more { font-size: 11px; color: var(--text-muted); margin-left: 4px; white-space: nowrap; }
.chat-topbar__members-text { font-size: 12px; color: var(--text-muted); }
.chat-topbar__actions { display: flex; gap: 8px; flex-shrink: 0; }
.topbar-btn {
  display: inline-flex; align-items: center; gap: 6px;
  padding: 6px 14px; border-radius: var(--radius-sm);
  border: 1px solid var(--border-light); background: transparent;
  color: var(--text-secondary); font-family: var(--font-sans);
  font-size: 12px; font-weight: 500; cursor: pointer;
  transition: all 0.15s ease;
}
.topbar-btn:hover { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }

/* ---- 消息区 ---- */
.chat-messages { flex: 1 1 0; overflow-y: auto; padding: 20px; min-height: 0; }
.chat-messages__overlay {
  display: none; position: absolute; inset: 0;
  background: rgba(0,0,0,0.3); z-index: 10;
}
.history-loading, .history-end, .history-tip {
  text-align: center; padding: 12px; font-size: 12px; color: var(--text-muted);
  user-select: none;
}
.history-loading { animation: pulse 1.5s ease-in-out infinite; }
@keyframes pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
.empty-chat {
  display: flex; flex-direction: column; align-items: center;
  justify-content: center; height: 100%; gap: 12px;
  color: var(--text-muted);
}
.empty-chat__icon { opacity: 0.5; }
.loading {
  display: flex; align-items: center; justify-content: center;
  gap: 10px; padding: 40px; color: var(--text-muted);
}
.loading__spinner {
  width: 20px; height: 20px;
  border: 2px solid var(--border);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

/* ---- 消息分组 ---- */
.msg-group { margin-bottom: 18px; }
.msg-group--user { display: flex; flex-direction: column; align-items: flex-end; }
.msg-group__header { display: flex; align-items: center; gap: 8px; margin-bottom: 6px; }
.msg-group__avatar {
  width: 30px; height: 30px; border-radius: var(--radius-full);
  display: flex; align-items: center; justify-content: center;
  color: #fff; font-size: 13px; font-weight: 700; flex-shrink: 0;
  box-shadow: 0 2px 6px rgba(0,0,0,0.25); overflow: hidden;
}
.msg-group__avatar-img { width: 100%; height: 100%; object-fit: cover; border-radius: 50%; }
.msg-group__name { font-size: 12px; font-weight: 600; color: var(--text-secondary); }

/* ---- 消息气泡 ---- */
.msg-bubble {
  display: flex; flex-direction: column;
  margin-bottom: 3px; max-width: 78%;
  animation: msgIn 0.25s var(--ease-spring) both;
}
.msg-bubble--user { align-items: flex-end; margin-left: auto; }
.msg-bubble--agent { align-items: flex-start; }
.msg-bubble__content {
  padding: 10px 16px; border-radius: 16px;
  font-size: 14px; line-height: 1.6;
  word-break: break-word; white-space: pre-wrap;
  letter-spacing: 0.01em;
}
.msg-bubble--user .msg-bubble__content {
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  color: #fff;
  border-bottom-right-radius: 4px;
  box-shadow: 0 2px 10px rgba(var(--accent-rgb), 0.3);
}
.msg-bubble--agent .msg-bubble__content {
  background: var(--bg-elevated);
  color: var(--text-primary);
  border: 1px solid var(--border-light);
  border-left: 3px solid var(--accent);
  border-bottom-left-radius: 4px;
}
.msg-bubble__meta {
  display: flex; align-items: center; gap: 4px;
  margin-top: 3px; padding: 0 4px;
}
.msg-bubble__time {
  font-size: 10px; color: var(--text-muted);
  opacity: 0; transition: opacity 0.15s ease;
}
.msg-bubble:hover .msg-bubble__time { opacity: 1; }
.msg-bubble__del {
  opacity: 0; background: none; border: none;
  color: var(--text-muted); cursor: pointer;
  padding: 2px; border-radius: var(--radius-xs);
  transition: all 0.15s ease;
  display: flex; align-items: center;
}
.msg-bubble:hover .msg-bubble__del { opacity: 1; }
.msg-bubble__del:hover { color: var(--error); background: rgba(var(--error-rgb), 0.1); }

/* ---- 底部输入 ---- */
.chat-footer { flex-shrink: 0; position: relative; }

/* ---- 弹窗 ---- */
.modal-overlay {
  position: fixed; inset: 0;
  background: rgba(0,0,0,0.55);
  backdrop-filter: blur(6px);
  -webkit-backdrop-filter: blur(6px);
  display: flex; align-items: center; justify-content: center;
  z-index: 1000;
  animation: overlayIn 0.2s ease;
}
.modal {
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: 16px;
  padding: 28px; width: 420px; max-width: 90vw;
  max-height: 90vh; overflow-y: auto;
  box-shadow: var(--shadow-lg);
  animation: modalIn 0.25s var(--ease-spring);
}
.modal__header {
  display: flex; align-items: center; justify-content: space-between;
  margin-bottom: 20px;
}
.modal__header h2 { font-size: 18px; font-weight: 700; }
.modal__close {
  background: none; border: none; color: var(--text-muted);
  cursor: pointer; padding: 4px; border-radius: var(--radius-xs);
  transition: all 0.15s ease;
  display: flex;
}
.modal__close:hover { color: var(--text-primary); background: var(--glass); }
.form-field { margin-bottom: 16px; }
.form-field label {
  display: block; font-size: 13px; font-weight: 600;
  color: var(--text-secondary); margin-bottom: 6px;
}
.form-input {
  width: 100%; padding: 10px 14px;
  background: var(--bg-elevated);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  color: var(--text-primary);
  font-family: var(--font-sans);
  font-size: 14px;
  outline: none;
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
  resize: vertical;
}
.form-input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); }
.form-hint { color: var(--text-muted); font-size: 13px; margin-bottom: 18px; }
.modal-actions { display: flex; gap: 10px; justify-content: flex-end; margin-top: 20px; }
.btn-cancel {
  padding: 8px 18px; border-radius: var(--radius-sm);
  border: 1px solid var(--border-light); background: transparent;
  color: var(--text-secondary); font-family: var(--font-sans);
  font-size: 14px; cursor: pointer;
  transition: all 0.15s ease;
}
.btn-cancel:hover { border-color: var(--text-muted); color: var(--text-primary); }
.btn-primary {
  padding: 8px 18px; border-radius: var(--radius-sm);
  border: none; background: var(--accent); color: #fff;
  font-family: var(--font-sans); font-size: 14px; font-weight: 600;
  cursor: pointer;
  transition: all 0.2s var(--ease-out);
  box-shadow: 0 0 14px var(--accent-glow);
}
.btn-primary:hover:not(:disabled) {
  transform: translateY(-1px);
  box-shadow: 0 0 20px var(--accent-glow), 0 4px 14px rgba(var(--accent-rgb), 0.3);
}
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; transform: none; box-shadow: none; }

.btn-ghost { padding: 6px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; color: var(--text-primary); font-size: 13px; cursor: pointer; transition: all 0.2s; }
.btn-ghost:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); }
.btn-ghost:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); }
.btn-sm { padding: 4px 10px; font-size: 12px; }

.persona-empty { text-align: center; padding: 24px; color: var(--text-muted); }
.link-btn { color: var(--accent); font-size: 14px; text-decoration: none; }
.persona-pick-list { display: flex; flex-direction: column; gap: 8px; max-height: 320px; overflow-y: auto; }
.persona-pick-item {
  display: flex; align-items: center; gap: 12px; width: 100%;
  padding: 12px 14px; border: 1px solid var(--border-light);
  border-radius: var(--radius-md); background: var(--bg-elevated);
  cursor: pointer; text-align: left; font-family: var(--font-sans);
  transition: all 0.15s ease;
}
.persona-pick-item:hover { border-color: var(--accent); }
.persona-pick-item--active { border-color: var(--accent); background: var(--accent-soft); }
.persona-pick-item__avatar {
  width: 36px; height: 36px; border-radius: var(--radius-full);
  display: flex; align-items: center; justify-content: center;
  color: #fff; font-weight: 700; flex-shrink: 0;
}
.persona-pick-item__name { flex: 1; font-size: 14px; font-weight: 600; color: var(--text-primary); }
.persona-pick-item__tag { font-size: 10px; padding: 2px 6px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); }
.persona-pick-item__check { color: var(--accent); font-weight: 700; }
.msg-group__header--user { flex-direction: row-reverse; }

/* ---- 响应式 ---- */
@media (max-width: 768px) {
  .group-sidebar {
    position: fixed; top: 0; left: 0; bottom: 0;
    z-index: 60; width: 280px;
    transform: translateX(-100%);
    transition: transform 0.25s var(--ease-out);
    box-shadow: var(--shadow-lg);
  }
  .group-sidebar--open { transform: translateX(0); }
  .chat-topbar__menu-btn { display: flex; }
  .chat-messages__overlay { display: block; }
  .topbar-btn span { display: none; }
  .topbar-btn { padding: 8px; }
}


/* ---- 编辑弹窗分区 ---- */
.edit-section {
  margin-bottom: 20px;
  padding-bottom: 20px;
  border-bottom: 1px solid var(--border-light);
}
.edit-section:last-of-type { border-bottom: none; margin-bottom: 0; padding-bottom: 0; }
.edit-section__title { font-size: 14px; font-weight: 700; color: var(--text-primary); margin-bottom: 12px; }
.edit-section__head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 12px; }
.edit-section__head .edit-section__title { margin-bottom: 0; }
.edit-members-loading { padding: 12px; text-align: center; color: var(--text-muted); font-size: 13px; }
.edit-members-empty { text-align: center; padding: 16px; color: var(--text-muted); font-size: 13px; }
.edit-members-chips { display: flex; flex-wrap: wrap; gap: 8px; }

/* ---- 成员卡片 ---- */
.member-chip {
  display: inline-flex; align-items: center; gap: 6px;
  background: var(--bg-elevated); border: 1px solid var(--border-light);
  border-radius: 20px; padding: 4px 6px 4px 4px;
  font-size: 13px; color: var(--text-primary);
  transition: border-color 0.15s, box-shadow 0.15s;
}
.member-chip:hover { border-color: var(--border); box-shadow: var(--shadow-sm); }
.member-chip__avatar { width: 28px; height: 28px; border-radius: 50%; overflow: hidden; flex-shrink: 0; }
.member-chip__avatar img,
.member-chip__avatar span { width: 100%; height: 100%; display: flex; align-items: center; justify-content: center; object-fit: cover; }
.member-chip__avatar span { font-size: 11px; font-weight: 700; color: #fff; }
.member-chip__name { max-width: 80px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.member-chip__remove {
  width: 18px; height: 18px; border: none; border-radius: 50%;
  background: transparent; color: var(--text-muted); cursor: pointer;
  display: flex; align-items: center; justify-content: center;
  transition: background 0.15s, color 0.15s;
}
.member-chip__remove:hover { background: rgba(var(--error-rgb), 0.12); color: var(--error); }

/* ---- 添加成员弹窗 ---- */
.modal--edit-group { width: 560px; max-width: 94vw; }
.modal--add-member { width: 400px; max-width: 90vw; }
.add-member-empty { text-align: center; padding: 24px; color: var(--text-muted); font-size: 14px; }
.add-member-list { display: flex; flex-direction: column; gap: 4px; max-height: 320px; overflow-y: auto; margin-top: 4px; }
.add-member-item {
  display: flex; align-items: center; gap: 10px; width: 100%;
  padding: 8px 10px; border: 1px solid transparent; border-radius: var(--radius-md);
  background: transparent; cursor: pointer; font-size: 14px; color: var(--text-primary);
  transition: background 0.15s, border-color 0.15s;
}
.add-member-item:hover { background: var(--bg-elevated); }
.add-member-item--selected { border-color: var(--accent); background: rgba(124,92,252,0.06); }
.add-member-item__check {
  width: 20px; height: 20px; display: flex; align-items: center; justify-content: center;
  border-radius: 50%; border: 2px solid var(--border); flex-shrink: 0;
}
.add-member-item--selected .add-member-item__check { border-color: var(--accent); background: var(--accent); color: #fff; }
.add-member-item__radio { width: 10px; height: 10px; border-radius: 50%; background: var(--border-light); }
.add-member-item__name { flex: 1; text-align: left; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }

/* ---- 滑块配置 ---- */
.form-field--slider { margin-bottom: 10px; }
.form-field__head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 4px; }
.form-field__head label { margin-bottom: 0; }
.form-field__val { font-size: 14px; font-weight: 700; color: var(--accent); min-width: 28px; text-align: right; }
.slider {
  -webkit-appearance: none; appearance: none; width: 100%; height: 6px;
  border-radius: 3px; background: var(--border); outline: none; cursor: pointer;
}
.slider::-webkit-slider-thumb {
  -webkit-appearance: none; appearance: none;
  width: 18px; height: 18px; border-radius: 50%;
  background: var(--accent); cursor: pointer;
  box-shadow: 0 1px 4px rgba(0,0,0,0.15);
  transition: transform 0.15s;
}
.slider::-webkit-slider-thumb:hover { transform: scale(1.15); }

/* ---- 操作栏 ---- */
.modal-actions--split { justify-content: space-between; align-items: center; }
.modal-actions__left { display: flex; gap: 8px; }
.modal-actions__right { display: flex; gap: 10px; }

/* ---- 我的角色头像 ---- */
.topbar-btn__persona-avatar {
  display: inline-flex; align-items: center; justify-content: center;
  width: 22px; height: 22px; border-radius: 50%; overflow: hidden;
  vertical-align: middle; margin-right: 4px;
  border: 1.5px solid var(--border-light); flex-shrink: 0;
}
.topbar-btn__persona-avatar img {
  width: 100%; height: 100%; object-fit: cover; display: block;
}
.topbar-btn__persona-avatar span {
  width: 100%; height: 100%; display: flex; align-items: center; justify-content: center;
  font-size: 10px; font-weight: 700; color: #fff;
}
</style>
