/**
 * 自由对话舞台 — 角色漂浮位置持久化
 * 按群聊 ID + 角色 ID 存 localStorage，切换会话后恢复上次摆放。
 */
import { reactive, watch, type Ref } from 'vue'

export interface StagePosition {
  x: number
  y: number
}

const STORAGE_PREFIX = 'free_chat_stage_pos_'

function storageKey(groupId: string) {
  return `${STORAGE_PREFIX}${groupId}`
}

function loadPositions(groupId: string): Record<number, StagePosition> {
  try {
    const raw = localStorage.getItem(storageKey(groupId))
    if (!raw) return {}
    const parsed = JSON.parse(raw) as Record<string, StagePosition>
    const out: Record<number, StagePosition> = {}
    for (const [k, v] of Object.entries(parsed)) {
      const id = Number(k)
      if (!Number.isNaN(id) && v && typeof v.x === 'number' && typeof v.y === 'number') {
        out[id] = v
      }
    }
    return out
  } catch {
    return {}
  }
}

function savePositions(groupId: string, positions: Record<number, StagePosition>) {
  localStorage.setItem(storageKey(groupId), JSON.stringify(positions))
}

/** 按角色数量在舞台内生成默认散布位置 */
export function defaultStageLayout(
  count: number,
  index: number,
  stageW: number,
  stageH: number,
  cardW = 88,
  cardH = 112,
): StagePosition {
  if (count <= 0) return { x: 24, y: 24 }
  const cx = stageW / 2 - cardW / 2
  const cy = stageH * 0.38 - cardH / 2
  if (count === 1) return { x: Math.max(16, cx), y: Math.max(16, cy) }

  const angle = (index / count) * Math.PI * 2 - Math.PI / 2
  const rx = Math.max(40, stageW * 0.32 - cardW / 2)
  const ry = Math.max(30, stageH * 0.26 - cardH / 2)
  return {
    x: Math.min(stageW - cardW - 12, Math.max(12, cx + Math.cos(angle) * rx)),
    y: Math.min(stageH - cardH - 12, Math.max(12, cy + Math.sin(angle) * ry)),
  }
}

export function useStagePositions(groupId: Ref<string>) {
  const positions = reactive<Record<number, StagePosition>>({})
  let saveTimer: ReturnType<typeof setTimeout> | null = null

  function resetForGroup(id: string) {
    for (const key of Object.keys(positions)) {
      delete positions[Number(key)]
    }
    Object.assign(positions, loadPositions(id))
  }

  function setPosition(agentId: number, pos: StagePosition) {
    positions[agentId] = pos
    scheduleSave()
  }

  function getPosition(agentId: number): StagePosition | undefined {
    return positions[agentId]
  }

  function scheduleSave() {
    if (!groupId.value) return
    if (saveTimer) clearTimeout(saveTimer)
    saveTimer = setTimeout(() => {
      savePositions(groupId.value, { ...positions })
    }, 200)
  }

  watch(groupId, (id) => {
    if (id) resetForGroup(id)
  }, { immediate: true })

  return { positions, setPosition, getPosition, resetForGroup }
}
