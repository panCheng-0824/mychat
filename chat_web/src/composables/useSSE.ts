/**
 * SSE (Server-Sent Events) 消费 Composable —— 架构修正版
 *
 * 新增能力：
 * - 解析 chunk_seq / message_id 字段（FP14 断点续流）
 * - 断线重连时优先走 /stream/recover 端点
 * - localStorage 持久化恢复数据
 */
import { ref, onUnmounted } from 'vue';
import { useChatStore } from '../stores/chatStore';
import type { SseChunk } from '../types';

export function useSSE() {
  const isConnected = ref(false);
  const error = ref<string | null>(null);

  let eventSource: EventSource | null = null;
  let reconnectCount = 0;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  const MAX_RECONNECT = 5;

  const store = useChatStore();

  /** 上次连接的参数（用于重连） */
  let lastSenderName = '';

  function connect(groupId: string, message: string, k: number = 10, senderName: string = '') {
    if (!groupId || !message?.trim()) {
      console.warn('[SSE] 群聊 ID 或消息内容为空');
      return;
    }

    // 保存参数供重连使用
    lastSenderName = senderName;

    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }

    const url = `/api/groups/${groupId}/stream?message=${encodeURIComponent(message)}&k=${k}&session_id=${store.sessionId}&sender_name=${encodeURIComponent(senderName)}`;
    console.log(`[SSE] 建立连接: groupId=${groupId}`);
    eventSource = new EventSource(url);

    eventSource.onopen = () => {
      console.log('[SSE] 连接成功');
      isConnected.value = true;
      error.value = null;
      reconnectCount = 0;
    };

    eventSource.addEventListener('message', (event: MessageEvent) => {
      try {
        const chunk: SseChunk = JSON.parse(event.data);

        // 记录 message_id + chunk_seq（用于断点续流）
        if (chunk.message_id) {
          store.setMessageId(chunk.message_id);
        }
        if (chunk.chunk_seq && chunk.chunk_seq > 0) {
          store.updateChunkSeq(chunk.chunk_seq);
        }

        switch (chunk.type) {
          case 'chunk':
            store.appendChunk(chunk.agent_name, chunk.content);
            break;
          case 'tool_call':
            store.appendChunk(chunk.agent_name, chunk.content || '⏳ 正在搜索...');
            break;
          case 'tool_result':
            store.appendChunk(chunk.agent_name, ` [工具结果: ${chunk.content?.substring(0, 200) || ''}]`);
            break;
          case 'done':
            // 捕获 chat_agent 的消息 ID
            {
              const msgId = (chunk as any).message_id || '';
              const agentName = chunk.agent_name;
              const round = chunk.round;
              // 查找该消息并设置 chatMessageId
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
              const msgId = (chunk as any).message_id || '';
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
                console.log('[SSE] 总结已存储: chat_message_id=%s, agent=%s', msgId, agentName);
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
            console.error('[SSE] 业务错误:', (chunk as any).message || chunk.content);
            error.value = (chunk as any).message || chunk.content || '流式处理出错';
            break;
        }
      } catch (e) {
        console.error('[SSE] JSON 解析失败:', e);
      }
    });

    eventSource.addEventListener('done', () => {
      console.log('[SSE] 流式推送结束');
      store.clearStreamBuffers();
    });

    eventSource.addEventListener('error', (event: MessageEvent) => {
      try {
        const errData = JSON.parse(event.data);
        error.value = errData.error || event.data || '服务端处理出错';
      } catch {
        error.value = event.data || '服务端处理出错';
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

    // ---- 连接错误：自动重连（优先走 recover 端点） ----
    eventSource.onerror = () => {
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

          // 如果有断点续流信息，走 recover 端点
          const msgId = store.currentMessageId;
          const fromSeq = store.lastChunkSeq;
          if (msgId && fromSeq > 0) {
            console.log(`[SSE] 断点续流重连: messageId=${msgId}, fromSeq=${fromSeq + 1}`);
            connectRecover(groupId, msgId, fromSeq + 1);
          } else {
            console.log(`[SSE] 普通重连: 第 ${reconnectCount} 次`);
            connect(groupId, message, k, lastSenderName);
          }
        }, delay);
      } else {
        error.value = `连接失败：已达最大重连次数`;
      }
    };
  }

  /**
   * 断点续流连接（FP14）
   * 从指定 chunk_seq 续推未完成的流式消息
   */
  function connectRecover(groupId: string, messageId: string, fromSeq: number) {
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }

    const url = `/api/groups/${groupId}/stream/recover?message_id=${messageId}&from_seq=${fromSeq}`;
    console.log(`[SSE] 断点续流连接: ${url}`);
    eventSource = new EventSource(url);

    eventSource.onopen = () => {
      console.log('[SSE] 断点续流连接成功');
      isConnected.value = true;
    };

    // 复用同样的 message 事件处理（chunk 会从 fromSeq 开始续推）
    eventSource.addEventListener('message', (event: MessageEvent) => {
      try {
        const chunk: SseChunk = JSON.parse(event.data);
        if (chunk.message_id) store.setMessageId(chunk.message_id);
        if (chunk.chunk_seq && chunk.chunk_seq > 0) store.updateChunkSeq(chunk.chunk_seq);

        switch (chunk.type) {
          case 'chunk':
            store.appendChunk(chunk.agent_name, chunk.content);
            break;
          case 'done':
            store.markAgentDone(chunk.agent_name, chunk.round);
            break;
          case 'error':
            error.value = (chunk as any).message || chunk.content || '流式处理出错';
            break;
        }
      } catch (e) {
        console.error('[SSE] recover 消息解析失败:', e);
      }
    });

    eventSource.addEventListener('done', () => {
      store.clearStreamBuffers();
    });

    eventSource.addEventListener('recovered', (event: MessageEvent) => {
      try {
        const data = JSON.parse(event.data);
        console.log(`[SSE] 恢复确认: from_seq=${data.from_seq}, total=${data.total_chunks}`);
      } catch { /* ignore */ }
    });

    eventSource.onerror = () => {
      console.warn('[SSE] 断点续流连接错误');
      isConnected.value = false;
    };
  }

  function disconnect() {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (eventSource) {
      eventSource.close();
      eventSource = null;
    }
    isConnected.value = false;
    reconnectCount = 0;
    error.value = null;
  }

  onUnmounted(() => {
    disconnect();
  });

  return { isConnected, error, connect, connectRecover, disconnect };
}
