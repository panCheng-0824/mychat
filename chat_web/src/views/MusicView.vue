<script setup lang="ts">
/**
 * MusicView — 点歌台（双 Tab：在线点歌 + 本地音乐）
 */
import { ref, onMounted, onBeforeUnmount, nextTick, watch } from 'vue';
import {
  listUserMusic, createUserMusic, deleteUserMusic, updateUserMusic,
  reorderMusic, setPlayMode, getPlayMode, uploadUserMusic, uploadMusicCover, setBackground,
  type UserMusicItem,
} from '../api/userMusic';
import { toast } from '../composables/useToast';

// ── Tab ────────────────────────────────────────────────
const activeTab = ref<'online' | 'local'>('online');

// ════════════════════════════════════════════════════════
// 本地 Tab 状态
// ════════════════════════════════════════════════════════
const musicList = ref<UserMusicItem[]>([]);
const currentPlayMode = ref<'list' | 'single' | 'random'>('list');
const playModes = [
  { value: 'list' as const, label: '列表循环', desc: '按顺序播放全部' },
  { value: 'single' as const, label: '单曲循环', desc: '重复播放当前' },
  { value: 'random' as const, label: '随机播放', desc: '随机下一首' },
];
const uploadExpanded = ref(false);
const uploading = ref(false);
const saving = ref(false);
const syncSaving = ref<number | null>(null); // 正在同步到本地的歌曲 ID
const uploadedUrl = ref('');
const uploadFileName = ref('');
const formMusicName = ref('');
const formArtist = ref('');
const formLyrics = ref('');
const coverUrl = ref('');
const coverUploading = ref(false);
const coverFileName = ref('');
const uploadError = ref('');
const dragId = ref<number | null>(null);
// ── 编辑弹窗 ──
const showEditModal = ref(false);
const editSong = ref<UserMusicItem | null>(null);
const editCoverUrl = ref('');
const editCoverUploading = ref(false);
const editFormMusicName = ref('');
const editFormArtist = ref('');
const editFormLyrics = ref('');
const editSaving = ref(false);
const editError = ref('');

// ════════════════════════════════════════════════════════
// 共享播放器 — 供在线和本地两个 Tab 共用
// ════════════════════════════════════════════════════════
let sharedPlayTrack: ((track: any, index: number) => void) | null = null;
let sharedAudioEl: HTMLAudioElement | null = null;
let sharedParseLRC: ((txt: string) => any[]) | null = null;
let sharedRenderLyrics: (() => void) | null = null;
let sharedUpdateLyrics: ((time: number) => void) | null = null;
let sharedShowToast: ((msg: string) => void) | null = null;
let sharedGetState: (() => any) | null = null;
let sharedSetTrack: ((track: any) => void) | null = null;

// 当前播放来源：用于切换 Tab 时隔离音乐
let currentLocalIndex = -1;

// ════════════════════════════════════════════════════════
// 在线 Tab — 点歌台引擎（纯 JS，非响应式）
// ════════════════════════════════════════════════════════
const onlineReady = ref(false);
let onlineCleanup: (() => void) | null = null;

// ── 本地方法 ──
async function loadData() {
  try {
    const [list, mode] = await Promise.all([listUserMusic(), getPlayMode()]);
    musicList.value = list;
    currentPlayMode.value = mode;
  } catch (e) { /* ignore */ }
}
function resetForm() { uploadedUrl.value = ''; uploadFileName.value = ''; formMusicName.value = ''; formArtist.value = ''; formLyrics.value = ''; coverUrl.value = ''; coverFileName.value = ''; uploadError.value = ''; }

/** 判断 musicUrl 是否为在线地址（非本地 MinIO） */
function isOnlineMusic(song: UserMusicItem): boolean {
  const url = (song.musicUrl || '').trim();
  if (!url) return false;
  // 本地 MinIO 地址通常以 current origin 或 /mychat-files/ 开头
  const origin = window.location.origin;
  if (url.startsWith(origin) || url.startsWith('/') || url.includes('/mychat-files/')) return false;
  // 相对路径也算本地
  if (!url.startsWith('http')) return false;
  return true;
}

/** 将通过在线地址的音乐拉取到本地 MinIO */
async function syncSongToLocal(song: UserMusicItem) {
  if (syncSaving.value) return;
  syncSaving.value = song.id;
  try {
    let downloadUrl = song.musicUrl;

    // QQ 音乐：vkey 有时效性，先通过后端 API 获取新地址
    const sourceUid = song.sourceUid || '';
    if (sourceUid.startsWith('qq-')) {
      const mid = sourceUid.replace('qq-', '');
      console.log('[同步] 解析 QQ 新地址: mid=' + mid);
      const rr = await fetch(`/api/proxy/resolve-qq?mid=${encodeURIComponent(mid)}`);
      const rj = await rr.json();
      if (rj.code === 200 && rj.data?.audioUrl) {
        downloadUrl = rj.data.audioUrl;
        console.log('[同步] 获取到新地址:', downloadUrl);
      } else {
        console.warn('[同步] 解析 QQ 地址失败，尝试用原地址:', rj.message || rj);
      }
    }

    const encoded = btoa(downloadUrl).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    const res = await fetch(`/api/proxy/fetch?url=${encodeURIComponent(encoded)}`);
    if (!res.ok) {
      let errMsg = `下载失败: ${res.status}`;
      try { const ej = await res.json(); if (ej.error) errMsg += ' - ' + ej.error; } catch (_) {}
      throw new Error(errMsg);
    }
    const blob = await res.blob();
    if (blob.size === 0) throw new Error('下载的音频为空');
    const ext = (blob.type === 'audio/mpeg' ? 'mp3' :
                 blob.type === 'audio/mp4' || blob.type === 'audio/x-m4a' ? 'm4a' :
                 blob.type === 'audio/flac' || blob.type === 'audio/x-flac' ? 'flac' :
                 blob.type === 'audio/ogg' ? 'ogg' :
                 blob.type === 'audio/wav' ? 'wav' : 'mp3');
    const file = new File([blob], `song.${ext}`, { type: blob.type });
    const newUrl = await uploadUserMusic(file);
    await updateUserMusic(song.id, { musicUrl: newUrl });
    song.musicUrl = newUrl;
    console.log('[同步] 已拉取到本地 MinIO:', song.musicName, newUrl);
  } catch (e: any) {
    console.error('[同步] 失败:', song.musicName, e.message || e);
    toast.error('同步失败: ' + (e.message || '未知错误'));
  } finally {
    syncSaving.value = null;
  }
}

async function onFileChange(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]; if (!file) return;
  uploadError.value = ''; uploading.value = true;
  try { const url = await uploadUserMusic(file); uploadedUrl.value = url; uploadFileName.value = file.name; if (!formMusicName.value) formMusicName.value = file.name.replace(/\.[^.]+$/, ''); }
  catch (err: any) { uploadError.value = err.message || '上传失败'; }
  finally { uploading.value = false; (e.target as HTMLInputElement).value = ''; }
}
async function onCoverChange(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]; if (!file) return;
  coverUploading.value = true;
  try { const url = await uploadMusicCover(file); coverUrl.value = url; coverFileName.value = file.name; }
  catch (err: any) { uploadError.value = err.message || '封面上传失败'; }
  finally { coverUploading.value = false; (e.target as HTMLInputElement).value = ''; }
}
async function submitAdd() {
  if (!formMusicName.value.trim() || !uploadedUrl.value) return;
  uploadError.value = ''; saving.value = true;
  try { await createUserMusic({ musicName: formMusicName.value.trim(), artist: formArtist.value.trim(), musicUrl: uploadedUrl.value, lyrics: formLyrics.value.trim(), coverUrl: coverUrl.value }); uploadExpanded.value = false; resetForm(); await loadData(); document.dispatchEvent(new CustomEvent('music-changed')); }
  catch (err: any) { uploadError.value = err.message || '添加失败'; }
  finally { saving.value = false; }
}
async function confirmDelete(song: UserMusicItem) { try { await deleteUserMusic(song.id); musicList.value = musicList.value.filter(s => s.id !== song.id); document.dispatchEvent(new CustomEvent('music-changed')); } catch (e) { /* ignore */ } }

/** 切换背景音乐 */
async function toggleBackground(song: UserMusicItem) {
  try {
    const newVal = !song.background;
    await setBackground(song.id, newVal);
    song.background = newVal;
    document.dispatchEvent(new CustomEvent('music-changed'));
  } catch (e) { /* ignore */ }
}

// ── 编辑本地歌曲（弹窗） ──
function startEdit(song: UserMusicItem) {
  editSong.value = song;
  editCoverUrl.value = song.coverUrl || '';
  editFormMusicName.value = song.musicName;
  editFormArtist.value = song.artist;
  editFormLyrics.value = song.lyrics;
  editError.value = '';
  showEditModal.value = true;
}
function cancelEdit() {
  showEditModal.value = false;
  editSong.value = null;
  editCoverUrl.value = '';
  editFormMusicName.value = '';
  editFormArtist.value = '';
  editFormLyrics.value = '';
  editError.value = '';
}
async function onEditCoverChange(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]; if (!file) return;
  editCoverUploading.value = true;
  try { const url = await uploadMusicCover(file); editCoverUrl.value = url; }
  catch (err: any) { editError.value = err.message || '封面上传失败'; }
  finally { editCoverUploading.value = false; (e.target as HTMLInputElement).value = ''; }
}
async function submitEdit() {
  const song = editSong.value; if (!song || !editFormMusicName.value.trim()) return;
  editSaving.value = true; editError.value = '';
  try {
    await updateUserMusic(song.id, {
      musicName: editFormMusicName.value.trim(),
      artist: editFormArtist.value.trim(),
      lyrics: editFormLyrics.value.trim(),
      coverUrl: editCoverUrl.value,
    });
    song.musicName = editFormMusicName.value.trim();
    song.artist = editFormArtist.value.trim();
    song.lyrics = editFormLyrics.value.trim();
    song.coverUrl = editCoverUrl.value;
    cancelEdit();
    document.dispatchEvent(new CustomEvent('music-changed'));
  } catch (err: any) { editError.value = err.message || '保存失败'; }
  finally { editSaving.value = false; }
}

function onDragStart(song: UserMusicItem) { dragId.value = song.id; }
function onDragEnd() { dragId.value = null; }
async function onDrop(target: UserMusicItem) {
  const sid = dragId.value; if (!sid || sid === target.id) return;
  const list = [...musicList.value]; const si = list.findIndex(s => s.id === sid); const ti = list.findIndex(s => s.id === target.id);
  if (si < 0 || ti < 0) return; const [m] = list.splice(si, 1); list.splice(ti, 0, m); musicList.value = list;
  try { await reorderMusic(list.map(s => s.id)); } catch (e) { /* ignore */ }
  dragId.value = null; document.dispatchEvent(new CustomEvent('music-changed'));
}
async function onSetPlayMode(mode: 'list' | 'single' | 'random') { try { await setPlayMode(mode); currentPlayMode.value = mode; document.dispatchEvent(new CustomEvent('music-changed')); } catch (e) { /* ignore */ } }

// ── 在线引擎初始化 ──
function initOnlinePlayer() {
  const $ = (id: string) => document.querySelector(`#online-${id}`) as HTMLElement | null;

  // 等待 DOM 渲染完成
  nextTick(() => {
    const container = document.getElementById('online-panel');
    if (!container) return;

    // 避免重复初始化
    if (onlineReady.value) return;

    const state = {
      enabledSources: { netease: true, qq: true, kuwo: true } as Record<string, boolean>,
      perSourceLimit: 10,
      perSourceCurrentLimit: { netease: 10, qq: 10, kuwo: 10 } as Record<string, number>,
      perSourcePage: { netease: 1, qq: 1, kuwo: 1 } as Record<string, number>,
      searchKeyword: '', searchResults: [] as any[], trackMap: new Map<string, any>(),
      favorites: [] as any[],
      currentTrack: null as any, playIndex: -1, isPlaying: false,
      lyricLines: [] as { time: number; text: string }[], currentLyricIndex: -1,
      searchInProgress: false, noMoreResults: false,
    };
    // 歌词滚轮：用户手动滚动时临时禁用自动跟随
    let userScrolling = false;
    let scrollTimeout: ReturnType<typeof setTimeout> | null = null;
    // 用 sourceUid 去重：同一首在线歌曲不会重复收藏
    const syncedSet = new Set<string>();
    musicList.value.forEach((m: UserMusicItem) => { if (m.sourceUid) syncedSet.add(m.sourceUid); });

    let audioLevel = 0;
    const audioEl = document.getElementById('online-audio') as HTMLAudioElement | null;

    function showToast(msg: string) {
      const toast = document.getElementById('online-toast'); if (!toast) return;
      toast.textContent = msg; toast.classList.add('show');
      setTimeout(() => toast.classList.remove('show'), 2000);
    }

    /** 通过后端代理下载外部资源（绕过 CORS） */
    async function proxyFetch(externalUrl: string): Promise<Response> {
      const encoded = btoa(externalUrl).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
      return fetch(`/api/proxy/fetch?url=${encodeURIComponent(encoded)}`);
    }

    function formatTime(sec: number) {
      if (!isFinite(sec) || sec < 0) sec = 0;
      return String(Math.floor(sec / 60)).padStart(2, '0') + ':' + String(Math.floor(sec % 60)).padStart(2, '0');
    }

    function getInterleaved() {
      const grouped: Record<string, any[]> = { netease: [], qq: [], kuwo: [] };
      state.searchResults.forEach((t: any) => { if (grouped[t.source]) grouped[t.source].push(t); });
      Object.keys(grouped).forEach(k => grouped[k].sort((a: any, b: any) => (a.displayIndex || 0) - (b.displayIndex || 0)));
      const out: any[] = []; const idx: Record<string, number> = { netease: 0, qq: 0, kuwo: 0 }; let added = true;
      while (added) { added = false; for (const s of ['netease', 'qq', 'kuwo']) { const arr = grouped[s]; if (arr && idx[s] < arr.length) { out.push(arr[idx[s]]); idx[s]++; added = true; } } }
      return out;
    }

    function inferQuality(url: string) { if (!url) return { tag: null, label: '' }; const ext = (url.split('?')[0].split('.').pop() || '').toLowerCase(); return ['flac', 'wav', 'ape', 'alac', 'aiff'].includes(ext) ? { tag: 'lossless', label: 'LOSSLESS' } : { tag: '320k', label: '320K' }; }

    async function searchNetease(kw: string, page: number, num: number) {
      let added = 0;
      try {
        const r = await fetch(`https://api.vkeys.cn/v2/music/netease?word=${encodeURIComponent(kw)}&page=${page}&num=${num}`);
        const j = await r.json(); if (j.code !== 200 || !Array.isArray(j.data)) return 0;
        j.data.forEach((it: any, idx: number) => {
          const uid = `netease-${it.id}`; if (state.trackMap.has(uid)) return;
          state.trackMap.set(uid, { uid, source: 'netease', displayIndex: (Math.max(1, page) - 1) * Math.max(1, num) + (idx + 1), keyword: kw, songid: it.id, title: it.song || '', artist: it.singer || '', album: it.album || '', cover: it.cover || null, audioUrl: null, lrc: null, lrcUrl: null, detailsLoaded: false, quality: null, qualityLabel: null });
          state.searchResults.push(state.trackMap.get(uid)); added++;
        });
      } catch (e) { /* ignore */ }
      return added;
    }

    async function searchQQ(kw: string, limit: number) {
      let added = 0;
      try {
        const r = await fetch(`https://tang.api.s01s.cn/music_open_api.php?msg=${encodeURIComponent(kw)}&type=json`);
        const j = await r.json(); const data = Array.isArray(j) ? j : (Array.isArray(j?.data) ? j.data : []); if (!data.length) return 0;
        data.slice(0, limit).forEach((it: any, idx: number) => {
          const mid = it.song_mid; if (!mid) return; const uid = `qq-${mid}`; if (state.trackMap.has(uid)) return;
          state.trackMap.set(uid, { uid, source: 'qq', displayIndex: idx + 1, keyword: kw, qqSearchKey: kw, qqIndex: idx + 1, qqId: mid, songid: mid, songMid: mid, title: it.song_title || '', artist: it.singer_name || '', album: '', cover: null, audioUrl: null, lrc: null, lrcUrl: null, detailsLoaded: false, quality: null, qualityLabel: null, pay: it.pay || null });
          state.searchResults.push(state.trackMap.get(uid)); added++;
        });
      } catch (e) { /* ignore */ }
      return added;
    }

    async function searchKuwo(kw: string, limit: number) {
      let added = 0;
      try {
        const r = await fetch(`https://kw-api.cenguigui.cn/?name=${encodeURIComponent(kw)}&page=1&limit=${limit}`);
        const j = await r.json(); if (j.code !== 200 || !Array.isArray(j.data)) return 0;
        j.data.forEach((it: any, idx: number) => {
          const uid = `kuwo-${it.rid}`; if (state.trackMap.has(uid)) return;
          state.trackMap.set(uid, { uid, source: 'kuwo', displayIndex: idx + 1, keyword: kw, songid: it.rid, title: it.name || '', artist: it.artist || '', album: it.album || '', cover: it.pic || null, audioUrl: null, lrc: null, lrcUrl: null, detailsLoaded: false, quality: null, qualityLabel: null });
          state.searchResults.push(state.trackMap.get(uid)); added++;
        });
      } catch (e) { /* ignore */ }
      return added;
    }

    async function searchAll(reset: boolean) {
      if (!state.searchKeyword) { showToast('请输入搜索关键词'); return; }
      const enabled = Object.keys(state.enabledSources).filter(k => state.enabledSources[k]);
      if (!enabled.length) { showToast('请至少选择一个音乐源'); return; }
      state.searchInProgress = true;
      const status = $('search-status'); if (status) status.textContent = '搜索中…';
      if (reset) {
        Object.keys(state.perSourceCurrentLimit).forEach(k => state.perSourceCurrentLimit[k] = state.perSourceLimit);
        Object.keys(state.perSourcePage).forEach(k => state.perSourcePage[k] = 1);
        state.searchResults = []; state.trackMap.clear(); state.noMoreResults = false;
      }
      const kw = state.searchKeyword; const tasks: Promise<number>[] = [];
      for (const s of enabled) {
        if (s === 'netease') tasks.push(searchNetease(kw, state.perSourcePage.netease || 1, state.perSourceLimit));
        if (s === 'qq') tasks.push(searchQQ(kw, state.perSourceCurrentLimit[s] || state.perSourceLimit));
        if (s === 'kuwo') tasks.push(searchKuwo(kw, state.perSourceCurrentLimit[s] || state.perSourceLimit));
      }
      try { await Promise.all(tasks); } catch (e) { /* ignore */ }
      state.searchInProgress = false; if (status) status.textContent = '搜索完成';
      const cnt = $('search-count'); if (cnt) cnt.textContent = String(state.searchResults.length);
      renderMiniList();
      if (!state.currentTrack && state.searchResults.length) playFromList(0);
      if (!reset && !state.searchResults.length) { state.noMoreResults = true; showToast('没有更多结果啦'); }
    }

    function renderMiniList() {
      const wrap = $('search-mini-list'); if (!wrap) return; wrap.innerHTML = '';
      getInterleaved().forEach((track, i) => {
        const item = document.createElement('div'); item.className = 'online-mini-item';
        item.innerHTML = `<div class="online-mini-meta"><div class="online-mini-title">${track.title || 'Unknown'}</div><div class="online-mini-artist">${track.artist || ''}</div></div><div class="online-mini-right"><div class="online-mini-badge">#${i + 1}</div><div class="online-mini-src"><span class="src-dot src-${track.source}"></span><span>${track.source === 'netease' ? '网易云' : track.source === 'qq' ? 'QQ' : '酷我'}</span></div></div>`;
        item.addEventListener('click', () => { const vis = getInterleaved(); const idx = vis.findIndex((x: any) => x.uid === track.uid); playFromList(idx); });
        wrap.appendChild(item);
      });
    }

    async function fetchDetails(track: any) {
      if (track.detailsLoaded && track.audioUrl && (track.lrc || !track.lrcUrl)) return;
      const status = $('player-status'); if (status) status.textContent = '加载中…';
      try {
        if (track.source === 'netease') {
          const r = await fetch(`https://api.qijieya.cn/meting/?type=song&id=${track.songid}`); const j = await r.json();
          if (Array.isArray(j) && j.length) { const d = j[0] || {}; track.title = d.name || track.title; track.artist = d.artist || track.artist; track.audioUrl = d.url || track.audioUrl; track.cover = d.pic || d.cover || d.picUrl || track.cover; if (track.audioUrl) { const q = inferQuality(track.audioUrl); track.quality = q.tag; track.qualityLabel = q.label; } }
          try { const lr = await fetch(`https://api.vkeys.cn/v2/music/netease/lyric?id=${track.songid}`); const lj = await lr.json(); if (lj?.code === 200 && lj?.data) track.lrc = lj.data.lrc || null; } catch (e) { /* ignore */ }
        } else if (track.source === 'kuwo') {
          const r = await fetch(`https://kw-api.cenguigui.cn/?id=${track.songid}&type=song&level=zp&format=json`); const j = await r.json();
          if (j?.code === 200 && j?.data) { const d = j.data; track.title = d.name || track.title; track.artist = d.artist || track.artist; track.album = d.album || track.album; track.cover = d.pic || track.cover; track.audioUrl = d.url || track.audioUrl; track.lrc = d.lyric || null; if (track.audioUrl) { const q = inferQuality(track.audioUrl); track.quality = q.tag; track.qualityLabel = q.label; } }
        } else {
          const msg = (track.qqSearchKey || track.keyword || '').trim() || ((track.title || '') + ' ' + (track.artist || '')).trim();
          const r = await fetch(`https://tang.api.s01s.cn/music_open_api.php?msg=${encodeURIComponent(msg)}&type=json&mid=${track.qqId || track.songMid || track.songid}`);
          const d = await r.json(); if (d?.song_mid) {
            track.title = d.song_title || d.song_name || track.title; track.artist = d.singer_name || track.artist; track.cover = d.album_pic || d.pic || d.cover || d.singer_pic || track.cover; track.lrc = d.song_lyric || d.lyric || track.lrc;
            const best = d.song_play_url_sq || d.song_play_url_pq || d.song_play_url_hq || d.song_play_url_standard || d.song_play_url || null;
            track.audioUrl = best || track.audioUrl; if (track.audioUrl) { const q = inferQuality(track.audioUrl); track.quality = q.tag; track.qualityLabel = q.label; }
          }
        }
        track.detailsLoaded = true;
      } catch (e) { /* ignore */ }
    }

    function parseLRC(txt: string) {
      if (!txt) return [];
      const out: { time: number; text: string }[] = [];
      const reg = /\[(\d{1,2}):(\d{1,2})(?:\.(\d{1,3}))?\]/;
      txt.split(/\r?\n/).forEach(line => {
        const m = reg.exec(line); if (!m) return;
        const min = parseInt(m[1], 10) || 0; const sec = parseInt(m[2], 10) || 0;
        const ms = m[3] ? parseInt(m[3].padEnd(3, '0'), 10) : 0;
        const text = line.replace(reg, '').trim(); if (text) out.push({ time: min * 60 + sec + ms / 1000, text });
      });
      return out.sort((a, b) => a.time - b.time);
    }

    function renderLyrics() {
      const wrap = $('lyrics-inner'); if (!wrap) return; wrap.innerHTML = ''; state.currentLyricIndex = -1;
      const tl = document.createElement('div'); tl.className = 'online-lyric-title';
      tl.textContent = state.currentTrack ? ((state.currentTrack.title || '') + (state.currentTrack.artist ? ' — ' + state.currentTrack.artist : '')) : '';
      wrap.appendChild(tl);
      if (!state.lyricLines.length) { const e = document.createElement('div'); e.className = 'online-lyric-empty'; e.textContent = '暂无歌词'; wrap.appendChild(e); return; }
      state.lyricLines.forEach((ln, i) => { const d = document.createElement('div'); d.className = 'online-lyric-line'; d.dataset.index = String(i); d.textContent = ln.text; wrap.appendChild(d); });
    }

    function updateLyrics(time: number) {
      const lines = state.lyricLines; if (!lines.length) return;
      let idx = state.currentLyricIndex;
      if (idx < 0 || idx >= lines.length || time < lines[idx].time || (idx + 1 < lines.length && time >= lines[idx + 1].time)) {
        idx = lines.findIndex((l, i) => { const nxt = lines[i + 1]; return nxt ? (time >= l.time - 0.05 && time < nxt.time - 0.05) : time >= l.time - 0.05; });
      }
      if (idx < 0 || idx === state.currentLyricIndex) return;
      state.currentLyricIndex = idx;
      const wrap = $('lyrics-inner'); if (!wrap) return;
      wrap.querySelectorAll('.online-lyric-line.active').forEach(el => el.classList.remove('active'));
      const act = wrap.querySelector(`.online-lyric-line[data-index="${idx}"]`) as HTMLElement | null;
      if (act) {
        act.classList.add('active');
        // 用户手动滚轮时跳过自动跟随，避免冲突
        if (!userScrolling) act.scrollIntoView({ block: 'center', behavior: 'smooth' });
      }
    }

    // 收藏状态（与 playTrack 同级作用域，供 playTrack 和 setupEvents 共享）
    let favSyncing = false;
    let favBtn: HTMLElement | null = null;
    let updateFavBtnState: (track: any) => void = () => {};
    // 延迟初始化（DOM 就绪后赋值）
    favBtn = $('fav-btn');
    updateFavBtnState = (track: any) => {
      if (!favBtn || !track) return;
      const isLocal = syncedSet.has(track.uid);
      favBtn.classList.toggle('fav-synced', isLocal);
      favBtn.classList.toggle('fav-syncing', favSyncing);
      favBtn.title = isLocal ? '已在本地' : favSyncing ? '同步中…' : '收藏到本地';
    };

    async function playTrack(track: any, index: number) {
      if (!track) return; state.currentTrack = track; state.playIndex = index;
      function applyUI() {
        const tt = $('track-title'); if (tt) tt.textContent = track.title || '';
        const ta = $('track-artist'); if (ta) ta.textContent = track.artist || '';
        const sp = $('track-source-pill');
        if (sp) {
          if (track.source === 'local') {
            sp.style.display = 'inline-flex';
            sp.className = 'online-source-pill src-local';
            sp.textContent = '本地';
          } else {
            sp.style.display = 'inline-flex';
            sp.className = 'online-source-pill src-' + track.source;
            sp.textContent = track.source === 'netease' ? '网易云' : track.source === 'qq' ? 'QQ音乐' : '酷我';
          }
        }
        const tp = $('track-quality-pill'); if (tp) { tp.style.display = track.qualityLabel ? 'inline-block' : 'none'; if (track.qualityLabel) tp.textContent = track.qualityLabel; }
        const ci = document.getElementById('online-cover-img') as HTMLImageElement | null;
        const cp = document.getElementById('online-cover-placeholder');
        if (ci && cp) { if (track.cover) { ci.src = track.cover; ci.style.display = 'block'; cp.style.display = 'none'; } else { ci.style.display = 'none'; cp.style.display = 'flex'; } }
        // 本地歌曲：隐藏收藏按钮，下载按钮保留（从 MinIO 下载）
        const fb = $('fav-btn'); if (fb) fb.style.display = track.source === 'local' ? 'none' : '';
        // 下载按钮始终可见（在线走代理，本地下 MinIO）
        // const db = $('download-btn'); if (db) db.style.display = track.source === 'local' ? 'none' : '';
      }
      const status = $('player-status'); if (status) status.textContent = '加载中…'; applyUI(); updateFavBtnState(track);
      state.lyricLines = track.lrc ? parseLRC(track.lrc) : []; renderLyrics();
      try {
        await fetchDetails(track); applyUI();
        state.lyricLines = track.lrc ? parseLRC(track.lrc) : []; renderLyrics();
        if (!track.audioUrl) { showToast('播放失败，无可用音源'); if (status) status.textContent = '空闲'; return; }
        if (audioEl) { audioEl.src = track.audioUrl; await audioEl.play(); }
        state.isPlaying = true;
        const pb = $('play-btn'); if (pb) pb.textContent = '⏸';
        if (status) status.textContent = '播放中';
      } catch (e) { showToast('播放失败'); if (status) status.textContent = '空闲'; }
      renderMiniList();
    }

    function playFromList(index: number) { const list = getInterleaved(); if (!list.length) return; if (index < 0) index = list.length - 1; if (index >= list.length) index = 0; playTrack(list[index], index); }
    /** 下一首/上一首：根据当前 Tab 使用对应列表 */
    function playNext(dir?: string) {
      if (activeTab.value === 'local') {
        const list = musicList.value;
        if (!list.length) return;
        let idx = currentLocalIndex;
        if (idx < 0 || idx >= list.length) idx = 0;
        idx = (idx + (dir === 'prev' ? -1 : 1) + list.length) % list.length;
        playLocalTrack(list[idx]);
        return;
      }
      // 在线 Tab：使用搜索结果列表
      const list = getInterleaved();
      if (!list.length) return;
      let idx = state.playIndex;
      if (idx < 0) idx = 0;
      idx = (idx + (dir === 'prev' ? -1 : 1) + list.length) % list.length;
      playFromList(idx);
    }
    function togglePlay() { if (!audioEl || !audioEl.src) return; if (state.isPlaying) audioEl.pause(); else audioEl.play().catch(() => { }); }

    function handleDownload() {
      const tr = state.currentTrack; if (!tr?.audioUrl) { showToast('还没加载完，稍后再试'); return; }
      showToast('下载中…');
      const ext = (tr.audioUrl.split('.').pop()?.split('?')[0] || 'mp3').toLowerCase();
      const fn = (tr.title || 'song') + ' - ' + (tr.artist || '') + '.' + ext;
      // 本地歌曲直连 MinIO；在线歌曲走代理（避免 CORS）
      const downloadUrl = tr.source === 'local'
        ? tr.audioUrl
        : `/api/proxy/fetch?url=${encodeURIComponent(btoa(tr.audioUrl).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''))}`;
      fetch(downloadUrl).then(r => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        return r.blob();
      }).then(blob => {
        if (blob.size === 0) throw new Error('下载的文件为空');
        const u = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = u; a.download = fn; a.click();
        URL.revokeObjectURL(u);
        showToast('下载完成！');
      }).catch((err: any) => {
        console.warn('[下载] 失败:', err?.message || err);
        // 兜底：直接打开链接
        const a = document.createElement('a');
        a.href = downloadUrl; a.target = '_blank'; a.download = fn; a.click();
        showToast('下载完成！');
      });
    }

    function setupParticles() {
      const canvas = document.getElementById('online-bg-canvas') as HTMLCanvasElement | null;
      if (!canvas) return;
      const ctx = canvas.getContext('2d'); if (!ctx) return;
      const container = document.getElementById('online-panel');
      function resize() {
        if (!container) return;
        const rect = container.getBoundingClientRect();
        const dpr = window.devicePixelRatio || 1;
        canvas.width = rect.width * dpr; canvas.height = rect.height * dpr;
        canvas.style.width = rect.width + 'px'; canvas.style.height = rect.height + 'px';
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      }
      resize(); window.addEventListener('resize', resize);
      const parts: any[] = []; const N = 60;
      for (let i = 0; i < N; i++) parts.push({ x: Math.random() * (canvas.width / (window.devicePixelRatio || 1)), y: Math.random() * (canvas.height / (window.devicePixelRatio || 1)), vx: (Math.random() - 0.5) * 0.35, vy: (Math.random() - 0.5) * 0.35, r: 1 + Math.random() * 2, a: 0.2 + Math.random() * 0.25 });
      let mouse = { x: 300, y: 200 };
      container.addEventListener('mousemove', e => { const r = container.getBoundingClientRect(); mouse.x = e.clientX - r.left; mouse.y = e.clientY - r.top; });
      function tick() {
        if (!container) return;
        const w = canvas.width / (window.devicePixelRatio || 1); const h = canvas.height / (window.devicePixelRatio || 1);
        ctx.clearRect(0, 0, w, h);
        const pulse = 1 + audioLevel * 2;
        const accentRgb = getComputedStyle(document.documentElement).getPropertyValue('--accent-rgb').trim() || '124, 92, 252';
        for (const p of parts) {
          p.x += p.vx; p.y += p.vy; if (p.x < -20) p.x = w + 20; if (p.x > w + 20) p.x = -20; if (p.y < -20) p.y = h + 20; if (p.y > h + 20) p.y = -20;
          const dx = p.x - mouse.x, dy = p.y - mouse.y, dist = Math.sqrt(dx * dx + dy * dy), push = Math.max(0, 120 - dist) / 120;
          p.x += dx * 0.008 * push; p.y += dy * 0.008 * push;
          ctx.beginPath(); ctx.arc(p.x, p.y, p.r * pulse, 0, Math.PI * 2);
          ctx.fillStyle = `rgba(${accentRgb}, ${p.a})`; ctx.fill();
        }
        ctx.lineWidth = 0.4;
        for (let i = 0; i < parts.length; i++) {
          for (let j = i + 1; j < parts.length; j++) {
            const a = parts[i], b = parts[j], dx = a.x - b.x, dy = a.y - b.y, d = Math.sqrt(dx * dx + dy * dy);
            if (d < 90) { ctx.beginPath(); ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.strokeStyle = `rgba(${accentRgb}, ${0.08 * (1 - d / 90) * (0.5 + audioLevel)})`; ctx.stroke(); }
          }
        }
        requestAnimationFrame(tick);
      }
      tick();
    }

    // 绑定事件
    function setupEvents() {
      const si = $('search-input'); const sb = $('search-btn');
      if (sb) sb.addEventListener('click', () => { state.searchKeyword = (si as HTMLInputElement)?.value?.trim() || ''; state.noMoreResults = false; searchAll(true); });
      if (si) si.addEventListener('keydown', (e: Event) => { if ((e as KeyboardEvent).key === 'Enter') { state.searchKeyword = (si as HTMLInputElement).value.trim(); state.noMoreResults = false; searchAll(true); } });
      document.querySelectorAll('.online-source-chip input').forEach(cb => cb.addEventListener('change', function () { const el = this as HTMLInputElement; state.enabledSources[el.dataset.source || ''] = el.checked; }));
      const ls = $('limit-select') as HTMLSelectElement | null; if (ls) ls.addEventListener('change', () => { state.perSourceLimit = parseInt(ls.value, 10) || 10; });
      const lm = $('load-more-btn'); if (lm) lm.addEventListener('click', () => {
        const enabled = Object.keys(state.enabledSources).filter(k => state.enabledSources[k]);
        enabled.forEach(s => { if (s === 'netease') state.perSourcePage.netease = (state.perSourcePage.netease || 1) + 1; else state.perSourceCurrentLimit[s] = (state.perSourceCurrentLimit[s] || state.perSourceLimit) + state.perSourceLimit; });
        state.noMoreResults = false; searchAll(false);
      });
      $('play-btn')?.addEventListener('click', togglePlay);
      $('prev-btn')?.addEventListener('click', () => playNext('prev'));
      $('next-btn')?.addEventListener('click', () => playNext('next'));
      $('download-btn')?.addEventListener('click', handleDownload);

      // 歌词滚轮：用户手动滚动时暂停自动跟随，停止滚动 2 秒后恢复
      const lyricsWrap = document.getElementById('online-lyrics-container');
      if (lyricsWrap) {
        const onUserScroll = () => {
          userScrolling = true;
          if (scrollTimeout) clearTimeout(scrollTimeout);
          scrollTimeout = setTimeout(() => { userScrolling = false; }, 2000);
        };
        lyricsWrap.addEventListener('wheel', onUserScroll, { passive: true });
        lyricsWrap.addEventListener('touchmove', onUserScroll, { passive: true });
      }

      // 收藏 = 同步到本地音乐库
      $('fav-btn')?.addEventListener('click', async () => {
        const tr = state.currentTrack; if (!tr || favSyncing) return;
        // 通过 uid 去重（source_uid 字段，跨 URL 可靠）
        if (syncedSet.has(tr.uid)) {
          showToast('已在本地音乐中');
          return;
        }
        // 开始同步
        favSyncing = true; updateFavBtnState(tr);
        try {
          // 并行：下载封面图 + 下载音频文件
          let coverUrl = '';
          let musicUrl = tr.audioUrl || '';

          // 封面图：通过后端代理下载（绕过 CORS）
          if (tr.cover) {
            try {
              const imgRes = await proxyFetch(tr.cover);
              if (imgRes.ok) {
                const blob = await imgRes.blob();
                const ext = (blob.type === 'image/png' ? 'png' : blob.type === 'image/webp' ? 'webp' : 'jpg');
                const file = new File([blob], `cover.${ext}`, { type: blob.type });
                coverUrl = await uploadMusicCover(file);
                console.log('[收藏] 封面已上传到 MinIO:', coverUrl);
              }
            } catch (e: any) {
              console.warn('[收藏] 封面下载/上传失败:', e?.message || e);
            }
          }

          // 音频文件：通过后端代理下载（绕过 CORS）
          if (tr.audioUrl) {
            try {
              const audioRes = await proxyFetch(tr.audioUrl);
              if (audioRes.ok) {
                const blob = await audioRes.blob();
                if (blob.size === 0) {
                  console.warn('[收藏] 代理下载返回空数据:', tr.audioUrl);
                  throw new Error('下载的音频为空');
                }
                const ext = (blob.type === 'audio/mpeg' ? 'mp3' :
                           blob.type === 'audio/mp4' || blob.type === 'audio/x-m4a' ? 'm4a' :
                           blob.type === 'audio/flac' || blob.type === 'audio/x-flac' ? 'flac' :
                           blob.type === 'audio/ogg' ? 'ogg' :
                           blob.type === 'audio/wav' ? 'wav' : 'mp3');
                const file = new File([blob], `song.${ext}`, { type: blob.type });
                musicUrl = await uploadUserMusic(file);
                console.log('[收藏] 音频已上传到 MinIO:', musicUrl);
              } else {
                console.warn('[收藏] 代理下载返回非 200:', audioRes.status, tr.audioUrl);
              }
            } catch (e: any) {
              // 下载或上传失败：保留原始在线 URL（但会弹 toast 提示）
              console.warn('[收藏] 音频下载/上传失败，保留在线 URL:', e?.message || e, tr.audioUrl);
              if (e?.message?.includes('503') || e?.message?.includes('MinIO')) {
                showToast('⚠️ MinIO 未启动，音频将保留在线链接');
              }
            }
          }

          await createUserMusic({
            musicName: tr.title || '未知歌曲',
            artist: tr.artist || '',
            musicUrl: musicUrl,
            lyrics: tr.lrc || '',
            coverUrl: coverUrl,
            sourceUid: tr.uid,
          });
          syncedSet.add(tr.uid);
          showToast('已同步到本地音乐');
          // 刷新本地 Tab 的数据
          loadData();
          document.dispatchEvent(new CustomEvent('music-changed'));
        } catch (err: any) {
          showToast(err.message || '同步失败');
        } finally {
          favSyncing = false; updateFavBtnState(tr);
        }
      });
      const vs = $('volume-slider') as HTMLInputElement | null; if (vs) vs.addEventListener('input', () => { if (audioEl) audioEl.volume = parseFloat(vs.value); });
      if (audioEl) {
        audioEl.addEventListener('timeupdate', () => {
          const cur = audioEl.currentTime || 0, dur = audioEl.duration || 0;
          const ct = $('current-time'); if (ct) ct.textContent = formatTime(cur);
          const tt = $('total-time'); if (tt) tt.textContent = formatTime(dur || 0);
          if (dur > 0) {
            const r = cur / dur; const pb = $('progress-bar') as HTMLElement | null; const ph = $('progress-handle') as HTMLElement | null;
            if (pb) pb.style.transform = `scaleX(${r})`;
            const pw = $('progress-bar-wrapper'); if (ph && pw) ph.style.left = (pw.clientWidth * r) + 'px';
          }
          audioLevel = 0.3 + 0.7 * Math.abs(Math.sin(cur * 2.3)) * (audioEl.volume || 1);
          updateLyrics(cur);
        });
        audioEl.addEventListener('play', () => { state.isPlaying = true; const pb = $('play-btn'); if (pb) pb.textContent = '⏸'; const ps = $('player-status'); if (ps) ps.textContent = '播放中'; });
        audioEl.addEventListener('pause', () => { state.isPlaying = false; const pb = $('play-btn'); if (pb) pb.textContent = '▶'; const ps = $('player-status'); if (ps) ps.textContent = '已暂停'; audioLevel = 0; });
        audioEl.addEventListener('ended', () => { audioLevel = 0; playNext(); });
      }
      const pw = $('progress-bar-wrapper'); if (pw) pw.addEventListener('click', (e: MouseEvent) => { if (!audioEl) return; const rect = pw.getBoundingClientRect(); const r = (e.clientX - rect.left) / rect.width; audioEl.currentTime = Math.max(0, Math.min(audioEl.duration || 0, (audioEl.duration || 0) * r)); });
    }

    setupParticles();
    setupEvents();

    // 暴露共享播放器方法，供本地 Tab 调用
    sharedPlayTrack = playTrack;
    sharedAudioEl = audioEl;
    sharedParseLRC = parseLRC;
    sharedRenderLyrics = renderLyrics;
    sharedUpdateLyrics = updateLyrics;
    sharedShowToast = showToast;
    sharedGetState = () => state;

    onlineReady.value = true;

    onlineCleanup = () => { state.searchResults = []; state.trackMap.clear(); if (audioEl) { audioEl.pause(); audioEl.src = ''; } };
  });
}

function switchTab(tab: 'online' | 'local') {
  // Tab 隔离：切换时停止当前播放
  if (tab !== activeTab.value && sharedAudioEl) {
    sharedAudioEl.pause();
    sharedAudioEl.src = '';
    // 重置在线播放器 state
    const st = sharedGetState?.();
    if (st) { st.isPlaying = false; st.currentTrack = null; st.playIndex = -1; }
    // 重置 UI
    const pb = document.querySelector('#online-play-btn'); if (pb) pb.textContent = '▶';
    const ps = document.querySelector('#online-player-status'); if (ps) ps.textContent = '空闲';
    const tt = document.querySelector('#online-track-title'); if (tt) tt.textContent = '未选择歌曲';
    const ta = document.querySelector('#online-track-artist'); if (ta) ta.textContent = '';
    const sp = document.querySelector('#online-track-source-pill') as HTMLElement | null; if (sp) sp.style.display = 'none';
    const tp = document.querySelector('#online-track-quality-pill') as HTMLElement | null; if (tp) tp.style.display = 'none';
    const fb = document.querySelector('#online-fav-btn') as HTMLElement | null;
    const db = document.querySelector('#online-download-btn') as HTMLElement | null;
    // 本地 Tab：始终隐藏收藏按钮（已经在本地了）
    if (fb) fb.style.display = tab === 'local' ? 'none' : '';
    // 下载按钮：本地 Tab 也保留（从 MinIO 下载）
    if (db) db.style.display = tab === 'local' ? '' : '';
    const ci = document.querySelector('#online-cover-img') as HTMLImageElement | null; if (ci) { ci.style.display = 'none'; }
    const cp = document.querySelector('#online-cover-placeholder') as HTMLElement | null; if (cp) cp.style.display = 'flex';
    const li = document.querySelector('#online-lyrics-inner'); if (li) li.innerHTML = '<div class="online-lyric-empty">暂无歌词</div>';
    currentLocalIndex = -1;
  }
  activeTab.value = tab;
  if (tab === 'online' && !onlineReady.value) initOnlinePlayer();
  if (tab === 'local') loadData();
}

/** 本地歌曲 → 播放器：复用在线播放模块 */
function playLocalTrack(song: UserMusicItem) {
  if (!sharedPlayTrack) return;
  currentLocalIndex = musicList.value.findIndex(s => s.id === song.id);
  const track = {
    uid: 'local-' + song.id,
    source: 'local',
    title: song.musicName,
    artist: song.artist,
    cover: song.coverUrl || null,
    audioUrl: song.musicUrl,
    lrc: song.lyrics || null,
    detailsLoaded: true,
  };
  sharedPlayTrack(track, 0);
}

onMounted(() => {
  // 共享播放器始终初始化（不管当前是哪个 Tab）
  initOnlinePlayer();
  loadData();
});

onBeforeUnmount(() => {
  if (onlineCleanup) onlineCleanup();
});
</script>

<template>
  <div class="music-page">
    <!-- 头部 -->
    <header class="music-header">
      <div class="music-header-inner">
        <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/>
        </svg>
        <div>
          <h1>点歌台</h1>
          <p>在线搜歌播放 · 本地上传管理</p>
        </div>
      </div>
    </header>

    <!-- Tab 切换 -->
    <div class="tab-bar">
      <button class="tab-btn" :class="{ active: activeTab === 'online' }" @click="switchTab('online')">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><circle cx="12" cy="12" r="10"/><line x1="2" y1="12" x2="22" y2="12"/><path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z"/></svg>
        在线点歌
      </button>
      <button class="tab-btn" :class="{ active: activeTab === 'local' }" @click="switchTab('local')">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
        本地音乐
      </button>
    </div>

    <!-- ══════════════════════ 左 + 右 布局 ══════════════════════ -->
    <div class="music-body">

      <!-- ════════════ 左侧：内容区（按 Tab 切换）════════════ -->
      <div class="music-left">

        <!-- 在线点歌 -->
        <div v-show="activeTab === 'online'" class="online-panel" id="online-panel">
          <canvas id="online-bg-canvas" class="online-bg-canvas"></canvas>
          <div class="online-search">
            <div class="online-search-row">
              <input id="online-search-input" class="online-input" type="text" placeholder="搜索歌曲 / 歌手…" />
              <button id="online-search-btn" class="online-btn">搜索</button>
            </div>
            <div class="online-source-row">
              <label class="online-source-chip"><span class="src-dot src-netease"></span><input type="checkbox" data-source="netease" checked /><span>网易云</span></label>
              <label class="online-source-chip"><span class="src-dot src-qq"></span><input type="checkbox" data-source="qq" checked /><span>QQ</span></label>
              <label class="online-source-chip"><span class="src-dot src-kuwo"></span><input type="checkbox" data-source="kuwo" checked /><span>酷我</span></label>
            </div>
            <div class="online-limit-row">
              <span>每源</span>
              <select id="online-limit-select"><option value="5">5</option><option value="10" selected>10</option><option value="20">20</option></select>
              <span>首</span>
              <button id="online-load-more-btn" class="online-btn online-btn--secondary">加载更多</button>
            </div>
            <div class="online-search-stats">
              <span id="online-search-status">输入关键词搜索</span>
              <span id="online-search-count">0</span>
            </div>
            <div id="online-search-mini-list" class="online-mini-list"></div>
          </div>
        </div>

        <!-- 本地音乐 -->
        <div v-show="activeTab === 'local'" class="local-panel">
          <!-- 播放模式 -->
          <section class="local-section">
            <h3 class="local-section-title">播放模式</h3>
            <div class="mode-cards">
              <button v-for="mode in playModes" :key="mode.value" class="mode-card" :class="{ active: currentPlayMode === mode.value }" @click="onSetPlayMode(mode.value)">
                <span class="mode-card-label">{{ mode.label }}</span>
                <span class="mode-card-desc">{{ mode.desc }}</span>
              </button>
            </div>
          </section>

          <!-- 添加歌曲 -->
          <section class="local-section">
            <h3 class="local-section-title">添加歌曲</h3>
            <button v-if="!uploadExpanded" class="add-song-btn" @click="uploadExpanded = true">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>
              添加新歌曲
            </button>
            <div v-else class="upload-form">
              <div class="upload-form-head"><span>新增歌曲</span><button class="link-btn" @click="uploadExpanded = false; resetForm()">取消</button></div>
              <label class="upload-zone" :class="{ done: !!uploadedUrl, busy: uploading }">
                <input type="file" accept="audio/*" class="upload-zone-input" :disabled="uploading" @change="onFileChange" />
                <svg width="36" height="36" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>
                <span class="upload-zone-text">{{ uploading ? '上传中...' : uploadedUrl ? '点击更换文件' : '点击选择音频文件' }}</span>
                <span v-if="uploadFileName" class="upload-zone-name">{{ uploadFileName }}</span>
                <span v-else class="upload-zone-hint">MP3 / WAV / OGG / FLAC，最大 30MB</span>
              </label>
              <label class="cover-upload-row" :class="{ busy: coverUploading }">
                <div class="cover-upload-preview" v-if="coverUrl">
                  <img :src="coverUrl" alt="" />
                  <span class="cover-upload-overlay">更换</span>
                </div>
                <div class="cover-upload-placeholder" v-else>
                  <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>
                  <span>添加封面</span>
                </div>
                <span class="cover-upload-spinner" v-if="coverUploading"></span>
                <input type="file" accept="image/*" :disabled="coverUploading" @change="onCoverChange" />
              </label>
              <div class="upload-fields">
                <input v-model="formMusicName" class="field-input" placeholder="歌曲名称 *" :disabled="uploading" />
                <input v-model="formArtist" class="field-input" placeholder="艺术家 / 作者" :disabled="uploading" />
                <textarea v-model="formLyrics" class="field-textarea" placeholder="歌词（支持 LRC 格式）" rows="4" :disabled="uploading"></textarea>
              </div>
              <div class="upload-actions">
                <button class="btn btn--primary" :disabled="uploading || !formMusicName.trim() || !uploadedUrl" @click="submitAdd">{{ saving ? '添加中...' : '确认添加' }}</button>
              </div>
              <p v-if="uploadError" class="upload-error">{{ uploadError }}</p>
            </div>
          </section>

          <!-- 歌曲列表 -->
          <section class="local-section">
            <h3 class="local-section-title">歌曲列表 <span v-if="musicList.length" class="local-count">{{ musicList.length }} 首</span></h3>
            <div v-if="!musicList.length" class="empty">
              <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.2" stroke-linecap="round" opacity=".35"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>
              <p>还没有添加歌曲</p>
              <span>点击上方「添加新歌曲」开始上传吧</span>
            </div>
            <TransitionGroup v-else name="song" tag="div" class="song-list">
              <div v-for="song in musicList" :key="song.id" class="song-row" :class="{ dragging: dragId === song.id }" draggable="true" @dragstart="onDragStart(song)" @dragover.prevent @dragend="onDragEnd" @drop.prevent="onDrop(song)">
                <div class="song-index"><div class="song-cover" v-if="song.coverUrl"><img :src="song.coverUrl" alt="" /></div><svg v-else width="12" height="12" viewBox="0 0 24 24" fill="currentColor"><circle cx="9" cy="5" r="2"/><circle cx="15" cy="5" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="15" cy="12" r="2"/><circle cx="9" cy="19" r="2"/><circle cx="15" cy="19" r="2"/></svg></div>
                <div class="song-meta"><span class="song-name">{{ song.musicName }}</span><span v-if="song.artist" class="song-artist">{{ song.artist }}</span></div>
                <span v-if="song.lyrics" class="song-lyrics-badge">词</span>
                <!-- 在线音频标识：点击同步到本地 -->
                <span v-if="isOnlineMusic(song)" class="song-online-badge" :class="{ syncing: syncSaving === song.id }" title="音频地址非本地存储，点击同步到本地" @click.stop="syncSongToLocal(song)">
                  {{ syncSaving === song.id ? '⏳' : '云' }}
                </span>
                <button class="song-play" title="播放" @click.stop="playLocalTrack(song)"><svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3"/></svg></button>
                <button class="song-bg" :title="song.background ? '取消背景音乐' : '设为背景音乐'" @click.stop="toggleBackground(song)" :class="{ on: song.background }"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="11 5 6 9 2 9 2 15 6 15 11 19 11 5"/><path d="M19.07 4.93a10 10 0 0 1 0 14.14"/><path d="M15.54 8.46a5 5 0 0 1 0 7.07"/></svg></button>
                <button class="song-edit" title="编辑" @click.stop="startEdit(song)"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg></button>
                <button class="song-del" title="删除" @click="confirmDelete(song)"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/></svg></button>
              </div>
            </TransitionGroup>
          </section>
        </div>

      </div><!-- /.music-left -->

      <!-- ════════════ 右侧：共享播放器 ════════════ -->
      <div class="music-right">
        <div class="shared-player-panel">
          <div class="online-player">
            <div class="online-player-top">
              <div class="online-cover">
                <img id="online-cover-img" src="" alt="" />
                <div id="online-cover-placeholder" class="online-cover-ph">
                  <div class="online-cover-disc"></div>
                  <span>选歌播放</span>
                </div>
              </div>
              <div class="online-player-main">
                <div class="online-track-row">
                  <div class="online-track-text">
                    <div id="online-track-title" class="online-track-title">未选择歌曲</div>
                    <div id="online-track-artist" class="online-track-artist"></div>
                    <div class="online-track-tags">
                      <span id="online-track-source-pill" class="online-source-pill" style="display:none"></span>
                      <span id="online-track-quality-pill" class="online-quality-pill" style="display:none"></span>
                    </div>
                  </div>
                  <div class="online-player-actions">
                    <button id="online-fav-btn" class="online-btn online-btn--icon" title="收藏">❤</button>
                    <button id="online-download-btn" class="online-btn online-btn--icon" title="下载">⬇</button>
                    <span id="online-player-status" class="online-status-pill">空闲</span>
                  </div>
                </div>
                <div class="online-controls">
                  <div class="online-progress-row">
                    <span id="online-current-time" class="online-time">00:00</span>
                    <div id="online-progress-bar-wrapper" class="online-progress-bg">
                      <div id="online-progress-bar" class="online-progress-fill"></div>
                      <div id="online-progress-handle" class="online-progress-dot"></div>
                    </div>
                    <span id="online-total-time" class="online-time">00:00</span>
                  </div>
                  <div class="online-ctrl-row">
                    <div class="online-ctrl-main">
                      <button id="online-prev-btn" class="online-btn online-btn--icon">⏮</button>
                      <button id="online-play-btn" class="online-btn online-play-btn">▶</button>
                      <button id="online-next-btn" class="online-btn online-btn--icon">⏭</button>
                    </div>
                    <div class="online-ctrl-vol">
                      <span>🔊</span>
                      <input id="online-volume-slider" class="online-vol-slider" type="range" min="0" max="1" step="0.01" value="0.8" />
                    </div>
                  </div>
                </div>
              </div>
            </div>
            <div class="online-lyrics" id="online-lyrics-container">
              <div id="online-lyrics-inner" class="online-lyrics-inner">
                <div class="online-lyric-empty">暂无歌词</div>
              </div>
            </div>
            <audio id="online-audio" preload="metadata"></audio>
          </div>
        </div>
      </div>

    </div><!-- /.music-body -->

    <!-- ══════════════════════ 编辑弹窗 ══════════════════════ -->
    <Teleport to="body">
      <Transition name="modal">
        <div v-if="showEditModal" class="edit-overlay" @click.self="cancelEdit">
          <div class="edit-modal">
            <div class="edit-modal-head">
              <span>编辑歌曲</span>
              <button class="link-btn" @click="cancelEdit">取消</button>
            </div>
            <!-- 封面（与添加表单一致） -->
            <label class="cover-upload-row" :class="{ busy: editCoverUploading }">
              <div class="cover-upload-preview" v-if="editCoverUrl">
                <img :src="editCoverUrl" alt="" />
                <span class="cover-upload-overlay">更换</span>
              </div>
              <div class="cover-upload-placeholder" v-else>
                <svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><circle cx="8.5" cy="8.5" r="1.5"/><polyline points="21 15 16 10 5 21"/></svg>
                <span>添加封面</span>
              </div>
              <span class="cover-upload-spinner" v-if="editCoverUploading"></span>
              <input type="file" accept="image/*" :disabled="editCoverUploading" @change="onEditCoverChange" />
            </label>
            <div class="upload-fields">
              <input v-model="editFormMusicName" class="field-input" placeholder="歌曲名称 *" />
              <input v-model="editFormArtist" class="field-input" placeholder="艺术家 / 作者" />
              <!-- 音乐文件地址（只读） -->
              <div class="field-readonly-row">
                <label class="field-label-sm">音频地址</label>
                <div class="field-readonly-box">{{ editSong?.musicUrl || '—' }}</div>
              </div>
              <textarea v-model="editFormLyrics" class="field-textarea lyric-edit-textarea" placeholder="歌词（支持 LRC 格式）" rows="8"></textarea>
            </div>
            <div class="upload-actions" style="justify-content:flex-end; margin-top:12px">
              <button class="btn btn--secondary" @click="cancelEdit">取消</button>
              <button class="btn btn--primary" :disabled="editSaving || !editFormMusicName.trim()" @click="submitEdit">{{ editSaving ? '保存中…' : '保存' }}</button>
            </div>
            <p v-if="editError" class="upload-error">{{ editError }}</p>
          </div>
        </div>
      </Transition>
    </Teleport>

    <!-- Toast -->
    <div id="online-toast" class="online-toast"></div>
  </div>
</template>

<style scoped>
.music-page {
  flex: 1; min-height: 0; display: flex; flex-direction: column;
  overflow: hidden;
  padding: 28px clamp(20px, 4vw, 40px) 20px;
  scrollbar-width: thin; scrollbar-color: var(--text-muted) transparent;
}

/* ── Header ── */
.music-header { display: flex; align-items: flex-start; justify-content: space-between; margin-bottom: 16px; flex-shrink: 0; }
.music-header-inner { display: flex; align-items: flex-start; gap: 12px; color: var(--text-primary); }
.music-header-inner svg { margin-top: 3px; flex-shrink: 0; color: var(--accent); }
.music-header h1 { margin: 0; font-size: 22px; font-weight: 750; letter-spacing: -.02em; }
.music-header p { margin: 3px 0 0; font-size: 13px; color: var(--text-secondary); }

/* ── Tab Bar ── */
.tab-bar { display: flex; gap: 0; margin-bottom: 20px; border-radius: var(--radius-md); background: var(--bg-primary); border: 1px solid var(--border); padding: 3px; flex-shrink: 0; width: fit-content; }
.tab-btn {
  display: flex; align-items: center; gap: 6px;
  padding: 8px 20px; border-radius: var(--radius-sm); border: none;
  background: transparent; color: var(--text-secondary);
  font-size: 13px; font-weight: 600; cursor: pointer;
  transition: background .15s, color .15s;
}
.tab-btn:hover { color: var(--text-primary); }
.tab-btn.active { background: var(--accent); color: #fff; }

/* ════════════════════════ 左右布局 ════════════════════════ */
.music-body {
  flex: 1; min-height: 0; display: flex; gap: 14px;
}

.music-left {
  width: 25%; flex-shrink: 0; display: flex; flex-direction: column;
  overflow: hidden;
}

.music-right {
  flex: 1; min-width: 0;
  display: flex; flex-direction: column;
  border-radius: var(--radius-lg); overflow: hidden;
  border: 1px solid var(--border);
  background: var(--bg-primary);
}

/* ════════════════════════ 在线面板 ════════════════════════ */
.online-panel {
  flex: 1; min-height: 0; display: flex; flex-direction: column;
  position: relative; border-radius: var(--radius-lg); overflow: hidden;
  border: 1px solid var(--border);
  background: var(--bg-primary);
}
.online-bg-canvas { position: absolute; inset: 0; width: 100%; height: 100%; pointer-events: none; z-index: 0; }

.online-search {
  position: relative; z-index: 1;
  display: flex; flex-direction: column; gap: 8px;
  padding: 14px; min-height: 0; flex: 1;
  overflow-y: auto;
}
.online-search-row { display: flex; gap: 0; }
.online-search-row .online-input { flex: 1; border-radius: var(--radius-sm) 0 0 var(--radius-sm); border-right: none; }
.online-search-row .online-btn { border-radius: 0 var(--radius-sm) var(--radius-sm) 0; }
.online-input {
  padding: 9px 12px; border: 1px solid var(--border);
  background: var(--bg-deep); color: var(--text-primary);
  font-size: 13px; outline: none; border-radius: var(--radius-sm);
}
.online-input:focus { border-color: var(--accent); box-shadow: 0 0 0 1px rgba(var(--accent-rgb), .4); }

.online-btn {
  display: inline-flex; align-items: center; justify-content: center;
  padding: 8px 16px; border: 1px solid var(--border); border-radius: var(--radius-sm);
  background: var(--accent); color: #fff;
  font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap;
  transition: background .15s, opacity .15s;
}
.online-btn:hover { background: var(--accent-hover); }
.online-btn--secondary { background: var(--bg-elevated); color: var(--text-primary); border-color: var(--border); }
.online-btn--secondary:hover { background: var(--bg-surface); }
.online-btn--icon { width: 30px; height: 30px; padding: 0; font-size: 14px; border-radius: var(--radius-sm); }

.online-source-row { display: flex; flex-wrap: wrap; gap: 6px; }
.online-source-chip {
  display: inline-flex; align-items: center; gap: 5px;
  padding: 4px 10px; border-radius: 999px;
  background: var(--bg-deep); border: 1px solid var(--border);
  font-size: 11px; color: var(--text-secondary); cursor: pointer; user-select: none;
}
.online-source-chip input { width: 12px; height: 12px; accent-color: var(--accent); cursor: pointer; margin: 0; }

:deep(.src-dot) { width: 7px; height: 7px; border-radius: 50%; display: inline-block; }
:deep(.src-netease) { background: #ff6b6b; box-shadow: 0 0 5px #ff6b6b; }
:deep(.src-qq) { background: #4dd0e1; box-shadow: 0 0 5px #4dd0e1; }
:deep(.src-kuwo) { background: #ba68c8; box-shadow: 0 0 5px #ba68c8; }

.online-limit-row { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--text-muted); }
.online-limit-row select { background: var(--bg-deep); border-radius: var(--radius-sm); border: 1px solid var(--border); color: var(--text-primary); padding: 4px 8px; font-size: 12px; outline: none; }
.online-search-stats { display: flex; justify-content: space-between; font-size: 11px; color: var(--text-muted); }

.online-mini-list { flex: 1; min-height: 0; overflow-y: auto; }
:deep(.online-mini-item) {
  display: flex; justify-content: space-between; align-items: center;
  padding: 6px 8px; margin-bottom: 4px; border-radius: 10px;
  background: rgba(var(--bg-deep-rgb), .78); border: 1px solid rgba(255,255,255,.05);
  font-size: 11px; cursor: pointer;
  transition: background .15s, transform .1s, box-shadow .15s;
}
:deep(.online-mini-item:hover) {
  background: rgba(var(--bg-surface-rgb), .9);
  box-shadow: 0 8px 18px rgba(0,0,0,.55);
  transform: translateY(-1px);
  border-color: rgba(255,255,255,.08);
}
:deep(.online-mini-meta) { overflow: hidden; }
:deep(.online-mini-title) { font-size: 11px; font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: var(--text-primary); }
:deep(.online-mini-artist) { font-size: 10px; color: var(--text-muted); }
:deep(.online-mini-right) { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; flex-shrink: 0; }
:deep(.online-mini-badge) { font-size: 10px; padding: 2px 6px; border-radius: 999px; background: rgba(0,0,0,.4); border: 1px solid rgba(255,255,255,.18); color: var(--text-secondary); }
:deep(.online-mini-src) { display: flex; align-items: center; gap: 3px; font-size: 9px; color: var(--text-muted); }

/* ── 共享播放器面板 ── */
.shared-player-panel {
  flex: 1; min-height: 0; display: flex; flex-direction: column;
  overflow: hidden;
}

/* ── 播放器 ── */
.online-player {
  flex: 1; display: flex; flex-direction: column; gap: 8px;
  padding: 14px; min-height: 0; overflow: hidden;
}
.online-player-top { display: flex; gap: 12px; flex-shrink: 0; }
.online-cover {
  width: 110px; height: 110px; border-radius: var(--radius-md); overflow: hidden; flex-shrink: 0;
  background: var(--bg-deep); box-shadow: var(--shadow-md);
}
.online-cover img { width: 100%; height: 100%; object-fit: cover; display: none; }
.online-cover-ph { width: 100%; height: 100%; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 6px; color: var(--text-muted); font-size: 11px; }
.online-cover-disc {
  width: 50px; height: 50px; border-radius: 50%; border: 6px solid rgba(0,0,0,.6);
  background: radial-gradient(circle, #1a1a2e 0, #000 45%, #222 70%, #000 100%);
  animation: discSpin 12s linear infinite; position: relative;
}
.online-cover-disc::before { content: ''; position: absolute; inset: 24%; border-radius: 50%; background: radial-gradient(circle at 30% 0, var(--accent), color-mix(in srgb, var(--accent) 50%, #000)); }
.online-cover-disc::after { content: ''; position: absolute; inset: 40%; border-radius: 50%; background: #05050a; }

@keyframes discSpin { to { transform: rotate(360deg); } }

.online-player-main { flex: 1; display: flex; flex-direction: column; gap: 6px; min-width: 0; }
.online-track-row { display: flex; justify-content: space-between; gap: 8px; }
.online-track-text { min-width: 0; }
.online-track-title { font-size: 17px; font-weight: 700; color: var(--text-primary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.online-track-artist { font-size: 12px; color: var(--text-muted); margin-top: 2px; }
.online-track-tags { display: flex; gap: 4px; margin-top: 4px; }
.online-source-pill {
  display: inline-flex; align-items: center; gap: 4px;
  padding: 2px 8px; border-radius: 999px; font-size: 10px;
  border: 1px solid rgba(255,255,255,.15);
  background: var(--bg-elevated); color: var(--text-secondary);
}
.online-source-pill.src-netease { background: rgba(255,107,107,.12); color: #ff7b7b; }
.online-source-pill.src-qq { background: rgba(77,208,225,.12); color: #7ee5f0; }
.online-source-pill.src-kuwo { background: rgba(186,104,200,.12); color: #e2baff; }
.online-source-pill.src-local { background: rgba(var(--accent-rgb, 124, 92, 252), .15); color: var(--accent); }
.online-quality-pill {
  padding: 2px 8px; border-radius: 999px; font-size: 10px;
  border: 1px solid rgba(101,247,196,.4); color: #65f7c4;
  background: rgba(13,82,60,.6);
}

.online-player-actions { display: flex; flex-direction: column; align-items: flex-end; gap: 6px; }
.online-status-pill {
  font-size: 11px; padding: 2px 8px; border-radius: 999px;
  border: 1px solid var(--border); background: var(--bg-deep); color: var(--text-muted);
}

.online-controls { display: flex; flex-direction: column; gap: 6px; }
.online-progress-row { display: flex; align-items: center; gap: 8px; }
.online-time { width: 38px; text-align: center; font-size: 11px; color: var(--text-muted); font-family: monospace; }
.online-progress-bg {
  flex: 1; height: 5px; border-radius: 999px;
  background: var(--bg-deep); position: relative; cursor: pointer; overflow: hidden;
}
.online-progress-fill {
  position: absolute; inset: 0; transform-origin: left center; transform: scaleX(0);
  background: linear-gradient(90deg, var(--accent), color-mix(in srgb, var(--accent) 60%, #fff));
  border-radius: 999px;
}
.online-progress-dot {
  position: absolute; top: 50%; width: 10px; height: 10px; border-radius: 50%;
  background: #fff; border: 2px solid var(--accent);
  transform: translate(-50%, -50%); box-shadow: 0 0 6px var(--accent-glow);
}
.online-ctrl-row { display: flex; justify-content: space-between; align-items: center; }
.online-ctrl-main { display: flex; align-items: center; gap: 6px; }
.online-play-btn { width: 38px; height: 38px; font-size: 16px; border-radius: 50% !important; }
.online-ctrl-vol { display: flex; align-items: center; gap: 4px; font-size: 12px; }
.online-vol-slider { width: 70px; accent-color: var(--accent); }

/* ── 歌词 ── */
.online-lyrics {
  flex: 1; min-height: 0; border-radius: var(--radius-md);
  background: var(--bg-deep); border: 1px solid var(--border);
  overflow-y: auto; padding: 10px 16px;
  mask-image: linear-gradient(to bottom, transparent 0%, rgba(0,0,0,1) 8%, rgba(0,0,0,1) 92%, transparent 100%);
  -webkit-mask-image: linear-gradient(to bottom, transparent 0%, rgba(0,0,0,1) 8%, rgba(0,0,0,1) 92%, transparent 100%);
}
.online-lyrics-inner { text-align: center; padding: 4px 0 16px; }
:deep(.online-lyric-title) { font-size: 13px; color: var(--text-muted); margin-bottom: 10px; }
:deep(.online-lyric-line) {
  font-size: 15px; color: var(--text-secondary); margin: 4px 0;
  opacity: .5; transition: transform .3s ease, color .3s ease, opacity .3s ease;
}
:deep(.online-lyric-line.active) {
  opacity: 1; transform: scale(1.1);
  background: linear-gradient(120deg, var(--accent), color-mix(in srgb, var(--accent) 50%, #ff9bd4), color-mix(in srgb, var(--accent) 30%, #8fd5ff));
  -webkit-background-clip: text; background-clip: text;
  color: transparent;
  text-shadow: 0 0 12px var(--accent-glow);
}
:deep(.online-lyric-empty) { font-size: 13px; color: var(--text-muted); margin-top: 16px; }

/* ── Toast ── */
.online-toast {
  position: fixed; left: 50%; bottom: 28px; transform: translateX(-50%);
  padding: 8px 16px; border-radius: 999px;
  background: var(--bg-elevated); border: 1px solid var(--border);
  font-size: 12px; color: var(--text-primary);
  box-shadow: var(--shadow-lg); z-index: 9999; pointer-events: none;
  opacity: 0; transition: opacity .2s ease;
}
.online-toast.show { opacity: 1; }

#online-fav-btn.fav-synced { background: rgba(var(--success-rgb, 34, 197, 94), .15); color: var(--success, #22c55e); }
#online-fav-btn.fav-syncing { cursor: wait; }
#online-fav-btn.fav-syncing::after { content: ''; display: inline-block; width: 12px; height: 12px; border: 2px solid rgba(255,255,255,.2); border-top-color: var(--accent); border-radius: 50%; animation: fav-spin .6s linear infinite; margin-left: 4px; vertical-align: middle; }
@keyframes fav-spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }

/* ════════════════════════ 本地面板 ════════════════════════ */
.local-panel {
  flex: 1; min-height: 0; overflow-y: auto;
  display: flex; flex-direction: column; gap: 28px;
  padding-right: 4px;
  scrollbar-width: thin; scrollbar-color: var(--text-muted) transparent;
}
.local-section-title {
  font-size: 12px; font-weight: 700; letter-spacing: .06em;
  text-transform: uppercase; color: var(--text-secondary);
  margin: 0 0 10px; display: flex; align-items: center; gap: 8px;
}
.local-count { font-weight: 400; font-size: 11px; color: var(--text-muted); text-transform: none; letter-spacing: 0; }
.mode-cards { display: flex; gap: 8px; }
.mode-card {
  flex: 1; display: flex; flex-direction: column; gap: 3px;
  padding: 12px 14px; border-radius: var(--radius-md);
  border: 1.5px solid var(--border); background: var(--bg-elevated);
  cursor: pointer; text-align: left;
  transition: border-color .15s, box-shadow .15s, background .15s;
}
.mode-card:hover { border-color: var(--text-muted); }
.mode-card.active { border-color: var(--accent); box-shadow: 0 0 0 1px var(--accent), 0 0 12px color-mix(in srgb, var(--accent) 20%, transparent); background: var(--accent-soft); }
.mode-card-label { font-size: 14px; font-weight: 700; color: var(--text-primary); }
.mode-card-desc { font-size: 11px; color: var(--text-muted); }

.add-song-btn {
  display: inline-flex; align-items: center; gap: 8px;
  padding: 12px 22px; border-radius: var(--radius-md);
  border: 2px dashed var(--border);
  background: transparent; color: var(--text-secondary);
  font-size: 14px; font-weight: 600; cursor: pointer;
  transition: border-color .15s, color .15s, background .15s;
}
.add-song-btn:hover { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }

.upload-form { display: flex; flex-direction: column; gap: 12px; padding: 18px; border: 1px solid var(--border); border-radius: var(--radius-lg); background: var(--bg-elevated); }
.upload-form-head { display: flex; align-items: center; justify-content: space-between; font-size: 14px; font-weight: 700; color: var(--text-primary); }
.link-btn { background: none; border: none; font-size: 12px; font-weight: 500; color: var(--text-muted); cursor: pointer; }
.link-btn:hover { color: var(--text-primary); }
.upload-zone {
  display: flex; flex-direction: column; align-items: center; gap: 8px;
  padding: 24px 16px; border-radius: var(--radius-md);
  border: 2px dashed var(--border); cursor: pointer;
  transition: border-color .15s, background .15s;
  text-align: center; color: var(--text-muted);
}
.upload-zone:hover, .upload-zone.done { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }
.upload-zone.busy { opacity: .5; cursor: default; }
.upload-zone-input { display: none; }
.upload-zone-text { font-size: 14px; font-weight: 600; }
.upload-zone-hint { font-size: 11px; opacity: .6; }
.upload-zone-name { font-size: 12px; color: var(--accent); max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
/* 音乐封面上传 */
.cover-upload-row {
  position: relative; display: flex; align-items: center; justify-content: center;
  width: 100px; height: 100px; border-radius: var(--radius-md);
  border: 2px dashed var(--border); cursor: pointer;
  margin: 0 auto; overflow: hidden; transition: border-color .15s;
}
.cover-upload-row:hover { border-color: var(--accent); }
.cover-upload-row.busy { opacity: .6; pointer-events: none; }
.cover-upload-row input[type="file"] { position: absolute; inset: 0; opacity: 0; cursor: pointer; }
.cover-upload-placeholder {
  display: flex; flex-direction: column; align-items: center; gap: 4px;
  font-size: 11px; color: var(--text-muted);
}
.cover-upload-preview { width: 100%; height: 100%; position: relative; }
.cover-upload-preview img { width: 100%; height: 100%; object-fit: cover; }
.cover-upload-overlay {
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  background: rgba(0,0,0,.55); color: #fff; font-size: 12px; font-weight: 600;
  opacity: 0; transition: opacity .15s;
}
.cover-upload-preview:hover .cover-upload-overlay { opacity: 1; }
.cover-upload-spinner {
  position: absolute; width: 28px; height: 28px; border: 3px solid rgba(255,255,255,.16);
  border-top-color: var(--accent); border-radius: 50%; animation: fav-spin .6s linear infinite;
}
.upload-fields { display: flex; flex-direction: column; gap: 10px; }
.field-input {
  width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: var(--radius-sm);
  border: 1px solid var(--border); background: var(--bg-primary);
  color: var(--text-primary); font-size: 14px; outline: none;
}
.field-input:focus { border-color: var(--accent); }
.field-input:disabled { opacity: .5; }
.field-textarea {
  width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: var(--radius-sm);
  border: 1px solid var(--border); background: var(--bg-primary);
  color: var(--text-primary); font-size: 13px; font-family: monospace;
  outline: none; resize: vertical; min-height: 80px;
}
.field-textarea:focus { border-color: var(--accent); }
.field-textarea:disabled { opacity: .5; }
/* 只读地址框 */
.field-readonly-row { display: flex; flex-direction: column; gap: 4px; }
.field-label-sm { font-size: 11px; color: var(--text-muted); font-weight: 600; text-transform: uppercase; letter-spacing: .5px; }
.field-readonly-box {
  width: 100%; box-sizing: border-box; padding: 10px 12px; border-radius: var(--radius-sm);
  border: 1px solid var(--border); background: var(--bg-deep);
  color: var(--text-secondary); font-size: 12px; font-family: monospace;
  word-break: break-all; line-height: 1.5; user-select: all;
}
.upload-actions { display: flex; gap: 8px; }
.btn { padding: 10px 24px; border-radius: var(--radius-sm); border: 1px solid var(--border); font-size: 13px; font-weight: 600; cursor: pointer; transition: background .15s; }
.btn--primary { background: var(--accent); border-color: var(--accent); color: #fff; }
.btn--primary:hover:not(:disabled) { background: var(--accent-hover); }
.btn--secondary { background: var(--bg-elevated); color: var(--text-primary); border-color: var(--border); }
.btn--secondary:hover:not(:disabled) { border-color: var(--text-muted); }
.btn:disabled, .btn--primary:disabled, .btn--secondary:disabled { opacity: .4; cursor: default; }
.upload-error { font-size: 12px; color: var(--error); margin: 0; }

.song-list { display: flex; flex-direction: column; }
.song-row { display: flex; align-items: center; gap: 12px; padding: 11px 12px; border-bottom: 1px solid var(--border); transition: background .15s, opacity .15s; }
.song-row:last-child { border-bottom: none; }
.song-row:hover { background: var(--glass-hover); }
.song-row.dragging { opacity: .35; }
.song-index { flex-shrink: 0; width: 22px; display: flex; align-items: center; justify-content: center; cursor: grab; color: var(--text-muted); }
.song-index:active { cursor: grabbing; }
.song-cover { width: 36px; height: 36px; border-radius: var(--radius-sm); overflow: hidden; flex-shrink: 0; }
.song-cover img { width: 100%; height: 100%; object-fit: cover; }
.song-meta { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 1px; }
.song-name { font-size: 14px; font-weight: 600; color: var(--text-primary); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.song-artist { font-size: 12px; color: var(--text-muted); }
.song-lyrics-badge {
  flex-shrink: 0; width: 20px; height: 20px; border-radius: 50%;
  display: flex; align-items: center; justify-content: center;
  font-size: 10px; font-weight: 700; color: var(--accent);
  border: 1px solid color-mix(in srgb, var(--accent) 40%, transparent);
  background: color-mix(in srgb, var(--accent) 10%, transparent);
}
/* 在线音频同步标识 */
.song-online-badge {
  flex-shrink: 0; min-width: 20px; height: 20px; border-radius: 999px;
  display: flex; align-items: center; justify-content: center; padding: 0 5px;
  font-size: 10px; font-weight: 700; color: #f59e0b; cursor: pointer;
  border: 1px solid rgba(245, 158, 11, .4);
  background: rgba(245, 158, 11, .12);
  transition: background .15s, border-color .15s;
  user-select: none;
}
.song-online-badge:hover { background: rgba(245, 158, 11, .25); border-color: #f59e0b; }
.song-online-badge.syncing { cursor: wait; opacity: .7; }
.song-del {
  flex-shrink: 0; width: 28px; height: 28px; border-radius: var(--radius-sm);
  border: 1px solid transparent; background: transparent;
  color: var(--text-muted); display: flex; align-items: center; justify-content: center; cursor: pointer;
  transition: color .15s, background .15s, border-color .15s;
}
.song-del:hover { color: var(--error); background: rgba(var(--error-rgb, 239, 68, 68), .06); border-color: var(--error); }
.song-play {
  flex-shrink: 0; width: 28px; height: 28px; border-radius: 50%;
  border: 1px solid transparent; background: transparent;
  color: var(--text-muted); display: flex; align-items: center; justify-content: center; cursor: pointer;
  transition: color .15s, background .15s, border-color .15s;
}
.song-play:hover { color: var(--accent); background: var(--accent-soft); border-color: var(--accent); }
.song-bg {
  flex-shrink: 0; width: 28px; height: 28px; border-radius: 50%;
  border: 1px solid transparent; background: transparent;
  color: var(--text-muted); display: flex; align-items: center; justify-content: center; cursor: pointer;
  transition: color .15s, background .15s, border-color .15s;
}
.song-bg.on { color: var(--accent); background: var(--accent-soft); border-color: var(--accent); }
.song-bg:hover { color: var(--accent); background: var(--accent-soft); border-color: var(--accent); }
.song-edit {
  flex-shrink: 0; width: 28px; height: 28px; border-radius: var(--radius-sm);
  border: 1px solid transparent; background: transparent;
  color: var(--text-muted); display: flex; align-items: center; justify-content: center; cursor: pointer;
  transition: color .15s, background .15s, border-color .15s;
}
.song-edit:hover { color: var(--accent); background: var(--accent-soft); border-color: var(--accent); }

/* ── 编辑弹窗 ── */
.edit-overlay {
  position: fixed; inset: 0; z-index: 10000;
  background: rgba(0,0,0,.6); backdrop-filter: blur(6px);
  display: flex; justify-content: center;
  padding: 48px 24px 24px;
  overflow-y: auto;
  -webkit-overflow-scrolling: touch;
}
.edit-modal {
  width: 100%; max-width: 480px;
  background: var(--bg-primary); border: 1px solid var(--border);
  border-radius: var(--radius-lg); padding: 24px;
  box-shadow: 0 24px 64px rgba(0,0,0,.6);
  display: flex; flex-direction: column; gap: 14px;
  margin: auto;
  flex-shrink: 0;
}
.edit-modal-head {
  display: flex; align-items: center; justify-content: space-between;
  font-size: 16px; font-weight: 700; color: var(--text-primary);
}
.lyric-edit-textarea {
  min-height: 200px !important; height: auto; resize: vertical;
  line-height: 1.7; font-size: 13px;
  overflow-y: scroll;
}
.modal-enter-active, .modal-leave-active { transition: opacity .25s ease, transform .25s ease; }
.modal-enter-from, .modal-leave-to { opacity: 0; }
.modal-enter-from .edit-modal { transform: scale(.95) translateY(12px); }
.modal-leave-to .edit-modal { transform: scale(.95) translateY(12px); }
.modal-enter-active .edit-modal, .modal-leave-active .edit-modal { transition: transform .25s ease; }


.song-enter-active, .song-leave-active { transition: all .3s ease; }
.song-enter-from { opacity: 0; transform: translateY(-8px); }
.song-leave-to { opacity: 0; transform: translateX(16px); }
.song-move { transition: transform .3s ease; }

.empty { display: flex; flex-direction: column; align-items: center; gap: 8px; padding: 36px 0; color: var(--text-muted); }
.empty p { font-size: 14px; font-weight: 600; margin: 0; }
.empty span { font-size: 12px; opacity: .7; }

@media (max-width: 860px) {
  .music-body { flex-direction: column; }
  .music-left, .music-right { width: 100%; flex: none; }
  .music-left { min-height: 260px; }
  .music-right { min-height: 420px; }
  .music-page { padding: 12px 10px 16px; }
  .mode-cards { flex-direction: column; }
}
</style>
