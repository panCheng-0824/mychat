/**
 * SSE (Server-Sent Events) 消费 Composable —— 架构修正版
 *
 * 关键约定（见 docs/chat-flow-redesign-plan.md）：
 * - run_id / stream_id：一次用户消息对应一次 Agent 执行
 * - 断线重连只走 /stream/recover，禁止再次带 message 调用 /stream（避免重复生成）
 * - message_id 在 done/round_end 上优先保留 agent_message_id
 */
import { ref, onUnmounted } from 'vue';
import { useChatStore } from '../stores/chatStore';
import type { SseChunk } from '../types';

export interface SseHandlers {
  onAgentDone?: (payload: { agentName: string; content: string; round: number }) => void;
  /** 浏览器播音（方案一）；deferOacInject 时由前端先注入口型再播 */
  onSyncAudio?: (payload: {
    agentName: string;
    content: string;
    audioBase64: string;
    sampleRate: number;
    oacInjected: boolean;
    audioDelayMs: number;
    deferOacInject: boolean;
    liteavatarName: string;
  }) => void;
}

export interface SseConnectOptions {
  /** 与 POST /message 返回的 run_id 对齐；缺失时服务端会新建（不推荐） */
  runId?: string;
  k?: number;
  senderName?: string;
  handlers?: SseHandlers;
}

export function useSSE() {
  const isConnected = ref(false);
  const error = ref<string | null>(null);

  let eventSource: EventSource | null = null;
  let reconnectCount = 0;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  const MAX_RECONNECT = 5;
  /** 流已到终态（done/终态 error）。用于阻止 EventSource 在正常关闭后自动重连触发误报 */
  let terminated = false;

  /** 关闭当前连接，避免浏览器 EventSource 在服务端 complete() 后自动重连 */
  function closeStream() {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  }

  const store = useChatStore();

  /** 上次连接参数（仅用于 recover，不再用 message 重新触发 Agent） */
  let lastGroupId = '';
  let lastRunId = '';
  let lastHandlers: SseHandlers | undefined;
  let lastUserMessage = '';

  function connect(groupId: string, message: string, kOrOpts: number | SseConnectOptions = 10, senderName: string = '', handlers?: SseHandlers) {
    // 兼容旧签名 connect(groupId, message, k, senderName, handlers)
    let k = 10;
    let runId = '';
    let resolvedSender = senderName;
    let resolvedHandlers = handlers;
    if (typeof kOrOpts === 'object' && kOrOpts !== null) {
      k = kOrOpts.k ?? 10;
      runId = kOrOpts.runId || '';
      resolvedSender = kOrOpts.senderName ?? senderName;
      resolvedHandlers = kOrOpts.handlers ?? handlers;
    } else {
      k = kOrOpts;
    }

    if (!groupId || !message?.trim()) {
      console.warn('[SSE] 群聊 ID 或消息内容为空');
      return;
    }

    lastGroupId = groupId;
    lastRunId = runId;
    lastHandlers = resolvedHandlers;
    lastUserMessage = message;
    terminated = false;

    store.setRunStatus('generating', { runId: runId || undefined, userMessage: message });

    closeStream();

    const token = localStorage.getItem('auth_token') || '';
    const params = new URLSearchParams({
      message,
      k: String(k),
      token,
      sender_name: resolvedSender || '',
    });
    // 必须带上 run_id，服务端据此幂等并做 checkpoint 隔离
    if (runId) {
      params.set('run_id', runId);
      params.set('message_id', runId); // 兼容旧参数名
      store.setMessageId(runId);
    }

    const url = `/api/groups/${groupId}/stream?${params.toString()}`;
    console.log(`[SSE] 建立连接: groupId=${groupId}, run_id=${runId || '(none)'}`);
    eventSource = new EventSource(url);

    eventSource.onopen = () => {
      console.log('[SSE] 连接成功');
      isConnected.value = true;
      error.value = null;
      reconnectCount = 0;
      terminated = false;
    };

    eventSource.addEventListener('message', (event: MessageEvent) => {
      try {
        const chunk: SseChunk = JSON.parse(event.data);

        // stream/run id：优先 stream_message_id / run_id，用于断点续流
        const streamId = (chunk as any).stream_message_id || (chunk as any).run_id || '';
        if (streamId) {
          store.setMessageId(streamId);
          lastRunId = streamId;
        } else if (chunk.message_id && chunk.type !== 'done' && chunk.type !== 'round_end' && chunk.type !== 'sync_reply') {
          store.setMessageId(chunk.message_id);
          lastRunId = chunk.message_id;
        }
        if (chunk.chunk_seq && chunk.chunk_seq > 0) {
          store.updateChunkSeq(chunk.chunk_seq);
        }

        switch (chunk.type) {
          case 'chunk':
            store.appendChunk(chunk.agent_name, chunk.content);
            break;
          case 'tool_call':
            // 状态提示，不写入气泡正文（避免「正在搜索」残留在消息里）
            store.setEnhanceStatus(chunk.content || '⏳ 正在调用工具…');
            console.log('[SSE] tool_call:', chunk.tool || '', chunk.content);
            break;
          case 'tool_result':
            console.log('[SSE] tool_result:', chunk.tool || '', (chunk as any).ok);
            store.setEnhanceStatus('');
            break;
          case 'web_sources':
            store.setPendingSources(chunk.agent_name, chunk.sources || []);
            store.setEnhanceStatus('');
            break;
          case 'memory_refs':
            store.setMemoryRefs(chunk.memory_ids || []);
            break;
          case 'scrape_job':
            store.setScrapeStatus(chunk.content || '');
            store.appendProcessEvent({
              agent_name: chunk.agent_name || 'system',
              phase: 'scrape',
              level: (chunk as any).accepted === false ? 'warn' : 'info',
              content: chunk.content || '采集任务',
              round: chunk.round,
            });
            // 采集结果异步回灌：稍后拉取历史合并进列表
            window.setTimeout(() => { void store.refreshLatestMessages(); }, 8000);
            window.setTimeout(() => { void store.refreshLatestMessages(); }, 25000);
            break;
          case 'process':
            store.appendProcessEvent({
              agent_name: chunk.agent_name,
              phase: chunk.phase || 'misc',
              level: chunk.level || 'info',
              content: chunk.content || '',
              round: chunk.round,
            });
            break;
          case 'tts_pending':
            store.markTtsPending(chunk.agent_name);
            break;
          case 'sync_reply':
            store.applySyncReply(
              chunk.agent_name,
              chunk.content || '',
              chunk.round,
              (chunk as any).agent_message_id || chunk.message_id || '',
            );
            {
              // 方案一：声音始终浏览器播；OAC 只驱动口型。大 PCM 被剥离时用 content 调 /api/voice/tts
              const oacInjected = (chunk as any).oac_injected === true;
              const deferOacInject = (chunk as any).defer_oac_inject === true;
              const audioBase64 = String((chunk as any).audio_base64 || '');
              const sampleRate = Number((chunk as any).sample_rate) || 24000;
              const rawDelay = Number((chunk as any).audio_delay_ms);
              const audioDelayMs = Number.isFinite(rawDelay) ? Math.max(0, Math.min(2000, rawDelay)) : 0;
              const liteavatarName = String((chunk as any).liteavatar_name || '');
              const browserPlayback =
                (chunk as any).browser_playback === true ||
                (chunk as any).playback_fallback === true ||
                deferOacInject ||
                !oacInjected;
              console.log('[SSE] sync_reply', {
                agent: chunk.agent_name,
                oacInjected,
                deferOacInject,
                browserPlayback,
                audioDelayMs,
                playbackFallback: (chunk as any).playback_fallback,
                audioOmitted: (chunk as any).audio_omitted,
                hasAudio: !!audioBase64,
              });
              if (browserPlayback && resolvedHandlers?.onSyncAudio) {
                resolvedHandlers.onSyncAudio({
                  agentName: chunk.agent_name,
                  content: chunk.content || '',
                  audioBase64,
                  sampleRate,
                  oacInjected,
                  audioDelayMs,
                  deferOacInject,
                  liteavatarName,
                });
              }
            }
            break;
          case 'done':
            {
              const msgId = (chunk as any).agent_message_id || chunk.message_id || '';
              const agentName = chunk.agent_name;
              const round = chunk.round;
              const fullContent = store.streamBuffers.get(agentName) || '';
              if (resolvedHandlers?.onAgentDone && fullContent.trim()) {
                resolvedHandlers.onAgentDone({ agentName, content: fullContent, round });
              }
              const msgs = store.messages;
              for (let i = msgs.length - 1; i >= 0; i--) {
                if (msgs[i].senderType === 'AGENT' && msgs[i].senderName === agentName && msgs[i].round === round && !msgs[i].chatMessageId) {
                  msgs[i].chatMessageId = msgId;
                  break;
                }
              }
            }
            store.markAgentDone(chunk.agent_name, chunk.round);
            break;
          case 'round_end':
            {
              const msgId = (chunk as any).agent_message_id || (chunk as any).message_id || '';
              const agentName = (chunk as any).agent_name || '';
              const l1Notes = (chunk as any).l1_notes;
              if (msgId && l1Notes) {
                store.roundSummaries.set(msgId, {
                  round: (chunk as any).round || 0,
                  summary: l1Notes.summary || '',
                  key_points: l1Notes.key_points || [],
                  open_questions: l1Notes.open_questions || [],
                  contributors: l1Notes.contributors || [],
                });
                console.log('[SSE] 总结已存储: agent_message_id=%s, agent=%s', msgId, agentName);
              }
            }
            break;
          case 'summary':
            console.log('[SSE] 收到最终总结');
            break;
          case 'system_reminder':
            console.log('[SSE] 系统提醒:', chunk.content);
            break;
          case 'recovered':
            console.log(`[SSE] 断点恢复: from_seq=${chunk.from_seq}, status=${chunk.status}`);
            break;
          case 'silence':
            store.appendSilence(chunk.agent_name, chunk.content || '');
            break;
          case 'error':
            console.error('[SSE] 业务错误:', (chunk as any).message || (chunk as any).error || chunk.content);
            error.value = (chunk as any).error || (chunk as any).message || chunk.content || '流式处理出错';
            store.appendProcessEvent({
              agent_name: chunk.agent_name || 'system',
              phase: 'error',
              level: 'error',
              content: error.value || '流式处理出错',
              round: chunk.round,
            });
            store.setRunStatus('failed', {
              error: error.value || undefined,
              retryable: (chunk as any).retryable !== false,
              userMessage: lastUserMessage,
              runId: (chunk as any).run_id || lastRunId,
            });
            // 终态错误：关闭连接，避免浏览器自动重连进入 recover 循环
            terminated = true;
            closeStream();
            break;
        }
      } catch (e) {
        console.error('[SSE] JSON 解析失败:', e);
      }
    });

    eventSource.addEventListener('done', () => {
      console.log('[SSE] 流式推送结束');
      terminated = true;
      closeStream();
      store.clearStreamBuffers();
      store.setRunStatus('completed', { runId: lastRunId || store.activeRunId });
    });

    eventSource.addEventListener('error', (event: MessageEvent) => {
      try {
        const errData = JSON.parse(event.data);
        error.value = errData.error || event.data || '服务端处理出错';
        store.setRunStatus('failed', {
          error: error.value || undefined,
          retryable: errData.retryable !== false,
          userMessage: lastUserMessage,
          runId: errData.run_id || lastRunId,
        });
      } catch {
        error.value = event.data || '服务端处理出错';
        store.setRunStatus('failed', {
          error: error.value || undefined,
          retryable: true,
          userMessage: lastUserMessage,
          runId: lastRunId,
        });
      }
    });

    eventSource.addEventListener('ping', () => { /* 心跳 */ });

    eventSource.addEventListener('recovered', (event: MessageEvent) => {
      try {
        const data = JSON.parse(event.data);
        console.log(`[SSE] 恢复确认: message_id=${data.message_id}, from_seq=${data.from_seq}`);
        store.setMessageId(data.message_id);
      } catch { /* ignore */ }
    });

    // ---- 连接错误：只走 recover，禁止再次触发 /stream 生成 ----
    eventSource.onerror = () => {
      // 流已正常结束（服务端 complete 后浏览器会触发一次 onerror），忽略即可
      if (terminated) {
        isConnected.value = false;
        closeStream();
        return;
      }
      console.warn(`[SSE] 连接错误 (readyState=${eventSource?.readyState}), 重连=${reconnectCount}/${MAX_RECONNECT}`);
      isConnected.value = false;
      eventSource?.close();
      eventSource = null;

      if (reconnectTimer) {
        clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }

      if (reconnectCount < MAX_RECONNECT) {
        const delay = Math.pow(2, reconnectCount) * 1000;
        reconnectTimer = setTimeout(() => {
          reconnectCount++;
          const msgId = lastRunId || store.currentMessageId;
          const fromSeq = Math.max(1, store.lastChunkSeq + 1);
          if (msgId) {
            console.log(`[SSE] 断点续流重连: run_id=${msgId}, fromSeq=${fromSeq}`);
            connectRecover(lastGroupId || groupId, msgId, fromSeq);
          } else {
            // 没有 run_id 时绝不重新调用带 message 的 /stream，避免重复生成
            console.warn('[SSE] 无 run_id，停止自动重连，请用户手动重试');
            error.value = '连接中断且无法恢复，请重新发送消息';
            store.setRunStatus('failed', {
              error: error.value,
              retryable: true,
              userMessage: lastUserMessage,
            });
          }
        }, delay);
      } else {
        error.value = `连接失败：已达最大重连次数`;
        store.setRunStatus('failed', {
          error: error.value,
          retryable: true,
          userMessage: lastUserMessage,
          runId: lastRunId,
        });
      }
    };
  }

  /**
   * 断点续流连接（FP14）
   * 从指定 chunk_seq 续推未完成的流式消息；不重新触发 Agent。
   */
  function connectRecover(groupId: string, messageId: string, fromSeq: number) {
    closeStream();
    terminated = false;

    const url = `/api/groups/${groupId}/stream/recover?message_id=${messageId}&from_seq=${fromSeq}`;
    console.log(`[SSE] 断点续流连接: ${url}`);
    eventSource = new EventSource(url);

    eventSource.onopen = () => {
      console.log('[SSE] 断点续流连接成功');
      isConnected.value = true;
    };

    eventSource.addEventListener('message', (event: MessageEvent) => {
      try {
        const chunk: SseChunk = JSON.parse(event.data);
        const streamId = (chunk as any).stream_message_id || (chunk as any).run_id || chunk.message_id;
        if (streamId) store.setMessageId(streamId);
        if (chunk.chunk_seq && chunk.chunk_seq > 0) store.updateChunkSeq(chunk.chunk_seq);

        switch (chunk.type) {
          case 'chunk':
            store.appendChunk(chunk.agent_name, chunk.content);
            break;
          case 'done':
            store.markAgentDone(chunk.agent_name, chunk.round);
            break;
          case 'error':
            error.value = (chunk as any).error || (chunk as any).message || chunk.content || '流式处理出错';
            store.setRunStatus('failed', {
              error: error.value || undefined,
              retryable: (chunk as any).retryable !== false,
              userMessage: lastUserMessage,
              runId: messageId,
            });
            terminated = true;
            closeStream();
            break;
        }
      } catch (e) {
        console.error('[SSE] recover 消息解析失败:', e);
      }
    });

    eventSource.addEventListener('done', () => {
      terminated = true;
      closeStream();
      store.clearStreamBuffers();
      store.setRunStatus('completed', { runId: messageId });
    });

    eventSource.addEventListener('recovered', (event: MessageEvent) => {
      try {
        const data = JSON.parse(event.data);
        console.log(`[SSE] 恢复确认: from_seq=${data.from_seq}, total=${data.total_chunks}`);
        if (data.status === 'generating' || data.status === 'pending') {
          store.setRunStatus('generating', { runId: messageId });
        }
      } catch { /* ignore */ }
    });

    eventSource.onerror = () => {
      // 已到终态（done/error 后 complete）时浏览器会触发一次 onerror，忽略
      if (terminated) {
        isConnected.value = false;
        closeStream();
        return;
      }
      console.warn('[SSE] 断点续流连接错误');
      isConnected.value = false;
      // recover 失败不再回退到完整 /stream，避免重复生成
      if (reconnectCount < MAX_RECONNECT) {
        const delay = Math.pow(2, reconnectCount) * 1000;
        reconnectCount++;
        reconnectTimer = setTimeout(() => {
          const fromSeq = Math.max(1, store.lastChunkSeq + 1);
          connectRecover(groupId, messageId, fromSeq);
        }, delay);
      } else {
        error.value = '断点续流失败，请稍后重试';
        store.setRunStatus('failed', {
          error: error.value,
          retryable: true,
          userMessage: lastUserMessage,
          runId: messageId,
        });
      }
    };
  }

  function disconnect() {
    terminated = true;
    closeStream();
    isConnected.value = false;
    reconnectCount = 0;
    error.value = null;
  }

  onUnmounted(() => {
    disconnect();
  });

  return { isConnected, error, connect, connectRecover, disconnect };
}
