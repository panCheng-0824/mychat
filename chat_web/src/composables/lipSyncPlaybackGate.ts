/**
 * 口型就绪门闩：先注入 OAC 口型 → display 报「口型已动」→（短暂缓冲后）再播浏览器音频。
 * 超时则兜底开播，避免一直无声。
 */

export const LIP_ARM_EVENT = 'mychat-liteavatar-arm-lip';
export const LIP_READY_EVENT = 'mychat-liteavatar-lip-ready';

/** 等不到口型信号时的最大等待（毫秒） */
const DEFAULT_TIMEOUT_MS = 3200;
/** 口型就绪后再等一小段，对齐 WebRTC 显示延迟 */
const POST_READY_DELAY_MS = 180;

type PlayFn = () => void;

let pendingPlay: PlayFn | null = null;
let timeoutId: ReturnType<typeof setTimeout> | null = null;
let postReadyId: ReturnType<typeof setTimeout> | null = null;
let armedAt = 0;
let token = 0;

function clearTimers() {
  if (timeoutId != null) {
    clearTimeout(timeoutId);
    timeoutId = null;
  }
  if (postReadyId != null) {
    clearTimeout(postReadyId);
    postReadyId = null;
  }
}

/** 取消尚未触发的播音（新消息 / 离页） */
export function cancelLipSyncPlayback() {
  token += 1;
  pendingPlay = null;
  clearTimers();
  armedAt = 0;
}

/**
 * 等待口型就绪后再播音。
 * @param play 真正开播回调（只应调用一次）
 * @param timeoutMs 超时兜底
 */
export function armLipSyncPlayback(play: PlayFn, timeoutMs = DEFAULT_TIMEOUT_MS) {
  cancelLipSyncPlayback();
  const myToken = token;
  pendingPlay = play;
  armedAt = Date.now();

  window.dispatchEvent(
    new CustomEvent(LIP_ARM_EVENT, {
      detail: { token: myToken, at: armedAt },
    }),
  );

  timeoutId = setTimeout(() => {
    if (token !== myToken) return;
    console.warn('[lipSyncGate] 等待口型就绪超时，兜底开播', { timeoutMs });
    flushPlay('timeout');
  }, Math.max(500, timeoutMs));
}

/** display / Player 报口型已动时调用 */
export function notifyLipReady(reason = 'signal') {
  if (!pendingPlay) return;
  const myToken = token;
  const waitedMs = armedAt ? Date.now() - armedAt : 0;
  console.log('[lipSyncGate] 口型就绪，缓冲后播音', {
    reason,
    waitedMs,
    postReadyDelayMs: POST_READY_DELAY_MS,
  });
  // 清掉超时；就绪后再缓冲一拍再播
  if (timeoutId != null) {
    clearTimeout(timeoutId);
    timeoutId = null;
  }
  if (postReadyId != null) {
    clearTimeout(postReadyId);
  }
  postReadyId = setTimeout(() => {
    if (token !== myToken) return;
    flushPlay(reason);
  }, POST_READY_DELAY_MS);
}

function flushPlay(_reason: string) {
  const fn = pendingPlay;
  pendingPlay = null;
  clearTimers();
  armedAt = 0;
  if (fn) {
    try {
      fn();
    } catch (e) {
      console.error('[lipSyncGate] 播音回调异常', e);
    }
  }
  window.dispatchEvent(new CustomEvent(LIP_READY_EVENT, { detail: { reason: _reason } }));
}
