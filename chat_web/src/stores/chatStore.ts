/**
 * 全局群聊状态管理 (Pinia Store) —— 架构修正版
 * 维护当前群聊的会话信息、消息列表、角色列表、流式渲染状态和断点续流数据。
 */
import { defineStore } from 'pinia';
import { ref, computed } from 'vue';
import type { Agent, Group, Message, ApiResponse, ProcessTraceEvent } from '../types';

/** FP11：轮次总结（L1 笔记，按角色拆分） */
export interface RoundSummary {
  round: number;
  agent_name?: string;
  summary: string;
  key_points: string[];
  open_questions: string[];
  contributors: string[];
}

/** 从 localStorage 恢复断点续流用的 messageId（不再使用 browser session） */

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

  // ============================================================
  // 增强能力状态（记忆引用 / 联网来源 / 采集任务）
  // 不写入消息正文，避免污染气泡；done 时挂到对应 Message 上
  // ============================================================
  const pendingSources = ref<Map<string, { title: string; url: string }[]>>(new Map());
  const pendingMemoryIds = ref<string[]>([]);
  const enhanceStatus = ref('');
  const scrapeStatus = ref('');

  /** 内部过程追踪（角色舞台卡片模式滚屏），环缓冲上限 */
  const PROCESS_LOG_MAX = 200;
  const processLog = ref<ProcessTraceEvent[]>([]);
  let processIdSeq = 0;

  function appendProcessEvent(ev: {
    agent_name?: string;
    phase?: string;
    level?: string;
    content?: string;
    round?: number;
  }) {
    const level = ev.level === 'warn' || ev.level === 'error' ? ev.level : 'info';
    const item: ProcessTraceEvent = {
      id: `p-${++processIdSeq}-${Date.now()}`,
      agent_name: ev.agent_name || 'system',
      phase: ev.phase || 'misc',
      level,
      content: (ev.content || '').slice(0, 500),
      round: typeof ev.round === 'number' ? ev.round : 0,
      ts: Date.now(),
    };
    const next = processLog.value.concat(item);
    processLog.value = next.length > PROCESS_LOG_MAX
      ? next.slice(next.length - PROCESS_LOG_MAX)
      : next;
  }

  function clearProcessLog() {
    processLog.value = [];
  }

  function setPendingSources(agentName: string, sources: { title: string; url: string }[]) {
    if (!agentName || !sources?.length) return;
    pendingSources.value.set(agentName, sources);
    console.log('[chatStore] web_sources:', agentName, sources.length);
  }

  function setMemoryRefs(ids: string[]) {
    pendingMemoryIds.value = Array.isArray(ids) ? ids.filter(Boolean) : [];
    console.log('[chatStore] memory_refs:', pendingMemoryIds.value.length);
  }

  function setEnhanceStatus(text: string) {
    enhanceStatus.value = text || '';
  }

  function setScrapeStatus(text: string) {
    scrapeStatus.value = text || '';
    console.log('[chatStore] scrape_job:', text);
  }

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
  /** LiteAvatar 同步 TTS 等待中的角色（显示「生成语音中」） */
  const ttsPendingAgents = ref<Set<string>>(new Set());
  /** 舞台卡片「语音中」态（含 OAC 注入后估算的播报窗口） */
  const stageVoicingAgents = ref<Set<string>>(new Set());
  const stageVoicingTimers = new Map<string, ReturnType<typeof setTimeout>>();

  function clearStageVoicing(agentName: string) {
    const t = stageVoicingTimers.get(agentName);
    if (t) clearTimeout(t);
    stageVoicingTimers.delete(agentName);
    stageVoicingAgents.value.delete(agentName);
    stageVoicingAgents.value = new Set(stageVoicingAgents.value);
  }

  /** 按文本长度估算口型/播报时长，驱动卡片呼吸摇动 */
  function markStageVoicing(agentName: string, content = '') {
    if (!agentName) return;
    const chars = (content || '').trim().length;
    // ~4 字/秒，最短 2.5s，最长 18s
    const ms = Math.min(18000, Math.max(2500, Math.round((chars / 4) * 1000)));
    const prev = stageVoicingTimers.get(agentName);
    if (prev) clearTimeout(prev);
    stageVoicingAgents.value.add(agentName);
    stageVoicingAgents.value = new Set(stageVoicingAgents.value);
    stageVoicingTimers.set(
      agentName,
      setTimeout(() => clearStageVoicing(agentName), ms),
    );
  }

  // ============================================================
  // 断点续流状态（FP14）
  // ============================================================

  /** 当前流式消息 ID（用于断点续流定位） */
  const currentMessageId = ref<string>('');
  /** 最后收到的 chunk_seq 序号 */
  const lastChunkSeq = ref<number>(0);

  /**
   * ChatRun 状态：idle | pending | generating | completed | failed
   * 用于输入区上方状态条与「可重试」入口。
   */
  const runStatus = ref<'idle' | 'pending' | 'generating' | 'completed' | 'failed'>('idle');
  const runError = ref<string>('');
  const runRetryable = ref(false);
  /** 失败时可重发的用户原文（新 run_id，不复用失败 run） */
  const lastFailedUserMessage = ref('');
  const activeRunId = ref('');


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
    ttsPendingAgents.value.delete(agentName);
  }

  /** LiteAvatar 同步模式：LLM 已完成，等待 TTS */
  function markTtsPending(agentName: string) {
    streamingAgents.value.add(agentName);
    ttsPendingAgents.value.add(agentName);
    streamBuffers.value.delete(agentName);
  }

  /** LiteAvatar 同步模式：TTS 完成，一次性显示全文 */
  function applySyncReply(agentName: string, content: string, round: number, chatMessageId = '') {
    ttsPendingAgents.value.delete(agentName);
    streamBuffers.value.delete(agentName);
    streamingAgents.value.delete(agentName);
    markStageVoicing(agentName, content);
    if (content.trim()) {
      addMessage({
        id: generateMessageId(),
        senderType: 'AGENT',
        senderName: agentName,
        content,
        round,
        chatMessageId,
        createdAt: new Date().toISOString(),
      });
    }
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
    if (msgId) activeRunId.value = msgId;
    saveRecoverState();
  }

  function setRunStatus(
    status: 'idle' | 'pending' | 'generating' | 'completed' | 'failed',
    opts?: { error?: string; retryable?: boolean; userMessage?: string; runId?: string },
  ) {
    // 新一轮开始时清空内部动态，避免与上一轮混在一起
    if (status === 'pending' || status === 'generating') {
      if (runStatus.value !== 'pending' && runStatus.value !== 'generating') {
        clearProcessLog();
      }
    }
    runStatus.value = status;
    if (opts?.runId) activeRunId.value = opts.runId;
    if (status === 'failed') {
      runError.value = opts?.error || '生成失败';
      runRetryable.value = opts?.retryable !== false;
      if (opts?.userMessage) lastFailedUserMessage.value = opts.userMessage;
    } else if (status === 'completed' || status === 'idle') {
      runError.value = '';
      runRetryable.value = false;
      if (status === 'idle') lastFailedUserMessage.value = '';
    } else {
      runError.value = '';
      runRetryable.value = false;
    }
  }

  function clearFailedRun() {
    runStatus.value = 'idle';
    runError.value = '';
    runRetryable.value = false;
    lastFailedUserMessage.value = '';
  }

  function markAgentDone(agentName: string, round: number) {
    const fullContent = streamBuffers.value.get(agentName) || '';
    if (fullContent.trim()) {
      const sources = pendingSources.value.get(agentName) || [];
      const memoryIds = pendingMemoryIds.value.length ? [...pendingMemoryIds.value] : undefined;
      addMessage({
        id: generateMessageId(),
        senderType: 'AGENT',
        senderName: agentName,
        content: fullContent,
        round,
        chatMessageId: '',
        createdAt: new Date().toISOString(),
        sources: sources.length ? sources : undefined,
        memoryIds,
      });
      pendingSources.value.delete(agentName);
      markStageVoicing(agentName, fullContent);
    }
    streamBuffers.value.delete(agentName);
    streamingAgents.value.delete(agentName);
    ttsPendingAgents.value.delete(agentName);
    enhanceStatus.value = '';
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
    if (runStatus.value === 'generating' || runStatus.value === 'pending') {
      setRunStatus('completed');
    }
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
    clearFailedRun();
    activeRunId.value = '';
    clearProcessLog();
    for (const name of [...stageVoicingTimers.keys()]) clearStageVoicing(name);
    ttsPendingAgents.value = new Set();
    stageVoicingAgents.value = new Set();
  }

  function setAgents(list: Agent[]) {
    agents.value = list;
  }

  function patchAgentLive2dModel(agentId: number, live2dModel: string) {
    const idx = agents.value.findIndex(a => a.id === agentId);
    if (idx >= 0) {
      agents.value[idx] = { ...agents.value[idx], live2dModel };
    }
  }

  function setMessages(msgs: Message[]) {
    messages.value = msgs;
  }

  /** 拉取最近消息并合并（用于采集回灌等异步结果） */
  async function refreshLatestMessages() {
    if (!currentGroupId.value) return;
    try {
      const { default: client } = await import('../api/client');
      const res = await client.get<ApiResponse<Message[]>>(
        `/groups/${currentGroupId.value}/history`,
        { params: { limit: 30, offset: 0 } },
      );
      if (res.data.code !== 200 || !Array.isArray(res.data.data)) return;
      const newer = [...res.data.data].reverse();
      let added = 0;
      for (const m of newer) {
        const exists = messages.value.some(
          (x) =>
            (m.id && x.id === m.id) ||
            (!!m.chatMessageId && !!x.chatMessageId && x.chatMessageId === m.chatMessageId) ||
            (x.content === m.content && x.senderName === m.senderName && x.createdAt === m.createdAt),
        );
        if (!exists) {
          messages.value.push(m);
          added++;
        }
      }
      if (added > 0) {
        console.log('[chatStore] refreshLatestMessages 合并新消息:', added);
      }
    } catch (e) {
      console.warn('[chatStore] refreshLatestMessages 失败:', e);
    }
  }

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
    ttsPendingAgents,
    stageVoicingAgents,
    isStreaming,
    currentMessageId,
    lastChunkSeq,
    runStatus,
    runError,
    runRetryable,
    lastFailedUserMessage,
    activeRunId,
    enhanceStatus,
    scrapeStatus,
    processLog,
    pendingMemoryIds,
    setPendingSources,
    setMemoryRefs,
    setEnhanceStatus,
    setScrapeStatus,
    appendProcessEvent,
    clearProcessLog,
    refreshLatestMessages,
    addMessage,
    appendChunk,
    markTtsPending,
    applySyncReply,
    markStageVoicing,
    clearStageVoicing,
    updateChunkSeq,
    setMessageId,
    setRunStatus,
    clearFailedRun,
    markAgentDone,
    clearStreamBuffers,
    setCurrentGroup,
    setAgents,
    patchAgentLive2dModel,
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
