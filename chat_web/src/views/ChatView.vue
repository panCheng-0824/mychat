<script setup lang="ts">
/**
 * 群聊主界面 - 两栏布局中的聊天区
 * 微信风格气泡 + 消息分组 + 流式渲染
 */
import { ref, reactive, computed, onMounted, onUnmounted, nextTick, watch } from 'vue';
import { useRoute, useRouter, onBeforeRouteLeave } from 'vue-router';
import client from '../api/client';
import { useChatStore } from '../stores/chatStore';
import { useSSE } from '../composables/useSSE';
import { useVoiceChat } from '../composables/useVoiceChat';
import type { Message, Group, Agent, ApiResponse } from '../types';
import { avatarGradient, roleHue } from '../utils/avatar';
import StreamMessage from '../components/StreamMessage.vue';
import ChatInput from '../components/ChatInput.vue';
import VoiceToolbar from '../components/VoiceToolbar.vue';
import MentionPanel from '../components/MentionPanel.vue';
import FreeChatStage from '../components/FreeChatStage.vue';
import GroupAvatarGrid from '../components/GroupAvatarGrid.vue';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';
import {
  armLipSyncPlayback,
  cancelLipSyncPlayback,
} from '../composables/lipSyncPlaybackGate';

const store = useChatStore();
const sse = useSSE();
const route = useRoute();
const router = useRouter();
let loadSeq = 0;
/** 群聊卡片单/双击判定：单击=文字，双击=语音orb模式 */
let cardClickTimer: ReturnType<typeof setTimeout> | null = null;
const messagesEl = ref<HTMLElement | null>(null);
const chatInputRef = ref<InstanceType<typeof ChatInput> | null>(null);
const mentionPanelRef = ref<InstanceType<typeof MentionPanel> | null>(null);
/** 首次滚到底完成后再允许触发向上加载，避免初始化时 scrollTop=0 误触发 */
const historyScrollReady = ref(false);

const groups = ref<Group[]>([]);
const activeGroupId = ref('');
const sidebarCollapsed = ref(false);
const loadingMessages = ref(false);
const showMention = ref(false);
const mentionFilter = ref('');
const showEditGroup = ref(false);
const showAddMember = ref(false);
const showMyProfile = ref(false);
const showGroupList = ref(false);
const groupSearch = ref('');
const groupMembersMap = ref<Record<string, Agent[]>>({});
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
/** 与角色的一对一私聊：优先 chat_type，兼容旧数据 topic=自由对话 */
const isFreeChat = computed(() => {
  const g = activeGroup.value;
  if (!g) return false;
  if (g.chat_type === 'private') return true;
  return g.topic === FREE_CHAT_TOPIC;
});

const freeChatAgent = computed<Agent | null>(() => {
  if (!isFreeChat.value) return null;
  const ai = store.agents.filter(a => a.charType !== 'USER');
  return ai.length ? ai[0] : null;
});

const voice = useVoiceChat({
  freeChatAgent,
  onSend: (text) => { void handleSendMessage(text); },
  onFillInput: (text) => { chatInputRef.value?.setText(text); },
});
const {
  asrEnabled: voiceAsrEnabled,
  ttsEnabled: voiceTtsEnabled,
  asrAutoSend: voiceAsrAutoSend,
  isRecording: voiceIsRecording,
  isTranscribing: voiceIsTranscribing,
  isSynthesizing: voiceIsSynthesizing,
  isPlaying: voiceIsPlaying,
  canUseAsr,
  canUseTts,
  startRecording: voiceStartRecording,
  stopRecording: voiceStopRecording,
  toggleRecording: voiceToggleRecording,
  onAgentReplyDone,
  stopPlayback: voiceStopPlayback,
  cleanup: voiceCleanup,
  playServerPcm,
} = voice;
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
const streamingAgentNames = computed(() => [...store.streamingAgents]);

const STAGE_VISIBLE_KEY = 'free_chat_stage_visible';
const showCharacterStage = ref(localStorage.getItem(STAGE_VISIBLE_KEY) !== '0');

function toggleCharacterStage() {
  showCharacterStage.value = !showCharacterStage.value;
  localStorage.setItem(STAGE_VISIBLE_KEY, showCharacterStage.value ? '1' : '0');
}

function hideCharacterStage() {
  if (!showCharacterStage.value) return;
  showCharacterStage.value = false;
  localStorage.setItem(STAGE_VISIBLE_KEY, '0');
}

function onLive2dModelChange(agentId: number, model: string) {
  store.patchAgentLive2dModel(agentId, model);
}

const filteredGroups = computed(() => {
  const q = groupSearch.value.trim().toLowerCase();
  if (!q) return groups.value;
  return groups.value.filter(g =>
    g.name.toLowerCase().includes(q) || g.topic.toLowerCase().includes(q)
  );
});

function sortMembersForAvatar(members: Agent[]): Agent[] {
  const ai = members.filter(m => m.charType !== 'USER');
  const user = members.filter(m => m.charType === 'USER');
  return [...ai, ...user].slice(0, 9);
}

function getGroupAvatarMembers(g: Group): Agent[] {
  if (g.groupId === activeGroupId.value && store.agents.length) {
    return sortMembersForAvatar(store.agents);
  }
  return groupMembersMap.value[g.groupId] || [];
}

async function refreshGroupMembers(groupIds?: string[]) {
  const ids = groupIds ?? groups.value.map(g => g.groupId);
  if (!ids.length) return;
  const entries = await Promise.all(
    ids.map(async (id): Promise<[string, Agent[]]> => {
      try {
        const res = await client.get<ApiResponse<Agent[]>>(`/groups/${id}/members`);
        if (res.data.code === 200 && Array.isArray(res.data.data)) {
          return [id, sortMembersForAvatar(res.data.data.map(normalizeAgent))];
        }
      } catch (e) {
        console.warn('load group members failed', id, e);
      }
      return [id, []];
    })
  );
  const next = { ...groupMembersMap.value };
  for (const [id, members] of entries) next[id] = members;
  groupMembersMap.value = next;
}

function getGroupPreview(g: Group): string {
  if (g.groupId === activeGroupId.value && store.messages.length) {
    const last = store.messages[store.messages.length - 1];
    const prefix = last.senderType === 'USER' ? '' : `${last.senderName}: `;
    return prefix + last.content;
  }
  if (g.chat_type === 'private' || g.topic === FREE_CHAT_TOPIC) {
    const ai = getGroupAvatarMembers(g).filter(m => m.charType !== 'USER');
    if (ai.length === 1) return ai[0].nickname || ai[0].name;
  }
  return g.topic || '暂无消息';
}

function getGroupTime(g: Group): string {
  if (g.groupId === activeGroupId.value && store.messages.length) {
    return formatTime(store.messages[store.messages.length - 1].createdAt);
  }
  return '';
}

function backToList() {
  sse.disconnect();
  activeGroupId.value = '';
  showGroupList.value = false;
  store.setCurrentGroup('');
}

function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value;
}

function goVoiceMode() {
  if (!activeGroupId.value) return;
  router.push(`/voice?groupId=${activeGroupId.value}`);
}

// ============ 初始化 ============
async function refreshGroupList() {
  try {
    const res = await client.get<ApiResponse<Group[]>>('/groups');
    if (res.data.code === 200 && Array.isArray(res.data.data)) groups.value = res.data.data;
  } catch (e) { console.error(e); }
  await refreshGroupMembers();
}

async function initChatView() {
  try {
    await client.post('/bootstrap');
  } catch (e) { console.warn('bootstrap', e); }
  await refreshGroupList();
  const queryGroup = typeof route.query.group === 'string' ? route.query.group : '';
  const remembered = (queryGroup && groups.value.some(g => g.groupId === queryGroup))
    ? queryGroup
    : (store.currentGroupId && groups.value.some(g => g.groupId === store.currentGroupId)
      ? store.currentGroupId
      : groups.value[0]?.groupId);
  if (remembered) await loadGroup(remembered);
}

useModal(showEditGroup, () => { showEditGroup.value = false; });
useModal(showAddMember, () => { showAddMember.value = false; });
useModal(showMyProfile, () => { showMyProfile.value = false; });

onMounted(initChatView);

onBeforeRouteLeave(() => {
  cancelLipSyncPlayback();
  voiceCleanup();
  sse.disconnect();
});

onUnmounted(() => {
  cancelLipSyncPlayback();
  voiceCleanup();
});

function normalizeAgent(a: Agent): Agent {
  const raw = a as unknown as Record<string, unknown>;
  return {
    ...a,
    id: Number(a.id ?? raw.id ?? 0),
    name: a.name || String(raw.name || ''),
    nickname: a.nickname || String(raw.nickname || ''),
    avatar: a.avatar || String(raw.avatar || ''),
    gender: a.gender || String(raw.gender || ''),
    birthDate: a.birthDate || String(raw.birth_date || ''),
    personality: a.personality || String(raw.personality || ''),
    systemPrompt: a.systemPrompt || String(raw.system_prompt || ''),
    charType: (a.charType || raw.char_type || 'AI') as 'AI' | 'USER',
    modelConfigId: a.modelConfigId ?? (raw.model_config_id as number | null) ?? null,
    asrModelConfigId: a.asrModelConfigId ?? (raw.asr_model_config_id as number | null) ?? null,
    ttsModelConfigId: a.ttsModelConfigId ?? (raw.tts_model_config_id as number | null) ?? null,
    ttsSpeaker: a.ttsSpeaker ?? String(raw.tts_speaker || ''),
    live2dModel: a.live2dModel || String(raw.live2d_model || raw.live2dModel || ''),
    avatarEngine: a.avatarEngine || String(raw.avatar_engine || raw.avatarEngine || 'live2d'),
    digitalHumanId: a.digitalHumanId || String(raw.digital_human_id || raw.digitalHumanId || ''),
    liteavatarName: a.liteavatarName || String(raw.liteavatar_name || raw.liteavatarName || ''),
    tags: typeof a.tags === 'string' ? (a.tags as unknown as string).split(/[,，]/).map((t: string) => t.trim()).filter(Boolean) : (a.tags || []),
    hobbies: typeof a.hobbies === 'string' ? (a.hobbies as unknown as string).split(/[,，]/).map((t: string) => t.trim()).filter(Boolean) : (a.hobbies || []),
  };
}

async function loadMyPersonaForGroup(groupId: string) {
  try {
    const res = await client.get(`/groups/${groupId}/my-persona`);
    if (res.data.code === 200 && res.data.data) {
      const d = res.data.data as { personas?: Agent[]; active_agent_id?: number };
      myPersonas.value = (d.personas || []).map(normalizeAgent);
      activePersonaId.value = d.active_agent_id ?? null;
      const active = myPersonas.value.find(p => p.id === activePersonaId.value);
      activePersonaName.value = active ? (active.nickname || active.name) : '';
    }
  } catch (e) { console.error(e); }
}

// ============ 群聊卡片单/双击：单击=文字，双击=语音orb模式 ============
function handleGroupClick(groupId: string) {
  if (cardClickTimer) {
    // 300ms 内第二次点击 → 双击 → 语音模式
    clearTimeout(cardClickTimer);
    cardClickTimer = null;
    router.push(`/voice?groupId=${groupId}`);
  } else {
    // 第一次点击 → 等待 300ms，未连击则走文字模式
    cardClickTimer = setTimeout(() => {
      cardClickTimer = null;
      loadGroup(groupId);
    }, 300);
  }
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
      const members = memRes.data.data.map(normalizeAgent);
      store.setAgents(members);
      groupMembersMap.value = {
        ...groupMembersMap.value,
        [groupId]: sortMembersForAvatar(members),
      };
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
  voiceStopPlayback();
  cancelLipSyncPlayback();
  const clientMessageId = Date.now();
  store.clearFailedRun();
  store.setRunStatus('pending', { userMessage: text });
  try {
    // 1) 先落库用户消息并创建 run_id（一次消息一次执行）
    // avatar_drive：私聊 + 舞台打开 + LiteAvatar → 后端驱动 OAC；否则不 inject
    const agent = freeChatAgent.value;
    const isLiteAvatar = (agent?.avatarEngine || '').toLowerCase() === 'liteavatar';
    const avatarDrive = !!(isFreeChat.value && showCharacterStage.value && isLiteAvatar);
    console.log('[Chat] 发送消息 avatar_drive=', avatarDrive, {
      isFreeChat: isFreeChat.value,
      showCharacterStage: showCharacterStage.value,
      engine: agent?.avatarEngine,
    });

    const res = await client.post(`/groups/${activeGroupId.value}/message`, {
      content: text,
      avatar_drive: avatarDrive,
    });
    const data = (res as any)?.data?.data || (res as any)?.data || {};
    const runId = data.run_id || data.message_id || '';
    const dbId = data.db_id != null ? Number(data.db_id) : clientMessageId;
    const turnIndex = data.turn_index ?? data.round ?? 0;
    const resolvedSender = data.sender_name || senderName;

    // 2) 乐观消息用服务端 id / turn 对齐，避免刷新后重复或删除失效
    store.addMessage({
      id: dbId,
      senderType: 'USER',
      senderName: resolvedSender,
      content: text,
      round: turnIndex,
      createdAt: data.created_at || new Date().toISOString(),
    });
    scrollToBottom();

    // 3) SSE 必须携带 run_id；断线只 recover，不再二次触发 Agent
    if (!runId) {
      console.warn('[Chat] POST /message 未返回 run_id，流式可能无法幂等');
    }
    sse.connect(activeGroupId.value, text, {
      runId,
      k: 10,
      senderName: resolvedSender,
      handlers: {
        // LiteAvatar sync_reply 已负责浏览器播音，done 时勿再请求 TTS，避免叠音
        onAgentDone: ({ content }) => {
          if (avatarDrive) {
            console.log('[Chat] avatar_drive=true，播音由 sync_reply 浏览器路径处理，跳过 done 二次 TTS');
            return;
          }
          onAgentReplyDone(content);
        },
        // 方案一：浏览器播音；defer 时由前端注入口型并对齐
      },
    });
  } catch (e) {
    console.error(e);
    store.setRunStatus('failed', {
      error: '消息发送失败，请重试',
      retryable: true,
      userMessage: text,
    });
  }
}

/** 失败后重试：创建新 run_id，不复用失败 run */
async function handleRetryFailedRun() {
  const text = store.lastFailedUserMessage?.trim();
  if (!text) return;
  store.clearFailedRun();
  await handleSendMessage(text);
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
    groups.value = groups.value.filter(gr => gr.groupId !== g.groupId);
    const { [g.groupId]: _, ...rest } = groupMembersMap.value;
    groupMembersMap.value = rest;
    if (activeGroupId.value === g.groupId) {
      activeGroupId.value = '';
      store.setCurrentGroup('');
      store.setMessages([]);
      store.setAgents([]);
      const next = groups.value[0]?.groupId;
      if (next) await loadGroup(next);
    }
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
    const res = await client.get<ApiResponse<Agent[]>>('/agents', { params: { char_type: 'AI' } });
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
    const res = await client.put(`/groups/${activeGroupId.value}/my-persona`, { agent_id: agentId });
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
    showEditGroup.value = false;
    toast.success('已清空消息');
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
watch(() => store.messages.length, autoScrollToBottom);
watch(() => route.path, (path, prev) => {
  if (path === '/chat' && prev && prev !== '/chat') initChatView();
});
</script>

<template>
  <div class="chat-layout chat-layout--wechat" :class="{ 'chat-layout--has-active': !!activeGroupId }">
    <!-- 左侧会话列表（微信 PC 左栏） -->
    <aside class="group-sidebar" :class="{ 'group-sidebar--collapsed': sidebarCollapsed }">
      <!-- 折叠态：单独的展开按钮 -->
      <button
        v-if="sidebarCollapsed"
        class="sidebar-expand-btn"
        @click="toggleSidebar"
        title="展开会话列表"
      >
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>
        </svg>
      </button>

      <div class="group-sidebar__header">
        <div class="group-sidebar__toolbar">
          <span class="group-sidebar__title">潼潼的聊天屋</span>
          <router-link to="/groups/create" class="group-sidebar__add" title="新建群聊">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="8" x2="12" y2="16"/><line x1="8" y1="12" x2="16" y2="12"/></svg>
          </router-link>
        </div>
        <div class="group-sidebar__search">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
          <input v-model="groupSearch" type="search" placeholder="搜索" class="group-sidebar__search-input" />
        </div>
      </div>
      <div class="group-list" data-lenis-prevent>
        <div
          v-for="g in filteredGroups" :key="g.groupId"
          class="group-item"
          :class="{ 'group-item--active': g.groupId === activeGroupId }"
          @click="handleGroupClick(g.groupId)"
        >
          <GroupAvatarGrid
            :members="getGroupAvatarMembers(g)"
            :fallback-name="g.name"
          />
          <div class="group-item__body">
            <div class="group-item__row">
              <span class="group-item__name">{{ g.name }}</span>
              <span v-if="getGroupTime(g)" class="group-item__time">{{ getGroupTime(g) }}</span>
            </div>
            <div class="group-item__row group-item__row--preview">
              <span class="group-item__preview">{{ getGroupPreview(g) }}</span>
              <span class="group-item__voice-hint" title="双击进入语音对话模式">
                <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                  <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z"/>
                  <path d="M19 10v2a7 7 0 0 1-14 0v-2"/>
                </svg>
                双击语音
              </span>
              <button class="group-item__action" @click.stop="handleDeleteGroup(g)" title="删除群聊">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><polyline points="3 6 5 6 21 6"/><path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/></svg>
              </button>
            </div>
          </div>
        </div>
        <div v-if="groups.length === 0" class="group-list__empty">
          <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>
          <p>暂无群聊</p>
          <router-link to="/groups/create" class="group-list__create-link">创建你的第一个群聊</router-link>
        </div>
        <div v-else-if="filteredGroups.length === 0" class="group-list__empty">
          <p>未找到匹配的群聊</p>
        </div>
      </div>
    </aside>

    <!-- 右侧聊天区 -->
    <div class="chat-main">
      <template v-if="activeGroupId">
        <header class="chat-topbar">
          <button class="chat-topbar__back" @click="backToList" title="返回">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="15 18 9 12 15 6"/></svg>
          </button>
          <h2 class="chat-topbar__title">{{ topbarTitle }}</h2>
          <div class="chat-topbar__actions">
            <!-- 侧栏折叠 -->
            <button
              class="topbar-icon-btn"
              :class="{ 'topbar-icon-btn--active': sidebarCollapsed }"
              @click="toggleSidebar"
              :title="sidebarCollapsed ? '展开会话列表' : '收起会话列表'"
            >
              <svg v-if="sidebarCollapsed" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <path d="M15 3h6v6M9 21H3v-6M21 3l-7 7M3 21l7-7"/>
              </svg>
              <svg v-else width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect x="3" y="3" width="18" height="18" rx="2"/>
                <path d="M10 3v18"/>
              </svg>
            </button>
            <button
              v-if="isFreeChat"
              class="topbar-icon-btn"
              :class="{ 'topbar-icon-btn--active': showCharacterStage }"
              @click="toggleCharacterStage"
              :title="showCharacterStage ? '隐藏角色舞台' : '显示角色舞台'"
            >
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <rect x="3" y="3" width="18" height="18" rx="2"/>
                <path d="M15 3v18"/>
                <circle cx="19" cy="12" r="1.5" fill="currentColor" stroke="none"/>
                <circle cx="19" cy="8" r="1" fill="currentColor" stroke="none"/>
                <circle cx="19" cy="16" r="1" fill="currentColor" stroke="none"/>
              </svg>
            </button>
            <button class="topbar-icon-btn" @click="handleOpenProfile" :title="activePersonaName || '我的角色'">
              <span class="topbar-icon-btn__avatar">
                <img v-if="getActivePersonaAvatar()" :src="getActivePersonaAvatar()" />
                <span v-else :style="{ background: avatarGradient(activePersonaName || '我') }">{{ (activePersonaName || '我').charAt(0) }}</span>
              </span>
            </button>
            <button class="topbar-icon-btn" @click="openEditGroup" title="群聊设置">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/><circle cx="5" cy="12" r="1"/></svg>
            </button>
          </div>
        </header>

      <div class="chat-body-row" :class="{ 'chat-body-row--free': isFreeChat && showCharacterStage }">
      <div class="chat-panel">
      <!-- 消息区 -->
      <main class="chat-messages" ref="messagesEl" data-lenis-prevent @scroll="handleScroll">
        <div class="chat-messages__inner">
        <!-- 历史加载指示器 -->
        <div v-if="store.isLoadingHistory" class="history-loading">加载历史中...</div>
        <div v-else-if="!store.hasMoreHistory && store.messages.length" class="history-end">— 已加载全部消息 —</div>
        <div v-else-if="store.hasMoreHistory && store.messages.length" class="history-tip">↑ 向上滚动加载历史</div>

        <div v-if="loadingMessages" class="loading">
          <span class="loading__spinner"></span> 加载中...
        </div>
        <template v-else>
          <div v-for="(grp, gi) in groupedMessages()" :key="gi" class="msg-group" :class="{ 'msg-group--user': grp.senderType === 'USER' }" :style="grp.senderType === 'AGENT' ? { '--role-h': roleHue(grp.senderName) } : undefined">
            <div v-if="grp.senderType === 'AGENT'" class="msg-group__header">
              <span class="msg-group__avatar" :style="getAgentAvatar(grp.senderName) ? { backgroundImage: `url(${getAgentAvatar(grp.senderName)})`, backgroundSize: 'cover' } : { background: avatarGradient(grp.senderName) }" @dblclick="goVoiceMode" title="双击进入语音对话模式">
                <img v-if="getAgentAvatar(grp.senderName)" :src="getAgentAvatar(grp.senderName)" :alt="grp.senderName" class="msg-group__avatar-img" />
                <span v-else>{{ grp.senderName.charAt(0) }}</span>
              </span>
              <span class="msg-group__name">{{ grp.senderName }}</span>
            </div>
            <div v-else class="msg-group__header msg-group__header--user">
              <span class="msg-group__name">{{ grp.senderName }}</span>
              <span class="msg-group__avatar" :style="getAgentAvatar(grp.senderName) ? { backgroundImage: `url(${getAgentAvatar(grp.senderName)})`, backgroundSize: 'cover' } : { background: avatarGradient(grp.senderName) }" @dblclick="goVoiceMode" title="双击进入语音对话模式">
                <img v-if="getAgentAvatar(grp.senderName)" :src="getAgentAvatar(grp.senderName)" :alt="grp.senderName" class="msg-group__avatar-img" />
                <span v-else>{{ grp.senderName.charAt(0) }}</span>
              </span>
            </div>
            <div v-for="m in grp.msgs" :key="m.id" class="msg-bubble" :class="{ 'msg-bubble--user': grp.senderType === 'USER', 'msg-bubble--agent': grp.senderType === 'AGENT' }">
              <div class="msg-bubble__content">{{ m.content }}</div>
              <div v-if="m.sources?.length" class="msg-bubble__sources">
                <span class="msg-bubble__sources-label">来源</span>
                <a
                  v-for="(s, si) in m.sources"
                  :key="si"
                  class="msg-bubble__source-link"
                  :href="s.url"
                  target="_blank"
                  rel="noopener noreferrer"
                >{{ s.title || s.url }}</a>
              </div>
              <div v-if="m.memoryIds?.length" class="msg-bubble__memory">
                记忆引用 {{ m.memoryIds.length }} 条
              </div>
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
        </div>
      </main>

      <!-- 输入区 -->
      <footer class="chat-footer">
        <div
          v-if="store.runStatus === 'generating' || store.runStatus === 'pending' || store.runStatus === 'failed' || store.enhanceStatus || store.scrapeStatus"
          class="run-status-bar"
          :class="{
            'run-status-bar--generating': store.runStatus === 'generating' || store.runStatus === 'pending' || !!store.enhanceStatus || !!store.scrapeStatus,
            'run-status-bar--failed': store.runStatus === 'failed',
          }"
        >
          <template v-if="store.runStatus === 'generating' || store.runStatus === 'pending'">
            <span class="run-status-bar__dot" />
            <span>{{ store.enhanceStatus || store.scrapeStatus || (store.runStatus === 'pending' ? '消息已提交，正在启动…' : '正在生成回复…') }}</span>
            <span v-if="store.activeRunId" class="run-status-bar__id">{{ store.activeRunId }}</span>
          </template>
          <template v-else-if="store.enhanceStatus">
            <span class="run-status-bar__dot" />
            <span>{{ store.enhanceStatus }}</span>
          </template>
          <template v-else-if="store.scrapeStatus">
            <span class="run-status-bar__dot" />
            <span>{{ store.scrapeStatus }}</span>
            <button type="button" class="run-status-bar__dismiss" @click="store.setScrapeStatus('')">关闭</button>
          </template>
          <template v-else>
            <span class="run-status-bar__msg">{{ store.runError || '生成失败' }}</span>
            <button
              v-if="store.runRetryable && store.lastFailedUserMessage"
              type="button"
              class="run-status-bar__retry"
              @click="handleRetryFailedRun"
            >重试</button>
            <button type="button" class="run-status-bar__dismiss" @click="store.clearFailedRun()">关闭</button>
          </template>
        </div>
        <VoiceToolbar
          v-if="isFreeChat"
          :visible="isFreeChat"
          v-model:asr-enabled="voiceAsrEnabled"
          v-model:tts-enabled="voiceTtsEnabled"
          v-model:asr-auto-send="voiceAsrAutoSend"
          :asr-available="canUseAsr()"
          :tts-available="canUseTts()"
          :is-recording="voiceIsRecording"
          :is-transcribing="voiceIsTranscribing"
          :is-synthesizing="voiceIsSynthesizing"
          :is-playing="voiceIsPlaying"
          @mic-toggle="voiceToggleRecording()"
        />
        <MentionPanel v-if="!isFreeChat" ref="mentionPanelRef" :visible="showMention" :loading="loadingMessages" :filter-text="mentionFilter" @select="handleMentionSelect" @close="showMention = false" />
        <ChatInput ref="chatInputRef" class="chat-input--wechat" :placeholder="inputPlaceholder" :mention-enabled="!isFreeChat" :mention-active="showMention" @send="handleSendMessage" @mention="handleMention" @mention-keydown="handleMentionKeydown" />
      </footer>
      </div>

      <Transition name="stage-slide">
        <FreeChatStage
          v-if="isFreeChat && showCharacterStage"
          :agents="store.agents"
          :group-id="activeGroupId"
          :streaming-names="streamingAgentNames"
          :voice-active="voiceIsPlaying || voiceIsSynthesizing"
          @hide="hideCharacterStage"
          @live2d-model-change="onLive2dModelChange"
        />
      </Transition>

      <button
        v-if="isFreeChat && !showCharacterStage"
        type="button"
        class="stage-reopen-btn"
        title="显示角色舞台"
        @click="toggleCharacterStage"
      >
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <rect x="3" y="3" width="18" height="18" rx="2"/>
          <path d="M15 3v18"/>
        </svg>
        <span>角色舞台</span>
      </button>

      <!-- 关舞台时的语音播报态：音响动画，替代数字人口型 -->
      <div
        v-if="isFreeChat && !showCharacterStage && (voiceIsPlaying || voiceIsSynthesizing)"
        class="voice-speaker-fab"
        :class="{ 'voice-speaker-fab--playing': voiceIsPlaying }"
        :title="voiceIsSynthesizing ? '正在合成语音…' : '正在播放语音'"
      >
        <svg class="voice-speaker-fab__icon" width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/>
          <path d="M15.54 8.46a5 5 0 0 1 0 7.07"/>
          <path v-if="voiceIsPlaying" d="M19.07 4.93a10 10 0 0 1 0 14.14"/>
        </svg>
        <span class="voice-speaker-fab__bars" aria-hidden="true">
          <i /><i /><i />
        </span>
        <span class="voice-speaker-fab__label">{{ voiceIsSynthesizing ? '合成中' : '播放中' }}</span>
      </div>
      </div>
      </template>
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
              <button type="button" class="btn-ghost btn-ghost--danger" @click="handleClearMessages">
                清空消息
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
            <span
              class="persona-pick-item__avatar"
              :style="p.avatar ? { backgroundImage: `url(${p.avatar})`, backgroundSize: 'cover' } : { background: avatarGradient(p.name) }"
            >
              <img v-if="p.avatar" :src="p.avatar" :alt="p.name" class="persona-pick-item__avatar-img" />
              <template v-else>{{ p.name.charAt(0) }}</template>
            </span>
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
/* ===== 双栏布局（内嵌浮层） ===== */
.chat-layout {
  display: flex;
  flex-direction: row;
  flex: 1;
  min-height: 0;
  min-width: 0;
  width: 100%;
  height: 100%;
  align-items: stretch;
  gap: var(--space-3);
  padding: var(--space-3);
  overflow: hidden;
  position: relative;
  background: transparent;
}

.chat-layout--wechat {
  /* 全部跟随全局主题 token，不再硬编码微信浅色 */
  --wx-list-bg: var(--bg-primary);
  --wx-chat-bg: var(--bg-deep);
  --wx-header-bg: var(--bg-secondary);
  --wx-input-bg: var(--bg-surface);
  --wx-bubble-self: var(--accent);
  --wx-bubble-self-text: #fff;
  --wx-bubble-other: var(--bg-elevated);
  --wx-bubble-other-text: var(--text-primary);
  --wx-list-hover: var(--bg-hover);
  --wx-list-active: var(--accent-soft);
  --wx-divider: var(--border);
  --wx-search-bg: var(--bg-surface);
}

/* ---- 左侧会话列表 ---- */
.group-sidebar {
  flex: 0 0 280px;
  width: 280px;
  min-width: 0;
  min-height: 0;
  height: 100%;
  align-self: stretch;
  background: var(--bg-secondary);
  border: 1px solid rgba(var(--border-rgb), 0.38);
  border-radius: var(--radius-lg);
  box-shadow: var(--highlight-top);
  display: flex;
  flex-direction: column;
  overflow: hidden;
  transition: flex 0.25s ease, width 0.25s ease, margin 0.25s ease, opacity 0.25s ease, border 0.25s ease;
}

.group-sidebar--collapsed {
  flex: 0 0 44px;
  width: 44px;
  min-width: 44px;
  border-radius: var(--radius-lg);
  display: flex;
  align-items: center;
  justify-content: center;
}
.group-sidebar--collapsed .group-sidebar__header,
.group-sidebar--collapsed .group-list {
  display: none;
}

.group-sidebar__header {
  flex-shrink: 0;
  padding: 14px 14px 10px;
  border-bottom: 1px solid rgba(var(--border-rgb), 0.28);
}

.group-sidebar__toolbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.group-sidebar__title {
  font-size: 18px;
  font-weight: 600;
  color: var(--text-primary);
}

.group-sidebar__add {
  color: var(--text-secondary);
  display: flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: 6px;
  transition: background 0.15s;
  text-decoration: none;
}

.group-sidebar__add:hover {
  background: var(--wx-list-hover);
  color: var(--text-primary);
}

.group-sidebar__search {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 7px 12px;
  background: var(--wx-search-bg);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  color: var(--text-muted);
}

.group-sidebar__search-input {
  flex: 1;
  border: none;
  background: transparent;
  outline: none;
  font-size: 13px;
  color: var(--text-primary);
  font-family: var(--font-sans);
  min-width: 0;
}

.group-sidebar__search-input::placeholder {
  color: var(--text-muted);
}

.group-list {
  flex: 1 1 0;
  min-height: 0;
  overflow-y: auto;
  overflow-x: hidden;
  overscroll-behavior: contain;
  -webkit-overflow-scrolling: touch;
}

.group-item {
  display: flex;
  align-items: flex-start;
  gap: 12px;
  padding: 11px 12px;
  margin: 0 6px;
  border-radius: var(--radius-md);
  cursor: pointer;
  transition: background 0.12s ease;
  border-bottom: none;
  min-width: 0;
}

.group-item:hover {
  background: var(--wx-list-hover);
}

.group-item--active {
  background: var(--wx-list-active);
  box-shadow: inset 3px 0 0 var(--accent);
}

.group-item__body {
  flex: 1;
  min-width: 0;
  padding-top: 2px;
}

.group-item__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.group-item__row--preview {
  margin-top: 4px;
}

.group-item__name {
  font-size: 15px;
  font-weight: 500;
  color: var(--text-primary);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.group-item__time {
  flex-shrink: 0;
  font-size: 11px;
  color: var(--text-muted);
}

.group-item__preview {
  flex: 1;
  font-size: 13px;
  color: var(--text-muted);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.group-item__action {
  opacity: 0;
  flex-shrink: 0;
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 2px;
  border-radius: 4px;
  display: flex;
  align-items: center;
  transition: opacity 0.15s, color 0.15s;
}

.group-item:hover .group-item__action {
  opacity: 1;
}

.group-item__action:hover {
  color: var(--error);
}

.group-item__voice-hint {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  font-size: 10px;
  color: var(--accent);
  opacity: 0;
  transition: opacity 0.2s;
  white-space: nowrap;
  flex-shrink: 0;
}
.group-item:hover .group-item__voice-hint {
  opacity: 0.65;
}

.group-list__empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding: 48px 16px;
  text-align: center;
  color: var(--text-muted);
  font-size: 13px;
  gap: 8px;
}

.group-list__create-link {
  color: var(--accent);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  margin-top: 4px;
}

.group-list__create-link:hover {
  text-decoration: underline;
}

/* ---- 右侧聊天区 ---- */
.chat-main {
  flex: 1 1 0;
  min-width: 0;
  min-height: 0;
  height: 100%;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  background: var(--wx-chat-bg);
  border: 1px solid rgba(var(--border-rgb), 0.38);
  border-radius: var(--radius-lg);
  box-shadow: var(--shadow-sm), var(--highlight-top);
}

.chat-body-row {
  position: relative;
  flex: 1 1 0;
  min-height: 0;
  display: flex;
  flex-direction: row;
  overflow: hidden;
}

.chat-body-row--free .chat-panel {
  min-width: 0;
}

.chat-panel {
  flex: 1 1 0;
  min-width: 0;
  min-height: 0;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

/* 角色舞台显隐过渡 */
.stage-slide-enter-active,
.stage-slide-leave-active {
  transition: opacity 0.25s ease, transform 0.25s ease, flex-basis 0.25s ease, width 0.25s ease;
  overflow: hidden;
}

.stage-slide-enter-from,
.stage-slide-leave-to {
  opacity: 0;
  transform: translateX(16px);
  flex-basis: 0 !important;
  width: 0 !important;
  min-width: 0 !important;
}

.stage-reopen-btn {
  position: absolute;
  right: 0;
  top: 50%;
  transform: translateY(-50%);
  z-index: 5;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 4px;
  padding: 10px 6px;
  border: 1px solid var(--border-light);
  border-right: none;
  border-radius: 8px 0 0 8px;
  background: var(--bg-surface);
  color: var(--text-secondary);
  font-size: 10px;
  cursor: pointer;
  box-shadow: var(--shadow-md);
  transition: color 0.2s, background 0.2s, padding-right 0.2s;
}

.stage-reopen-btn:hover {
  color: var(--accent);
  background: var(--bg-elevated);
  padding-right: 10px;
}

/* 关舞台时的音响播报态 */
.voice-speaker-fab {
  position: absolute;
  right: 16px;
  bottom: 88px;
  z-index: 6;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 10px 14px;
  border-radius: 999px;
  background: color-mix(in srgb, var(--accent) 14%, var(--bg-elevated));
  border: 1px solid color-mix(in srgb, var(--accent) 35%, var(--border-light));
  color: var(--text-primary);
  box-shadow: var(--shadow-md);
  pointer-events: none;
}
.voice-speaker-fab--playing .voice-speaker-fab__icon {
  color: var(--accent);
}
.voice-speaker-fab__bars {
  display: inline-flex;
  align-items: flex-end;
  gap: 3px;
  height: 14px;
}
.voice-speaker-fab__bars i {
  display: block;
  width: 3px;
  height: 6px;
  border-radius: 1px;
  background: var(--accent);
  animation: speaker-bar 0.9s ease-in-out infinite;
}
.voice-speaker-fab__bars i:nth-child(2) {
  animation-delay: 0.15s;
  height: 12px;
}
.voice-speaker-fab__bars i:nth-child(3) {
  animation-delay: 0.3s;
  height: 8px;
}
.voice-speaker-fab:not(.voice-speaker-fab--playing) .voice-speaker-fab__bars i {
  animation: none;
  opacity: 0.45;
}
.voice-speaker-fab__label {
  font-size: 12px;
  color: var(--text-secondary);
}
@keyframes speaker-bar {
  0%, 100% { transform: scaleY(0.55); }
  50% { transform: scaleY(1); }
}

.chat-topbar {
  height: 52px;
  padding: 0 16px;
  background: rgba(var(--bg-secondary-rgb), 0.85);
  border-bottom: 1px solid rgba(var(--border-rgb), 0.28);
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
  box-shadow: var(--highlight-top);
}

/* 侧栏完全折叠后的展开按钮 */
.sidebar-expand-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 100%;
  height: 100%;
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  transition: color 0.15s, background 0.15s;
  border-radius: var(--radius-lg);
}
.sidebar-expand-btn:hover {
  background: var(--wx-list-hover);
  color: var(--accent);
}

.chat-topbar__back {
  display: none;
  background: none;
  border: none;
  color: var(--text-primary);
  cursor: pointer;
  padding: 6px;
  margin-left: -4px;
  border-radius: 6px;
  flex-shrink: 0;
}

.chat-topbar__back:hover {
  background: var(--wx-list-hover);
}

.chat-topbar__title {
  flex: 1;
  font-size: 16px;
  font-weight: 600;
  color: var(--text-primary);
  margin: 0;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  min-width: 0;
}

.chat-topbar__actions {
  display: flex;
  gap: 4px;
  flex-shrink: 0;
}

.topbar-icon-btn {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  cursor: pointer;
  border-radius: 6px;
  transition: background 0.15s;
}

.topbar-icon-btn:hover {
  background: var(--wx-list-hover);
  color: var(--text-primary);
}

.topbar-icon-btn--active {
  background: var(--accent-soft);
  color: var(--accent);
}

.topbar-icon-btn--active:hover {
  background: var(--accent-soft);
  color: var(--accent);
}

.topbar-icon-btn__avatar {
  width: 28px;
  height: 28px;
  border-radius: 4px;
  overflow: hidden;
  display: flex;
}

.topbar-icon-btn__avatar img,
.topbar-icon-btn__avatar span {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: flex;
  align-items: center;
  justify-content: center;
  font-size: 12px;
  font-weight: 700;
  color: #fff;
}

/* ---- 消息区 ---- */
.chat-messages {
  flex: 1 1 0;
  overflow-y: auto;
  overflow-x: hidden;
  padding: 12px 16px;
  min-height: 0;
  background: var(--wx-chat-bg);
}

.chat-messages__inner {
  width: 100%;
  min-height: 100%;
  display: flex;
  flex-direction: column;
}

.history-loading,
.history-end,
.history-tip {
  text-align: center;
  padding: 10px;
  font-size: 12px;
  color: var(--text-muted);
  user-select: none;
}

.history-loading {
  animation: pulse 1.5s ease-in-out infinite;
}

@keyframes pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.4; }
}

.loading {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  padding: 40px;
  color: var(--text-muted);
}

.loading__spinner {
  width: 20px;
  height: 20px;
  border: 2px solid var(--border);
  border-top-color: var(--accent);
  border-radius: 50%;
  animation: spin 0.7s linear infinite;
}

@keyframes spin {
  to { transform: rotate(360deg); }
}

@keyframes msgIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}

/* ---- 消息分组（微信气泡） ---- */
.msg-group {
  margin-bottom: 16px;
}

.msg-group--user {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
}

.msg-group__header {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  margin-bottom: 4px;
}

.msg-group__header--user {
  flex-direction: row-reverse;
}

.msg-group__avatar {
  width: 36px;
  height: 36px;
  border-radius: var(--radius-md);
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 14px;
  font-weight: 600;
  flex-shrink: 0;
  overflow: hidden;
  box-shadow: var(--shadow-sm);
  cursor: pointer;
  transition: transform 0.2s var(--ease-out), box-shadow 0.2s var(--ease-out);
}
.msg-group__avatar:hover {
  transform: scale(1.12);
  box-shadow: 0 0 0 2px var(--accent), var(--shadow-md);
}

.msg-group:not(.msg-group--user) .msg-group__avatar {
  box-shadow: 0 0 0 2px hsl(var(--role-h, 250) 68% 60% / 0.35), var(--shadow-sm);
}

.msg-group:not(.msg-group--user) .msg-group__name {
  color: hsl(var(--role-h, 250) 70% 64%);
}

.msg-group__avatar-img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}

.msg-group__name {
  font-size: 12px;
  font-weight: 600;
  color: var(--text-muted);
  padding-top: 2px;
}

.msg-bubble {
  display: flex;
  flex-direction: column;
  margin-bottom: 3px;
  max-width: 72%;
  animation: msgIn 0.2s ease both;
}

.msg-bubble--user {
  align-items: flex-end;
  margin-left: auto;
}

.msg-bubble--agent {
  align-items: flex-start;
  margin-left: 44px;
}

.msg-group--user .msg-bubble--user {
  margin-left: auto;
  margin-right: 44px;
}

.msg-bubble__content {
  padding: 10px 14px;
  border-radius: 14px;
  font-size: 14px;
  line-height: 1.55;
  word-break: break-word;
  white-space: pre-wrap;
  position: relative;
}

.msg-bubble--user .msg-bubble__content {
  background: linear-gradient(135deg, var(--accent), var(--accent-secondary));
  color: var(--wx-bubble-self-text);
  border-bottom-right-radius: 4px;
  box-shadow: 0 2px 10px rgba(var(--accent-rgb), 0.25);
}

.msg-bubble--agent .msg-bubble__content {
  background: color-mix(in srgb, hsl(var(--role-h, 250) 70% 58%) 8%, var(--wx-bubble-other));
  color: var(--wx-bubble-other-text);
  border: 1px solid color-mix(in srgb, hsl(var(--role-h, 250) 70% 58%) 20%, var(--border-light));
  border-bottom-left-radius: 4px;
  box-shadow: var(--highlight-top);
}

.msg-bubble__sources {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 6px;
  align-items: center;
}
.msg-bubble__sources-label {
  font-size: 11px;
  opacity: 0.65;
}
.msg-bubble__source-link {
  font-size: 12px;
  color: var(--accent);
  text-decoration: underline;
  max-width: 220px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.msg-bubble__memory {
  margin-top: 4px;
  font-size: 11px;
  opacity: 0.6;
}
.msg-bubble__meta {
  display: flex;
  align-items: center;
  gap: 4px;
  margin-top: 2px;
  padding: 0 2px;
}

.msg-bubble__time {
  font-size: 10px;
  color: var(--text-muted);
  opacity: 0;
  transition: opacity 0.15s;
}

.msg-bubble:hover .msg-bubble__time {
  opacity: 1;
}

.msg-bubble__del {
  opacity: 0;
  background: none;
  border: none;
  color: var(--text-muted);
  cursor: pointer;
  padding: 2px;
  display: flex;
  transition: opacity 0.15s, color 0.15s;
}

.msg-bubble:hover .msg-bubble__del {
  opacity: 1;
}

.msg-bubble__del:hover {
  color: var(--error);
}

/* 流式消息适配微信气泡 */
.chat-layout--wechat :deep(.stream-message) {
  display: flex;
  gap: 8px;
  margin-bottom: 12px;
  max-width: 70%;
}

.chat-layout--wechat :deep(.stream-message__avatar) {
  width: 36px;
  height: 36px;
  border-radius: 4px;
  flex-shrink: 0;
}

.chat-layout--wechat :deep(.stream-message__name) {
  font-size: 12px;
  color: var(--text-muted);
  margin-bottom: 2px;
}

.chat-layout--wechat :deep(.stream-message__content) {
  background: color-mix(in srgb, hsl(var(--role-h, 250) 70% 58%) 8%, var(--bg-elevated));
  color: var(--text-primary);
  padding: 10px 14px;
  border-radius: 14px;
  border-bottom-left-radius: 4px;
  font-size: 14px;
  line-height: 1.55;
  border: 1px solid color-mix(in srgb, hsl(var(--role-h, 250) 70% 58%) 20%, var(--border-light));
  box-shadow: var(--highlight-top);
}

/* ---- 底部输入（微信风格） ---- */
.chat-footer {
  flex-shrink: 0;
  position: relative;
  background: var(--wx-header-bg);
  border-top: 1px solid var(--wx-divider);
}

.run-status-bar {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  font-size: 12px;
  border-bottom: 1px solid var(--border-light, rgba(0,0,0,.06));
}
.run-status-bar--generating {
  color: var(--text-muted, #888);
  background: rgba(0, 0, 0, 0.03);
}
.run-status-bar--failed {
  color: var(--error, #c0392b);
  background: rgba(192, 57, 43, 0.06);
}
.run-status-bar__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent, #07c160);
  animation: run-pulse 1s ease-in-out infinite;
}
@keyframes run-pulse {
  0%, 100% { opacity: 1; }
  50% { opacity: 0.35; }
}
.run-status-bar__id {
  margin-left: auto;
  opacity: 0.5;
  font-family: ui-monospace, monospace;
  font-size: 11px;
}
.run-status-bar__msg {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.run-status-bar__retry,
.run-status-bar__dismiss {
  border: 1px solid var(--border-light, #ddd);
  background: var(--bg-elevated, #fff);
  border-radius: 4px;
  padding: 2px 8px;
  font-size: 12px;
  cursor: pointer;
}
.run-status-bar__retry {
  color: var(--accent, #07c160);
  border-color: currentColor;
}
.run-status-bar__retry:hover {
  background: rgba(7, 193, 96, 0.08);
}

.chat-layout--wechat :deep(.chat-input) {
  padding: 10px 12px;
  background: var(--wx-header-bg);
  border-top: none;
  gap: 8px;
}

.chat-layout--wechat :deep(.chat-input__textarea) {
  background: var(--wx-input-bg);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  padding: 10px 14px;
  font-size: 14px;
  max-height: 120px;
}

.chat-layout--wechat :deep(.chat-input__textarea:focus) {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}

.chat-layout--wechat :deep(.chat-input__send-btn) {
  width: 40px;
  height: 40px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-light);
  background: var(--bg-elevated);
  color: var(--text-muted);
}

.chat-layout--wechat :deep(.chat-input__send-btn--active) {
  background: var(--accent);
  border-color: var(--accent);
  color: #fff;
  box-shadow: 0 0 14px var(--accent-glow);
}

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
  box-shadow: var(--shadow-float), var(--highlight-top);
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
  color: #fff; font-weight: 700; flex-shrink: 0; overflow: hidden;
}
.persona-pick-item__avatar-img { width: 100%; height: 100%; object-fit: cover; }
.persona-pick-item__name { flex: 1; font-size: 14px; font-weight: 600; color: var(--text-primary); }
.persona-pick-item__tag { font-size: 10px; padding: 2px 6px; border-radius: var(--radius-full); background: var(--accent-soft); color: var(--accent); }
.persona-pick-item__check { color: var(--accent); font-weight: 700; }

/* ---- 响应式：仅手机端单栏切换 ---- */
@media (max-width: 768px) {
  .chat-layout {
    flex-direction: column;
    gap: 0;
    padding: 0;
  }

  .group-sidebar {
    border-radius: 0;
    border: none;
    box-shadow: none;
  }

  .chat-main {
    border-radius: 0;
    border: none;
    box-shadow: none;
  }

  .group-sidebar {
    flex: 1 1 0;
    width: 100%;
    height: auto;
    border-right: none;
  }

  .chat-layout--has-active .group-sidebar {
    display: none;
  }

  .chat-main {
    flex: 1 1 0;
    width: 100%;
    height: auto;
  }

  .chat-layout:not(.chat-layout--has-active) .chat-main {
    display: none;
  }

  .chat-topbar__back {
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .chat-topbar__title {
    text-align: center;
  }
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
</style>
