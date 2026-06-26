/**
 * 全局群聊状态管理 (Pinia Store) —— 架构修正版
 * 维护当前群聊的会话信息、消息列表、角色列表、流式渲染状态和断点续流数据。
 */
import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import type { Agent, Group, Message, ApiResponse } from '../types';

/** FP11：轮次总结（L1 笔记，按角色拆分） */
export interface RoundSummary {
  round: number;
  agent_name?: string;
  summary: string;
  key_points: string[];
  open_questions: string[];
  contributors: string[];
}

/** 从 localStorage 恢复 sessionId */
function loadSessionId(): string {
  const saved = localStorage.getItem('chat_session_id');
  return saved || 'sid_' + Math.random().toString(36).substring(2, 10);
}

export const useChatStore = defineStore('chat', () => {
  // ============================================================
  // 基础状态
  // ============================================================

  const currentGroupId = ref<string>('');
  const currentGroup = ref<Group | null>(null);
  const messages = ref<Message[]>([]);
  /** FP17：沉默语料消息（角色不发言时的提示） */
  const silenceMessages = ref<string[]>([]);

  // ============================================================
  // 历史消息加载
  // ============================================================

  /** 是否还有更多历史消息 */
  const hasMoreHistory = ref(true);
  /** 是否正在加载历史 */
  const isLoadingHistory = ref(false);
  /** 当前已从服务端加载的消息条数（用于分页 offset） */
  let historyOffset = 0;
  /** 首次进入群聊时拉取的条数 */
  const INITIAL_HISTORY_LIMIT = 50;
  /** 向上滚动分页时每页条数 */
  const HISTORY_PAGE_SIZE = 30;

  /** 从服务端加载历史消息，插入到消息列表头部 */
  async function loadHistory() {
    if (!currentGroupId.value || isLoadingHistory.value || !hasMoreHistory.value) return;
    isLoadingHistory.value = true;
    try {
      const { default: client } = await import('../api/client');
      const res = await client.get<ApiResponse<Message[]>>(
        `/groups/${currentGroupId.value}/history`,
        { params: { limit: HISTORY_PAGE_SIZE, offset: historyOffset } }
      );
      if (res.data.code === 200 && Array.isArray(res.data.data)) {
        // 后端返回 ORDER BY created_at DESC（最新在前），反转后插入头部
        const older = [...res.data.data].reverse();
        if (older.length === 0 || older.length < HISTORY_PAGE_SIZE) {
          hasMoreHistory.value = false;
        }
        if (older.length > 0) {
          messages.value = [...older, ...messages.value];
          historyOffset += older.length;
        }
      }
    } catch (e) {
      console.warn('[chatStore] 加载历史失败:', e);
    } finally {
      isLoadingHistory.value = false;
    }
  }

  // ============================================================
  // FP11：轮次总结（按 chat_message_id 索引）
  // ============================================================
  const roundSummaries = ref<Map<string, RoundSummary>>(new Map());
  const agents = ref<Agent[]>([]);

  /** 获取指定消息的总结 */
  function getSummaryForMessage(chatMessageId: string): RoundSummary | undefined {
    return roundSummaries.value.get(chatMessageId);
  }

  /** FP11：从后端加载所有总结（按 chat_message_id 索引） */
  async function loadRoundSummaries(groupId: string) {
    try {
      const { default: client } = await import('../api/client');
      const res = await client.get<ApiResponse<Record<string, RoundSummary>>>(`/groups/${groupId}/summaries`);
      if (res.data.code === 200 && res.data.data) {
        for (const [msgId, summary] of Object.entries(res.data.data)) {
          roundSummaries.value.set(msgId, summary);
        }
      }
    } catch (e) {
      console.warn('[chatStore] 加载总结失败:', e);
    }
  }

  // ============================================================
  // 流式渲染状态
  // ============================================================

  /** 流式渲染缓冲区：按角色名分组 */
  const streamBuffers = ref<Map<string, string>>(new Map());
  /** 当前正在流式输出的角色名集合 */
  const streamingAgents = ref<Set<string>>(new Set());

  // ============================================================
  // 断点续流状态（FP14）
  // ============================================================

  /** 当前流式消息 ID（用于断点续流定位） */
  const currentMessageId = ref<string>('');
  /** 最后收到的 chunk_seq 序号 */
  const lastChunkSeq = ref<number>(0);
  /** 会话 ID */
  const sessionId = ref<string>(loadSessionId());

  // ============================================================
  // 消息 ID 自增计数器
  // ============================================================

  let messageIdCounter = Date.now();
  function generateMessageId(): number {
    return ++messageIdCounter;
  }

  // ============================================================
  // 派生状态
  // ============================================================

  const isStreaming = computed(() => streamingAgents.value.size > 0);

  // ============================================================
  // 断点续流持久化（FP14）
  // ============================================================

  /** 保存断点续流数据到 localStorage */
  function saveRecoverState() {
    if (currentMessageId.value) {
      localStorage.setItem('chat_message_id', currentMessageId.value);
      localStorage.setItem('chat_last_chunk_seq', String(lastChunkSeq.value));
      localStorage.setItem('chat_session_id', sessionId.value);
    }
  }

  /** 清除断点续流数据 */
  function clearRecoverState() {
    localStorage.removeItem('chat_message_id');
    localStorage.removeItem('chat_last_chunk_seq');
  }

  // ============================================================
  // 消息操作方法
  // ============================================================

  function addMessage(msg: Message) {
    messages.value.push(msg);
  }

  function appendChunk(agentName: string, content: string) {
    const current = streamBuffers.value.get(agentName) || '';
    streamBuffers.value.set(agentName, current + content);
    streamingAgents.value.add(agentName);
  }

  /** FP17：追加沉默语料消息 */
  function appendSilence(agentName: string, content: string) {
    silenceMessages.value.push(`[${agentName}] ${content}`);
  }

  /** 更新 chunk_seq 并持久化 */
  function updateChunkSeq(seq: number) {
    if (seq > 0) {
      lastChunkSeq.value = seq;
      saveRecoverState();
    }
  }

  /** 设置当前消息 ID */
  function setMessageId(msgId: string) {
    currentMessageId.value = msgId;
    saveRecoverState();
  }

  function markAgentDone(agentName: string, round: number) {
    const fullContent = streamBuffers.value.get(agentName) || '';
    if (fullContent.trim()) {
      addMessage({
        id: generateMessageId(),
        senderType: 'AGENT',
        senderName: agentName,
        content: fullContent,
        round,
        chatMessageId: '',
        createdAt: new Date().toISOString(),
      });
    }
    streamBuffers.value.delete(agentName);
    streamingAgents.value.delete(agentName);
  }

  function clearStreamBuffers() {
    streamBuffers.value.forEach((content, agentName) => {
      if (content.trim()) {
        addMessage({
          id: generateMessageId(),
          senderType: 'AGENT',
          senderName: agentName,
          content,
          round: 0,
          createdAt: new Date().toISOString(),
        });
      }
    });
    streamBuffers.value = new Map();
    streamingAgents.value = new Set();
    // 流式结束，清除断点续流状态
    clearRecoverState();
  }

  // ============================================================
  // 群聊与会话管理
  // ============================================================

  function setCurrentGroup(groupId: string, group?: Group) {
    currentGroupId.value = groupId;
    currentGroup.value = group || null;
    messages.value = [];
    agents.value = [];
    streamBuffers.value = new Map();
    streamingAgents.value = new Set();
    currentMessageId.value = '';
    lastChunkSeq.value = 0;
    silenceMessages.value = [];
    hasMoreHistory.value = true;
    isLoadingHistory.value = false;
    historyOffset = 0;
  }

  function setAgents(list: Agent[]) {
    agents.value = list;
  }

  function setMessages(msgs: Message[]) {
    messages.value = msgs;
  }

  /** 首次进入群聊时设置消息，并同步分页状态 */
  function setInitialMessages(msgs: Message[]) {
    messages.value = msgs;
    historyOffset = msgs.length;
    // 不足一页说明已全部加载；满页则可能还有更早的消息
    hasMoreHistory.value = msgs.length >= INITIAL_HISTORY_LIMIT;
  }

  return {
    currentGroupId,
    currentGroup,
    messages,
    agents,
    streamBuffers,
    streamingAgents,
    isStreaming,
    currentMessageId,
    lastChunkSeq,
    sessionId,
    addMessage,
    appendChunk,
    updateChunkSeq,
    setMessageId,
    markAgentDone,
    clearStreamBuffers,
    setCurrentGroup,
    setAgents,
    setMessages,
    setInitialMessages,
    saveRecoverState,
    clearRecoverState,
    // FP17
    silenceMessages,
    appendSilence,
    // 历史加载
    hasMoreHistory,
    isLoadingHistory,
    loadHistory,
    // FP11
    roundSummaries,
    getSummaryForMessage,
    loadRoundSummaries,
  };
});
