<script setup lang="ts">
/**
 * [备份] 旧版完整 OAC UI（含摄像头/麦克风/聊天）。正式组件见 LiteAvatarPlayer.vue。
 */
import { computed } from 'vue';
import type { Agent } from '../types';

const props = defineProps<{
  agent: Agent;
  speaking?: boolean;
  immersive?: boolean;
}>();

const oacBase = (import.meta.env.VITE_OAC_URL as string) || 'http://localhost:8282';
const playerUrl = computed(() => `${oacBase.replace(/\/$/, '')}/ui/index.html`);
</script>

<template>
  <div class="liteavatar-player" :class="{ 'liteavatar-player--immersive': immersive, 'liteavatar-player--speaking': speaking }">
    <iframe
      class="liteavatar-player__frame"
      :src="playerUrl"
      title="LiteAvatar"
      allow="microphone; camera; autoplay; encrypted-media"
    />
    <div v-if="!speaking" class="liteavatar-player__idle">待机</div>
    <p class="liteavatar-player__hint">LiteAvatar · {{ agent.nickname || agent.name }}</p>
  </div>
</template>

<style scoped>
.liteavatar-player {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 280px;
  border-radius: 12px;
  overflow: hidden;
  background: #0f1115;
}
.liteavatar-player--immersive {
  min-height: 100%;
  border-radius: 0;
}
.liteavatar-player__frame {
  width: 100%;
  height: 100%;
  border: 0;
  background: #000;
}
.liteavatar-player__idle {
  position: absolute;
  left: 12px;
  bottom: 36px;
  font-size: 11px;
  color: rgba(255, 255, 255, 0.55);
  padding: 2px 8px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.35);
}
.liteavatar-player__hint {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  margin: 0;
  padding: 6px 10px;
  font-size: 11px;
  color: rgba(255, 255, 255, 0.7);
  background: linear-gradient(transparent, rgba(0, 0, 0, 0.55));
  text-align: center;
}
.liteavatar-player--speaking .liteavatar-player__idle {
  display: none;
}
</style>
