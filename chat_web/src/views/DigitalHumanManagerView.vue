<template>
  <div class="dh-manager page-shell">
    <header class="page-header">
      <div>
        <div class="dh-title-row">
          <h1>数字人管理</h1>
          <button
            type="button"
            class="dh-refresh-btn"
            :disabled="refreshing || !!busyId || !!cardRefreshingId"
            title="刷新卡片状态"
            aria-label="刷新卡片状态"
            @click="refreshStatus"
          >
            <svg
              class="dh-refresh-btn__icon"
              :class="{ 'dh-refresh-btn__icon--spin': refreshing }"
              width="16"
              height="16"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <polyline points="23 4 23 10 17 10" />
              <polyline points="1 20 1 14 7 14" />
              <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15" />
            </svg>
          </button>
        </div>
        <p>
          角色卡上线 / 下线
          <span v-if="lastVerifiedAt" class="dh-verified">· {{ lastVerifiedAt }}</span>
        </p>
      </div>
      <button class="btn-primary" @click="openCreate">+ 新建</button>
    </header>

    <nav class="dh-tabs">
      <button
        class="dh-tab"
        :class="{ 'dh-tab--active': activeTab === 'liteavatar' }"
        @click="activeTab = 'liteavatar'"
      >
        LiteAvatar
      </button>
      <button
        class="dh-tab"
        :class="{ 'dh-tab--active': activeTab === 'live2d' }"
        @click="activeTab = 'live2d'"
      >
        Live2D
      </button>
      <button
        class="dh-tab"
        :class="{ 'dh-tab--active': activeTab === 'liveact' }"
        @click="activeTab = 'liveact'"
      >
        LiveAct
      </button>
    </nav>

    <div v-if="loading" class="loading"><span class="spinner" /> 加载中...</div>
    <div v-else-if="!filteredItems.length" class="empty">
      <p>暂无 {{ tabLabel(activeTab) }} 数字人</p>
      <span>点击「新建」创建第一个 {{ tabLabel(activeTab) }} 角色卡</span>
    </div>
    <div v-else class="card-grid">
      <div
        v-for="item in filteredItems"
        :key="item.id"
        class="dh-card"
        :class="{
          'dh-card--online': isOnline(item) && !isBusy(item.id),
          'dh-card--busy': isBusy(item.id),
        }"
      >
        <div
          class="dh-card__preview"
          :class="{ 'dh-card__preview--clickable': !!previewOf(item) && !isBusy(item.id) }"
          @click="!isBusy(item.id) && openPreview(item)"
        >
          <img v-if="previewOf(item)" :src="previewOf(item)" :alt="item.name" />
          <span v-else class="dh-card__placeholder">{{ item.name?.charAt(0) || '?' }}</span>

          <div v-if="isLive2D(item) || isLiveAct(item)" class="dh-card__badges">
            <span class="dh-card__badge" :class="isOnline(item) ? 'dh-card__badge--online' : 'dh-card__badge--offline'">
              {{ isOnline(item) ? '在线' : '已下线' }}
            </span>
          </div>
          <div v-else-if="isOnline(item) && !isBusy(item.id)" class="dh-card__badges">
            <span class="dh-card__badge dh-card__badge--online">在线</span>
            <span class="dh-card__chip dh-card__chip--memory" :class="memoryChipClass(item)">
              {{ memoryLabel(item) }}
            </span>
          </div>
          <span v-else-if="!isLive2D(item) && !isLiveAct(item)" class="dh-card__badge" :class="statusClass(item)">{{ displayStatus(item) }}</span>
          <button
            type="button"
            class="dh-card__refresh"
            :disabled="!!busyId || cardRefreshingId === item.id"
            title="刷新此卡片状态"
            aria-label="刷新此卡片状态"
            @click.stop="refreshCard(item)"
          >
            <svg
              class="dh-refresh-btn__icon"
              :class="{ 'dh-refresh-btn__icon--spin': cardRefreshingId === item.id }"
              width="14"
              height="14"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              stroke-width="2"
              stroke-linecap="round"
              stroke-linejoin="round"
            >
              <polyline points="23 4 23 10 17 10" />
              <polyline points="1 20 1 14 7 14" />
              <path d="M3.51 9a9 9 0 0 1 14.85-3.36L23 10M1 14l4.64 4.36A9 9 0 0 0 20.49 15" />
            </svg>
          </button>

          <div class="dh-card__meta">
            <h3>{{ item.name }}</h3>
          </div>

          <div v-if="isBusy(item.id)" class="dh-card__busy">
            <span class="spinner" />
            <span>{{ busyLabel(item.id) }}</span>
            <span class="dh-card__busy-sec">{{ busyElapsed }}s</span>
          </div>
        </div>

        <div
          class="dh-card__actions"
          :style="{ '--action-count': String(actionCount(item)) }"
          @click.stop
        >
          <!-- Live2D：上线/下线/编辑/删除 -->
          <template v-if="isLive2D(item)">
            <button
              v-if="!isOnline(item) || isBusyKind(item.id, 'online')"
              class="btn-ghost btn-ghost--primary btn-sm"
              :disabled="!!busyId"
              @click="runOnline(item)"
            >
              {{ isBusyKind(item.id, 'online') ? `上线中 ${busyElapsed}s` : '上线' }}
            </button>
            <button
              v-else
              class="btn-ghost btn-sm"
              :disabled="!!busyId"
              @click="runOffline(item)"
            >
              {{ isBusyKind(item.id, 'offline') ? `下线中 ${busyElapsed}s` : '下线' }}
            </button>
            <button class="btn-ghost btn-sm" :disabled="!!busyId" @click="openEdit(item)">编辑</button>
            <button class="btn-ghost btn-ghost--danger btn-sm" :disabled="!!busyId" @click="confirmDelete(item)">删除</button>
          </template>
          <!-- LiveAct：上线/下线/详情/编辑/删除 -->
          <template v-if="isLiveAct(item)">
            <button
              v-if="!isOnline(item) || isBusyKind(item.id, 'online')"
              class="btn-ghost btn-ghost--primary btn-sm"
              :disabled="!!busyId"
              @click="runOnline(item)"
            >
              {{ isBusyKind(item.id, 'online') ? `上线中 ${busyElapsed}s` : '上线' }}
            </button>
            <button
              v-else
              class="btn-ghost btn-sm"
              :disabled="!!busyId"
              @click="runOffline(item)"
            >
              {{ isBusyKind(item.id, 'offline') ? `下线中 ${busyElapsed}s` : '下线' }}
            </button>
            <button class="btn-ghost btn-ghost--primary btn-sm" :disabled="!!busyId" @click="openLiveActDetail(item)">详情</button>
            <button class="btn-ghost btn-sm" :disabled="!!busyId" @click="openEdit(item)">编辑</button>
            <button class="btn-ghost btn-ghost--danger btn-sm" :disabled="!!busyId" @click="confirmDelete(item)">删除</button>
          </template>
          <!-- LiteAvatar：下载/上线/下线/编辑/删除 -->
          <template v-if="!isLive2D(item) && !isLiveAct(item)">
            <button
              v-if="needsDownload(item)"
              class="btn-ghost btn-sm"
              :disabled="!!busyId"
              @click="runDownload(item)"
            >下载</button>
            <button
              v-if="!isOnline(item) || isBusyKind(item.id, 'online')"
              class="btn-ghost btn-ghost--primary btn-sm"
              :disabled="!!busyId"
              @click="runOnline(item)"
            >
              {{ isBusyKind(item.id, 'online') ? `上线中 ${busyElapsed}s` : '上线' }}
            </button>
            <button
              v-else
              class="btn-ghost btn-sm"
              :disabled="!!busyId"
              @click="runOffline(item)"
            >
              {{ isBusyKind(item.id, 'offline') ? `下线中 ${busyElapsed}s` : '下线' }}
            </button>
            <button class="btn-ghost btn-sm" :disabled="!!busyId" @click="openEdit(item)">编辑</button>
            <button class="btn-ghost btn-ghost--danger btn-sm" :disabled="!!busyId" @click="confirmDelete(item)">删除</button>
          </template>
        </div>
      </div>
    </div>

    <Teleport to="body">
      <div v-if="showForm" class="modal-overlay" data-lenis-prevent @click.self="closeForm">
        <div class="modal form-modal">
          <h2>{{ editingId ? '编辑数字人' : '新建数字人' }}</h2>
          <div class="form-row">
            <div class="form-group flex-1">
              <label>名称 <span class="req">*</span></label>
              <input v-model="form.name" maxlength="40" placeholder="展示名" />
            </div>
            <div class="form-group flex-1">
              <label>编码 code <span class="req">*</span></label>
              <input v-model="form.code" maxlength="32" placeholder="如 haru_01" :disabled="!!editingId" />
            </div>
          </div>
          <div class="form-group" v-if="activeTab !== 'liveact'">
            <label>
              <template v-if="activeTab === 'live2d'">Live2D 模型 <span class="req">*</span></template>
              <template v-else>LiteAvatar 资源路径 <span class="req">*</span></template>
            </label>
            <template v-if="activeTab === 'live2d'">
              <select v-model="form.avatar_name" class="dh-select">
                <option value="" disabled>请选择模型</option>
                <option
                  v-for="m in LIVE2D_MODEL_OPTIONS"
                  :key="m.id"
                  :value="m.id"
                >{{ m.label }}{{ m.genderHint ? ` (${m.genderHint})` : '' }}</option>
              </select>
            </template>
            <template v-else>
              <input v-model="form.avatar_name" placeholder="20250408/P1Rr_dybRx_5f4FvVWsSG1hQ" />
              <p class="field-hint">ModelScope LiteAvatarGallery 中的 avatar_name</p>
            </template>
          </div>
          <!-- LiveAct：API 地址由用户填写，存入 avatar_name -->
          <div v-if="activeTab === 'liveact'" class="form-group">
            <label>LiveAct API 地址 <span class="req">*</span></label>
            <input v-model="form.avatar_name" placeholder="https://xxx.waas.aigate.cc" />
            <p class="field-hint">SoulX-LiveAct Web demo 的公网地址，如 WaaS 映射的 HTTPS URL</p>
          </div>
          <div class="form-group">
            <label>
              <template v-if="activeTab === 'liveact'">参考图（LiveAct 生成用）<span class="req">*</span></template>
              <template v-else>预览图（MinIO）</template>
            </label>
            <div class="avatar-upload">
              <div class="avatar-preview">
                <img v-if="form.preview_url" :src="form.preview_url" class="avatar-preview-img" />
                <span v-else class="avatar-preview-text">{{ form.name?.charAt(0) || '?' }}</span>
              </div>
              <input ref="fileInput" type="file" accept="image/*" hidden @change="handlePreviewUpload" />
              <button type="button" class="btn-ghost btn-sm" :disabled="uploading" @click="fileInput?.click()">
                {{ uploading ? '上传中...' : '上传图片' }}
              </button>
            </div>
            <input v-model="form.preview_url" placeholder="或粘贴图片 URL" style="margin-top:6px" />
          </div>
          <div class="form-group">
            <label>简介</label>
            <textarea v-model="form.description" rows="2" placeholder="可选" />
          </div>

          <!-- LiveAct 专属：生成参数配置 -->
          <template v-if="activeTab === 'liveact'">
            <div class="liveact-config-section">
              <h4 class="liveact-config-title">生成参数</h4>
              <div class="form-row">
                <div class="form-group flex-1">
                  <label>帧率 (FPS)</label>
                  <select v-model.number="form.fps" class="dh-select">
                    <option :value="10">10</option>
                    <option :value="15">15</option>
                    <option :value="20">20</option>
                    <option :value="25">25</option>
                    <option :value="30">30</option>
                  </select>
                  <p class="field-hint">生成视频的目标帧率</p>
                </div>
                <div class="form-group flex-1">
                  <label>音频采样率 (Hz)</label>
                  <select v-model.number="form.sample_rate" class="dh-select">
                    <option :value="16000">16000</option>
                    <option :value="22050">22050</option>
                    <option :value="24000">24000</option>
                    <option :value="44100">44100</option>
                    <option :value="48000">48000</option>
                  </select>
                  <p class="field-hint">音频输入采样率</p>
                </div>
              </div>
              <div class="form-row">
                <div class="form-group flex-1">
                  <label>播放阈值 (%)</label>
                  <input
                    type="number"
                    v-model.number="form.liveact_play_threshold"
                    min="0"
                    max="100"
                    placeholder="0"
                    class="dh-input"
                    style="width:80px"
                  />
                  <p class="field-hint">0=全部生成后播放；50=生成一半后播放；100=同0</p>
                </div>
              </div>
              <div class="form-row">
                <label class="checkbox-item" title="LiveAct GPU 加速生成">
                  <input type="checkbox" v-model="form.use_gpu" /> GPU 加速
                </label>
                <label class="checkbox-item" title="降低画质换取更快生成速度">
                  <input type="checkbox" v-model="form.enable_fast_mode" /> 快速模式
                </label>
                <label class="checkbox-item" title="开启调试日志输出">
                  <input type="checkbox" v-model="form.debug" /> 调试模式
                </label>
              </div>
            </div>
          </template>
          <div class="form-row">
            <template v-if="activeTab === 'liteavatar'">
              <label class="checkbox-item"><input type="checkbox" v-model="form.auto_download" /> 资源缺失时自动下载</label>
              <label class="checkbox-item" title="勾选后上线会预热 LiteAvatar worker，首次展示更快，但上线更慢且占内存">
                <input type="checkbox" v-model="form.cache_in_memory" /> 上线后常驻内存
              </label>
            </template>
            <template v-if="activeTab === 'liveact'">
              <p class="field-hint" style="margin:0;color:var(--text-muted);font-size:12px">
                LiveAct 需 GPU 资源，单任务串行执行。上线后可调用生成 API 提交图片+音频生成视频流。
              </p>
            </template>
            <label class="checkbox-item"><input type="checkbox" v-model="form.enabled" /> 启用</label>
          </div>
          <div class="form-actions">
            <button class="btn-ghost" @click="closeForm">取消</button>
            <button class="btn-primary" :disabled="submitting" @click="handleSubmit">{{ submitting ? '保存中...' : '保存' }}</button>
          </div>
        </div>
      </div>

      <div v-if="showDelete" class="modal-overlay" @click.self="showDelete = false">
        <div class="modal">
          <h2>确认删除</h2>
          <p>确定删除数字人「{{ deletingItem?.name }}」？请先确保已下线。</p>
          <div class="form-actions">
            <button class="btn-ghost" @click="showDelete = false">取消</button>
            <button class="btn-danger" @click="handleDelete">删除</button>
          </div>
        </div>
      </div>

      <div v-if="showPreview" class="preview-lightbox" data-lenis-prevent @click.self="closePreview">
        <button class="preview-lightbox__close" type="button" aria-label="关闭" @click="closePreview">×</button>
        <figure class="preview-lightbox__figure" @click.stop>
          <img :src="previewImageUrl" :alt="previewImageTitle" />
          <figcaption>{{ previewImageTitle }}</figcaption>
        </figure>
      </div>

      <!-- LiveAct 详情 / 生成测试弹窗 -->
      <div v-if="showLiveActDetail" class="modal-overlay" data-lenis-prevent @click.self="closeLiveActDetail">
        <div class="modal liveact-detail-modal">
          <div class="liveact-detail-head">
            <h2>{{ liveActDetailItem?.name }}</h2>
            <button type="button" class="liveact-detail-close" @click="closeLiveActDetail" aria-label="关闭">×</button>
          </div>
          <div class="liveact-detail-body">
            <!-- 基本信息 -->
            <div class="liveact-detail-info">
              <div class="liveact-detail-row">
                <span class="liveact-detail-label">编码</span>
                <code>{{ liveActDetailItem?.code }}</code>
              </div>
              <div class="liveact-detail-row">
                <span class="liveact-detail-label">API 地址</span>
                <code class="liveact-detail-api">{{ liveActDetailItem?.avatarName || liveActDetailItem?.avatar_name || '-' }}</code>
              </div>
              <div class="liveact-detail-row">
                <span class="liveact-detail-label">状态</span>
                <span :class="liveActDetailItem && isOnline(liveActDetailItem) ? 'liveact-status-online' : 'liveact-status-offline'">
                  {{ liveActDetailItem && isOnline(liveActDetailItem) ? '在线' : '已下线' }}
                </span>
              </div>
              <div class="liveact-detail-row" v-if="liveActDetailItem?.description">
                <span class="liveact-detail-label">简介</span>
                <span class="liveact-detail-desc">{{ liveActDetailItem?.description }}</span>
              </div>
              <div class="liveact-detail-row liveact-local-row" v-if="liveActDetailItem">
                <span class="liveact-detail-label">本地视频</span>
                <button
                  class="liveact-local-build-btn"
                  :disabled="laLocalBuilding"
                  @click="buildLocalVideo"
                  title="基于本地缓存的 ts 分片生成 mp4 并播放"
                >
                  <template v-if="laLocalBuilding">
                    <span class="spinner" style="width:12px;height:12px;border-width:1.5px;margin-right:6px" />
                    拼合中…
                  </template>
                  <template v-else>📁 播放本地视频</template>
                </button>
              </div>
            </div>

            <!-- 两栏布局：左 = 生成控制，右 = 视频预览 -->
            <div class="liveact-detail-layout">
              <!-- 左栏：生成测试 -->
              <div class="liveact-detail-main">
                <div class="liveact-detail-test">
                  <h3>生成测试</h3>
                  <div v-if="!liveActDetailItem || !isOnline(liveActDetailItem)" class="liveact-test-offline">
                    请先上线此数字人，再进行生成测试
                  </div>
                  <template v-else>
                    <!-- 音频上传 -->
                    <div class="liveact-test-row">
                      <label>音频文件 (WAV) <span class="req">*</span></label>
                      <div class="liveact-test-upload">
                        <input ref="laAudioInput" type="file" accept="audio/wav,.wav" @change="handleLiveActAudioUpload" />
                        <span v-if="laAudioName" class="liveact-test-file">{{ laAudioName }}</span>
                        <span v-else class="liveact-test-hint">选择 WAV 音频文件</span>
                      </div>
                    </div>
                    <!-- 帧率 -->
                    <div class="liveact-test-row">
                      <label>帧率 (FPS)</label>
                      <select v-model="laFps" class="dh-select" style="width:120px">
                        <option :value="10">10</option>
                        <option :value="15">15</option>
                        <option :value="20">20</option>
                        <option :value="25">25</option>
                        <option :value="30">30</option>
                      </select>
                    </div>
                    <!-- 提示词 -->
                    <div class="liveact-test-row">
                      <label>主提示词 (main_prompt)</label>
                      <input v-model="laPrompt" placeholder="一个人在说话" class="liveact-test-input" />
                    </div>
                    <!-- 编辑提示词（逐行编辑，与 LiveAct 官方格式对齐） -->
                    <div class="liveact-test-row">
                      <label>编辑提示词 (prompt_json)</label>
                      <div class="prompt-editor">
                        <div v-for="(item, idx) in laPromptItems" :key="idx" class="prompt-editor__row">
                          <span class="prompt-editor__drag" title="拖拽排序"
                            draggable="true"
                            @dragstart="onPromptDragStart($event, idx)"
                            @dragover.prevent="onPromptDragOver($event, idx)"
                            @drop="onPromptDrop($event, idx)"
                          >⠿</span>
                          <input type="number" v-model.number="item.from" class="prompt-editor__time" min="0" step="0.5" title="开始秒数" />
                          <span class="prompt-editor__sep">~</span>
                          <input type="number" v-model.number="item.to" class="prompt-editor__time" min="0" step="0.5" title="结束秒数" />
                          <span class="prompt-editor__sep">s</span>
                          <input
                            v-model="item.text"
                            :placeholder="'如：微笑、点头'"
                            class="prompt-editor__input"
                            @keydown.enter.prevent="addPromptItem"
                          />
                          <button class="prompt-editor__remove" @click="removePromptItem(idx)"
                            :disabled="laPromptItems.length <= 1" title="删除此行">✕</button>
                        </div>
                        <button class="prompt-editor__add" @click="addPromptItem">+ 添加时段提示词</button>
                      </div>
                      <p class="liveact-test-hint" style="margin-top:6px">
                        每行定义一段时间的表情/动作提示词。⠿ 拖拽排序，✕ 删除。空文本不提交。
                      </p>
                    </div>
                    <!-- 选项 -->
                    <div class="liveact-test-row">
                      <label class="checkbox-item">
                        <input type="checkbox" v-model="laStreamAudio" />
                        流式推送音频 (stream_with_audio)
                      </label>
                      <p class="liveact-test-hint">开启后 HLS 流中会包含音频轨道，GPT 回答的 WAV 建议开启</p>
                    </div>
                    <!-- 提交 -->
                    <div class="liveact-test-actions">
                      <button
                        class="btn-primary"
                        :disabled="laGenerating || !laAudioBase64"
                        @click="runLiveActGenerate"
                      >
                        {{ laGenerating ? '生成中…' : '开始生成' }}
                      </button>
                      <button
                        v-if="laTaskId && !laDone"
                        class="btn-ghost btn-sm"
                        @click="refreshLiveActStatus"
                      >
                        刷新状态
                      </button>
                      <button
                        v-if="laTaskId && laDone"
                        class="btn-primary liveact-download-btn"
                        :disabled="laDownloading"
                        @click="downloadLiveActVideo"
                      >
                        {{ laDownloading ? '下载中…' : '⬇ 下载视频' }}
                      </button>
                      <!-- ★ 保存按钮 + 弹窗外层相对定位容器 -->
                      <div class="liveact-save-wrap" v-if="laTaskId && laDone">
                        <button
                          class="btn-primary liveact-save-btn"
                          :disabled="laSavingRecord"
                          @click="openSaveDialog"
                        >
                          {{ laSavingRecord ? '保存中…' : '💾 保存到 MinIO' }}
                        </button>
                        <!-- 保存名称弹窗 -->
                        <div v-if="laSaveDialog" class="liveact-save-dialog">
                          <div class="liveact-save-dialog__body">
                            <label>记录名称（可选）</label>
                            <input
                              v-model="laSaveName"
                              placeholder="如：甜美微笑-第1版"
                              class="liveact-save-dialog__input"
                              @keyup.enter="saveGenerationRecord"
                            />
                            <div class="liveact-save-dialog__actions">
                              <button class="btn-ghost" @click="laSaveDialog = false">取消</button>
                              <button class="btn-primary btn-sm" @click="saveGenerationRecord">保存</button>
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                    <!-- 进度 -->
                    <div v-if="laTaskId" class="liveact-test-progress">
                      <div class="liveact-progress-bar">
                        <div
                          class="liveact-progress-fill"
                          :class="{ 'liveact-progress-fill--done': laDone }"
                          :style="{ width: laProgressPct + '%' }"
                        />
                      </div>
                      <p class="liveact-progress-text">
                        <span class="liveact-progress-stage">{{ laStageLabel }}</span>
                        <span v-if="laMessage"> — {{ laMessage }}</span>
                        <span v-if="laError" style="color:#d64545"> — {{ laError }}</span>
                      </p>
                      <!-- 流地址 -->
                      <div v-if="laStreamReady || laStreamUrl" class="liveact-test-stream">
                        <label>HLS 流地址</label>
                        <div class="liveact-stream-row">
                          <code class="liveact-stream-url">{{ laStreamUrl }}</code>
                          <button class="btn-ghost btn-sm" @click="copyLiveActStreamUrl">复制</button>
                        </div>
                      </div>
                    </div>
                  </template>

                  <!-- 生成记录列表 -->
                  <div v-if="laRecords.length > 0" class="liveact-records">
                    <div class="liveact-records__header">
                      <h4>生成记录 ({{ laRecords.length }})</h4>
                      <button class="btn-ghost btn-sm" @click="loadGenerationRecords">
                        🔄 刷新
                      </button>
                    </div>
                    <div
                      v-for="rec in laRecords"
                      :key="rec.id"
                      class="liveact-record-item"
                    >
                      <div class="liveact-record-item__info">
                        <span class="liveact-record-item__name" :title="rec.record_name || '未命名'">
                          {{ rec.record_name || '未命名记录' }}
                        </span>
                        <span class="liveact-record-item__meta">
                          {{ rec.chunk_count }} 分片 · {{ (rec.duration_sec || 0).toFixed(1) }}s
                        </span>
                        <span class="liveact-record-item__time">{{ formatTime(rec.created_at) }}</span>
                      </div>
                      <div class="liveact-record-item__actions">
                        <button
                          class="btn-ghost btn-sm"
                          @click="playRecordVideo(rec)"
                          title="播放"
                        >▶ 播放</button>
                        <button
                          class="btn-ghost btn-sm"
                          :disabled="laDownloading"
                          @click="downloadRecordVideo(rec)"
                          title="下载 mp4"
                        >⬇ 下载</button>
                        <button
                          class="btn-ghost btn-sm"
                          @click="renameRecord(rec)"
                          title="重命名"
                        >✏️</button>
                        <button
                          class="btn-ghost btn-ghost--danger btn-sm"
                          @click="deleteRecord(rec)"
                          title="删除"
                        >🗑</button>
                      </div>
                    </div>
                  </div>
                  <div v-else-if="laTaskId && laDone" class="liveact-records">
                    <p class="liveact-records__empty">暂无生成记录，点击"保存到 MinIO"创建第一条记录</p>
                  </div>
                </div>
              </div>

              <!-- 右栏：照片/视频预览 -->
              <!-- ★ 三态：idle(照片) / generating(照片+生成中) / streaming(视频) -->
              <div class="liveact-detail-player" :class="{
                'liveact-detail-player--photo': !laTaskId && !laVideoPanel,
                'liveact-detail-player--generating': laTaskId && !laVideoPanel,
                'liveact-detail-player--local': laVideoPanel && laIsLocal,
              }">
                <!-- 态1: 照片 + 生成中动画覆盖 -->
                <template v-if="laTaskId && !laVideoPanel">
                  <img v-if="laPreviewUrl" :src="laPreviewUrl" class="liveact-player-photo" alt="数字人参考图" />
                  <div class="liveact-player-generating">
                    <div class="liveact-generating-ring">
                      <div class="liveact-generating-spinner"></div>
                    </div>
                    <span class="liveact-generating-text">
                      <span class="liveact-player-dot liveact-player-dot--ready"></span>
                      生成中 {{ laGeneratedChunks }}{{ laTotalChunks ? '/' + laTotalChunks : '' }} 帧
                      <template v-if="laTotalChunks">
                        <br/>{{ Math.round((laGeneratedChunks / laTotalChunks) * 100) }}% · {{ (liveActDetailItem?.liveactPlayThreshold ?? liveActDetailItem?.liveact_play_threshold ?? 0) || 100 }}% 自动播放
                      </template>
                    </span>
                  </div>
                  <!-- 进度条（底部） -->
                  <div v-if="laTotalChunks" class="liveact-photo-progress">
                    <div class="liveact-photo-progress-fill" :style="{ width: laProgressPct + '%' }" />
                  </div>
                </template>

                <!-- 态2: 视频播放器 -->
                <template v-if="laVideoPanel">
                  <!-- 实时流模式：保留标题栏（含帧数、下载、关闭） -->
                  <template v-if="!laIsLocal">
                    <div class="liveact-player-header">
                      <span class="liveact-player-title">实时生成预览</span>
                      <span v-if="!laDone" class="liveact-player-status">
                        <span class="liveact-player-dot"
                          :class="{ 'liveact-player-dot--ready': laStreamReady }"></span>
                        <span class="liveact-player-status-text">
                          <template v-if="laStreamReady">{{ laGeneratedChunks }}{{ laTotalChunks ? '/' + laTotalChunks : '' }} 帧</template>
                          <template v-else>连接中…</template>
                        </span>
                      </span>
                      <button
                        v-if="laDone"
                        class="liveact-player-download"
                        :disabled="laDownloading"
                        @click="downloadLiveActVideo"
                        title="下载视频"
                      >
                        {{ laDownloading ? '下载中…' : '⬇ 下载' }}
                      </button>
                      <button class="liveact-player-close" @click="closeVideoPanel" aria-label="关闭视频">×</button>
                    </div>
                    <div class="liveact-player-video-wrap">
                      <video ref="laVideoEl" :key="laVideoKey" class="liveact-player-video" autoplay playsinline loop />
                    </div>
                  </template>
                  <!-- 本地视频模式：无标题栏，纯视频 + 隐藏式关闭按钮 -->
                  <template v-else>
                    <div class="liveact-player-video-wrap liveact-player-video-wrap--local">
                      <video ref="laVideoEl" :key="laVideoKey" class="liveact-player-video" autoplay playsinline loop />
                      <button
                        class="liveact-player-close-overlay"
                        @click="closeVideoPanel"
                        aria-label="关闭视频"
                        title="关闭播放"
                      >×</button>
                    </div>
                  </template>
                </template>

                <!-- 态0: 仅照片（未开始生成且无视频） -->
                <template v-if="!laTaskId && !laVideoPanel">
                  <img v-if="laPreviewUrl" :src="laPreviewUrl" class="liveact-player-photo" alt="数字人参考图" />
                  <div v-else class="liveact-player-empty">
                    <span class="liveact-player-empty-hint">暂未上传参考图</span>
                    <span class="liveact-player-empty-sub">上传音频后点击"开始生成"，右侧将展示生成视频</span>
                  </div>
                </template>
              </div>
            </div>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted, onUnmounted, nextTick } from 'vue';
import client from '../api/client';
import { uploadAvatar } from '../api/uploadAvatar';
import type { DigitalHuman } from '../types';
import { toast } from '../composables/useToast';
import { useModal } from '../composables/useModal';
import { LIVE2D_MODEL_OPTIONS } from '../live2d/live2d.config';
import Hls from 'hls.js';

/** 管理页状态对账间隔：定期拉列表（后端会 verify 磁盘 + OAC 实例） */
const STATUS_POLL_MS = 5000;
/** 与 chat_server digital-human.oac-online-timeout-ms（默认 180s）对齐 */
const ONLINE_TIMEOUT_MS = 180000;

const items = ref<DigitalHuman[]>([]);
/** 当前激活的引擎 Tab */
const activeTab = ref<'liteavatar' | 'live2d' | 'liveact'>('liteavatar');
/** 按引擎过滤后的卡片列表 */
const filteredItems = computed(() =>
  items.value.filter((item) => (item.engine || 'liteavatar') === activeTab.value),
);
/** Tab 标签 */
function tabLabel(tab: string) {
  switch (tab) {
    case 'live2d': return 'Live2D';
    case 'liveact': return 'LiveAct';
    default: return 'LiteAvatar';
  }
}
const loading = ref(true);
const refreshing = ref(false);
const cardRefreshingId = ref<string | null>(null);
const submitting = ref(false);
const uploading = ref(false);
const showForm = ref(false);
const showDelete = ref(false);
const showPreview = ref(false);
const editingId = ref<string | null>(null);
const deletingItem = ref<DigitalHuman | null>(null);
const previewItem = ref<DigitalHuman | null>(null);
const fileInput = ref<HTMLInputElement | null>(null);
const laAudioInput = ref<HTMLInputElement | null>(null);
const lastVerifiedAt = ref('');
/** LiveAct 详情弹窗 */
const showLiveActDetail = ref(false);
const liveActDetailItem = ref<DigitalHuman | null>(null);
/** LiveAct 生成测试状态 */
const laAudioBase64 = ref('');
const laAudioName = ref('');
const laFps = ref(20);
const laPrompt = ref('');
/** 可视化编辑提示词列表（与 LiveAct 官方格式对齐：每项含起止时间 + 文本） */
const laPromptItems = ref<{ from: number; to: number; text: string }[]>([
  { from: 0, to: 2, text: '' },
]);
/** 自动序列化为 LiveAct 协议格式：[[start, end, "text"], ...] */
const laPromptJson = computed(() => {
  const valid = laPromptItems.value.filter(p => p.text.trim());
  return valid.length ? JSON.stringify(valid.map(p => [p.from, p.to, p.text.trim()])) : '';
});
const laStreamAudio = ref(true); // 默认开启，HLS 流包含音频轨道
const laGenerating = ref(false);
const laTaskId = ref('');
const laStatus = ref('');
const laStage = ref('');
const laMessage = ref('');
const laDone = ref(false);
const laError = ref('');
const laTotalChunks = ref<number | null>(null);
const laGeneratedChunks = ref(0);
const laStreamReady = ref(false);
const laStreamUrl = ref('');
const laDownloading = ref(false);
const laLocalBuilding = ref(false);
const laLocalVideoUrl = ref('');
/** true=本地视频模式，false=HLS 实时流模式 */
const laIsLocal = ref(false);
/** 生成记录列表 */
const laRecords = ref<any[]>([]);
const laSaveDialog = ref(false);
const laSaveName = ref('');
const laSavingRecord = ref(false);
/** 强制重建 <video> 元素的 key，解决复用旧 DOM 导致无画面 */
const laVideoKey = ref(0);
let laPollTimer: ReturnType<typeof setInterval> | null = null;
/** LiveAct 视频预览 */
const laVideoEl = ref<HTMLVideoElement | null>(null);
let laHls: Hls | null = null;
/** 右面板 preveiw URL（数字人照片） */
const laPreviewUrl = computed(() => {
  const dh = liveActDetailItem.value;
  return dh ? (dh.previewUrl || (dh as any).preview_url || '') : '';
});
/** 右面板当前态：idle(照片) / generating(照片+加载) / streaming(视频) */
const laVideoPanel = ref(false);

/** 切换到视频播放面板（由 half-progress 触发） */
function openVideoPanel() {
  laIsLocal.value = false;
  laVideoPanel.value = true;
}

function closeVideoPanel() {
  if (laHls) { laHls.destroy(); laHls = null; }
  laVideoPanel.value = false;
  laIsLocal.value = false;
  // 清理本地视频 blob URL
  if (laLocalVideoUrl.value) {
    URL.revokeObjectURL(laLocalVideoUrl.value);
    laLocalVideoUrl.value = '';
  }
}

/** 在已打开的面板上加载 HLS 视频流 */
async function loadLiveActHls(streamUrl: string) {
  // 销毁旧 HLS 实例但不关面板
  if (laHls) { laHls.destroy(); laHls = null; }
  // 标记为 HLS 实时流模式
  laIsLocal.value = false;

  await nextTick();
  let video: HTMLVideoElement | null = null;
  for (let i = 0; i < 5; i++) {
    video = laVideoEl.value;
    if (video) break;
    await new Promise(r => setTimeout(r, 100));
  }
  if (!video) {
    console.warn('[LiveAct] 视频元素未能在 DOM 中找到');
    return;
  }

  console.log('[LiveAct] 开始加载 HLS 流:', streamUrl);

  const token = localStorage.getItem('auth_token') || '';

  if (Hls.isSupported()) {
    laHls = new Hls({
      enableWorker: false,
      lowLatencyMode: true,
      xhrSetup: (xhr) => {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      },
    });
    laHls.loadSource(streamUrl);
    laHls.attachMedia(video);
    laHls.on(Hls.Events.MANIFEST_PARSED, () => {
      console.log('[LiveAct] HLS manifest 解析成功，开始播放');
      video!.play().catch(e => console.warn('[LiveAct] 视频自动播放失败:', e));
    });
    laHls.on(Hls.Events.ERROR, (_event, data) => {
      console.error('[LiveAct] HLS 错误:', data.type, data.details, 'fatal:', data.fatal);
      if (data.fatal) {
        // 致命错误时销毁实例，面板保持打开，等下次轮询重试
        console.error('[LiveAct] 致命错误，销毁实例，等待重试');
        laHls?.destroy();
        laHls = null;
      }
    });
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = streamUrl;
    video.play().catch(e => console.warn('[LiveAct] 视频自动播放失败:', e));
  } else {
    console.warn('[LiveAct] 浏览器不支持 HLS 播放');
  }
}
/** 进行中的操作：上线可能要几十秒，需要明确 loading 反馈 */
const busyId = ref<string | null>(null);
const busyKind = ref<'online' | 'offline' | 'download' | 'verify' | null>(null);
const busyElapsed = ref(0);
let statusPollTimer: ReturnType<typeof setInterval> | null = null;
let busyTickTimer: ReturnType<typeof setInterval> | null = null;
let statusPollInFlight = false;

const previewImageUrl = computed(() =>
  previewItem.value ? previewOf(previewItem.value) : '',
);
const previewImageTitle = computed(() => previewItem.value?.name || '');

const laProgressPct = computed(() => {
  if (laDone.value) return 100;
  if (!laTotalChunks.value || laTotalChunks.value <= 0) {
    // 预热阶段（total_chunks 为 null）：按阶段给估计值
    if (laStage.value === 'audio_ready') return 5;
    if (laStage.value === 'ffmpeg_ready') return 10;
    return 0;
  }
  return Math.min(99, Math.round((laGeneratedChunks.value / laTotalChunks.value) * 100));
});
const laStageLabel = computed(() => {
  // status 优先：completed/error 覆盖 stage
  if (laStatus.value === 'error') return '错误';
  if (laStatus.value === 'done') return '完成';
  // stage 详情
  switch (laStage.value) {
    case 'queued': return '排队中（等待 GPU）';
    case 'audio_ready': return '音频预处理完成';
    case 'ffmpeg_ready': return '推流器已启动';
    case 'generating': return `生成视频帧 (${laGeneratedChunks.value}${laTotalChunks.value ? '/' + laTotalChunks.value : ''})`;
    case 'done': return '生成完成';
    default: return laStage.value || laStatus.value || '等待中';
  }
});

const form = reactive({
  name: '',
  code: '',
  avatar_name: '',
  preview_url: '',
  description: '',
  // LiveAct 生成参数
  fps: 25 as number,
  use_gpu: false,
  enable_fast_mode: false,
  debug: false,
  sample_rate: 24000 as number,
  liveact_play_threshold: 0 as number,
  // LiteAvatar
  auto_download: true,
  cache_in_memory: false,
  enabled: true,
});

function normalize(raw: Record<string, unknown>): DigitalHuman {
  return raw as DigitalHuman;
}

function previewOf(item: DigitalHuman) {
  return item.previewUrl || item.preview_url || '';
}

function avatarNameOf(item: DigitalHuman) {
  return item.avatarName || item.avatar_name || '';
}

function resourceStatusOf(item: DigitalHuman) {
  return item.resourceStatus || item.resource_status || 'missing';
}

function isOnline(item: DigitalHuman) {
  if (typeof item.isOnline === 'boolean') return item.isOnline;
  if (typeof item.is_online === 'boolean') return item.is_online;
  return item.online === 1;
}

/** Live2D 数字人判断 */
function isLive2D(item: DigitalHuman) {
  return (item.engine || 'liteavatar') === 'live2d';
}

/** LiveAct 数字人判断 */
function isLiveAct(item: DigitalHuman) {
  return (item.engine || 'liteavatar') === 'liveact';
}

function oacUpOf(item: DigitalHuman) {
  const v = (item as Record<string, unknown>).oac_up ?? (item as Record<string, unknown>).oacUp;
  return v === true || v === 1;
}

function cacheStatusOf(item: DigitalHuman) {
  return String(item.cacheStatus || item.cache_status || '').trim();
}

function memoryStatusOf(item: DigitalHuman) {
  const raw = (item as Record<string, unknown>).memory_status
    ?? (item as Record<string, unknown>).memoryStatus;
  if (typeof raw === 'string' && raw.trim()) {
    return raw.trim();
  }
  const cs = cacheStatusOf(item);
  if (cs === 'warm') return 'loaded';
  if (cs === 'pending') return 'loading';
  return 'unloaded';
}

/** 驻内存标识文案（在线时第二枚角标） */
function memoryLabel(item: DigitalHuman) {
  const fromServer = (item as Record<string, unknown>).memory_label
    ?? (item as Record<string, unknown>).memoryLabel;
  if (typeof fromServer === 'string' && fromServer.trim()) {
    return fromServer.trim();
  }
  switch (memoryStatusOf(item)) {
    case 'loaded':
      return '已驻内存';
    case 'loading':
      return '驻入中';
    default:
      return '未驻内存';
  }
}

function memoryChipClass(item: DigitalHuman) {
  switch (memoryStatusOf(item)) {
    case 'loaded':
      return 'dh-card__chip--memory-loaded';
    case 'loading':
      return 'dh-card__chip--memory-loading';
    default:
      return 'dh-card__chip--memory-unloaded';
  }
}

function statusLabel(item: DigitalHuman) {
  const fromServer = (item as Record<string, unknown>).status_label
    ?? (item as Record<string, unknown>).statusLabel;
  if (typeof fromServer === 'string' && fromServer.trim()) {
    return fromServer.trim();
  }
  if ((item.enabled ?? 1) === 0) return '已禁用';
  if (isLive2D(item) || isLiveAct(item)) return isOnline(item) ? '在线' : '已下线';
  if (!oacUpOf(item) && (item.online === 1 || item.is_online)) return 'OAC离线';
  if (isOnline(item)) {
    return '在线';
  }
  const rs = resourceStatusOf(item);
  if (rs === 'ready') return '资源就绪';
  if (rs === 'downloading' || rs === 'pending') return '下载中';
  if (rs === 'error') return '异常';
  return '未下载';
}

function statusClass(item: DigitalHuman) {
  if (isBusy(item.id)) return 'dh-card__badge--pending';
  const label = statusLabel(item);
  if (label.startsWith('在线')) return 'dh-card__badge--online';
  if (label === '资源就绪') return 'dh-card__badge--ready';
  if (label === '下载中') return 'dh-card__badge--pending';
  if (label === 'OAC离线' || label === '异常' || label === '已禁用') return 'dh-card__badge--offline';
  return 'dh-card__badge--offline';
}

function isBusy(id: string) {
  return busyId.value === id;
}

function isBusyKind(id: string, kind: typeof busyKind.value) {
  return busyId.value === id && busyKind.value === kind;
}

function busyLabel(id: string) {
  if (!isBusy(id)) return '';
  switch (busyKind.value) {
    case 'online':
      return '正在上线（注册实例 / 可选预热）…';
    case 'offline':
      return '正在下线…';
    case 'download':
      return '提交下载…';
    case 'verify':
      return '验证中…';
    default:
      return '处理中…';
  }
}

function displayStatus(item: DigitalHuman) {
  if (isBusyKind(item.id, 'online')) return `上线中 ${busyElapsed.value}s`;
  if (isBusyKind(item.id, 'offline')) return `下线中 ${busyElapsed.value}s`;
  if (isBusyKind(item.id, 'download')) return '提交中';
  if (isBusyKind(item.id, 'verify')) return '验证中';
  return statusLabel(item);
}

/** 资源未就绪时才展示「下载」 */
function needsDownload(item: DigitalHuman) {
  const rs = resourceStatusOf(item);
  return rs !== 'ready' && rs !== 'downloading' && rs !== 'pending';
}

/** 当前卡片可见操作数：LiveAct 5个，Live2D 4个，LiteAvatar 3~4个 */
function actionCount(item: DigitalHuman) {
  if (isLiveAct(item)) return 5;
  if (isLive2D(item)) return 4;
  return 3 + (needsDownload(item) ? 1 : 0);
}

function beginBusy(id: string, kind: NonNullable<typeof busyKind.value>, tip: string) {
  busyId.value = id;
  busyKind.value = kind;
  busyElapsed.value = 0;
  if (busyTickTimer) clearInterval(busyTickTimer);
  busyTickTimer = setInterval(() => {
    busyElapsed.value += 1;
  }, 1000);
  toast.info(tip, 4000);
}

function endBusy() {
  if (busyTickTimer) {
    clearInterval(busyTickTimer);
    busyTickTimer = null;
  }
  busyId.value = null;
  busyKind.value = null;
  busyElapsed.value = 0;
}

async function loadList(silent = false, force = false): Promise<boolean> {
  if (statusPollInFlight && silent && !force) return true;
  if (!silent) loading.value = true;
  statusPollInFlight = true;
  try {
    const { data } = await client.get('/digital-humans');
    items.value = (data.data || []).map((x: Record<string, unknown>) => normalize(x));
    lastVerifiedAt.value = new Date().toLocaleTimeString();
    return true;
  } catch (e) {
    console.error(e);
    if (!silent) toast.error('加载数字人列表失败');
    return false;
  } finally {
    statusPollInFlight = false;
    if (!silent) loading.value = false;
  }
}

/** 手动刷新：对账磁盘资源 + OAC 在线状态，不整页 loading */
async function refreshStatus() {
  if (refreshing.value || busyId.value) return;
  refreshing.value = true;
  try {
    const ok = await loadList(true, true);
    if (ok) toast.success('状态已刷新');
    else toast.error('刷新失败');
  } finally {
    refreshing.value = false;
  }
}

/** 刷新单张卡片状态 */
async function refreshCard(item: DigitalHuman) {
  if (busyId.value || cardRefreshingId.value) return;
  cardRefreshingId.value = item.id;
  try {
    const { data } = await client.get(`/digital-humans/${item.id}`);
    const next = normalize((data.data || {}) as Record<string, unknown>);
    const idx = items.value.findIndex((x) => x.id === item.id);
    if (idx >= 0) {
      items.value[idx] = next;
    }
    lastVerifiedAt.value = new Date().toLocaleTimeString();
    toast.success(`「${item.name}」状态已刷新`);
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '刷新失败');
  } finally {
    cardRefreshingId.value = null;
  }
}

function startStatusPoll() {
  if (statusPollTimer) return;
  statusPollTimer = setInterval(() => {
    void loadList(true);
  }, STATUS_POLL_MS);
}

function stopStatusPoll() {
  if (statusPollTimer) {
    clearInterval(statusPollTimer);
    statusPollTimer = null;
  }
}

/** 兼容旧调用：状态轮询已覆盖下载进度，无需单独下载轮询 */
function startDownloadPoll() {
  startStatusPoll();
}

function flag(item: DigitalHuman, key: 'auto_download' | 'cache_in_memory') {
  const camel = key === 'auto_download' ? 'autoDownload' : 'cacheInMemory';
  const v = (item as Record<string, unknown>)[camel] ?? (item as Record<string, unknown>)[key];
  return v === 1 || v === true;
}

function openCreate() {
  editingId.value = null;
  Object.assign(form, {
    name: '', code: '', avatar_name: '', preview_url: '', description: '',
    fps: 25, use_gpu: false, enable_fast_mode: false, debug: false, sample_rate: 24000,
    liveact_play_threshold: 0,
    auto_download: true, cache_in_memory: false, enabled: true,
  });
  showForm.value = true;
}

function openEdit(item: DigitalHuman) {
  editingId.value = item.id;
  // 编辑时自动切换到对应引擎 Tab
  const eng = item.engine || 'liteavatar';
  if (eng === 'live2d' || eng === 'liveact' || eng === 'liteavatar') {
    activeTab.value = eng as 'live2d' | 'liveact' | 'liteavatar';
  }
  Object.assign(form, {
    name: item.name || '',
    code: item.code || '',
    avatar_name: avatarNameOf(item),
    preview_url: previewOf(item),
    description: item.description || '',
    // LiveAct 生成参数（DB 中存的默认值）
    fps: (item as Record<string, unknown>).fps ?? 25,
    use_gpu: ((item as Record<string, unknown>).use_gpu ?? 0) === 1,
    enable_fast_mode: ((item as Record<string, unknown>).enable_fast_mode ?? 0) === 1,
    debug: ((item as Record<string, unknown>).debug ?? 0) === 1,
    sample_rate: (item as Record<string, unknown>).sample_rate ?? 24000,
    liveact_play_threshold: (item as Record<string, unknown>).liveact_play_threshold ?? 0,
    auto_download: flag(item, 'auto_download'),
    cache_in_memory: flag(item, 'cache_in_memory'),
    enabled: (item.enabled ?? 1) === 1,
  });
  showForm.value = true;
}

function closeForm() { showForm.value = false; }

function openPreview(item: DigitalHuman) {
  const url = previewOf(item);
  if (!url) return;
  previewItem.value = item;
  showPreview.value = true;
}

function closePreview() {
  showPreview.value = false;
  previewItem.value = null;
}

// ======== LiveAct 详情 / 生成测试 ========

function openLiveActDetail(item: DigitalHuman) {
  liveActDetailItem.value = item;
  resetLiveActTest();
  showLiveActDetail.value = true;
  // 加载生成记录
  nextTick(() => { loadGenerationRecords(); });
}

function closeLiveActDetail() {
  stopLiveActPoll();
  closeVideoPanel();
  showLiveActDetail.value = false;
  liveActDetailItem.value = null;
}

function resetLiveActTest() {
  laAudioBase64.value = '';
  laAudioName.value = '';
  laFps.value = 20;
  laPrompt.value = '';
  laPromptItems.value = [{ from: 0, to: 2, text: '' }];
  laStreamAudio.value = true;
  laGenerating.value = false;
  laTaskId.value = '';
  laStatus.value = '';
  laStage.value = '';
  laMessage.value = '';
  laDone.value = false;
  laError.value = '';
  laTotalChunks.value = null;
  laGeneratedChunks.value = 0;
  laStreamReady.value = false;
  laStreamUrl.value = '';
  laDownloading.value = false;
  laLocalBuilding.value = false;
  laLocalVideoUrl.value = '';
  stopLiveActPoll();
  closeVideoPanel();
  if (laAudioInput.value) laAudioInput.value.value = '';
}

// ── 提示词编辑器操作 ──────────────────────────────────

/** 添加一行提示词（自动计算时间） */
function addPromptItem() {
  const items = laPromptItems.value;
  const last = items[items.length - 1];
  const nextFrom = last ? last.to : 0;
  items.push({ from: nextFrom, to: nextFrom + 2, text: '' });
}

/** 删除指定行（至少保留一行） */
function removePromptItem(idx: number) {
  if (laPromptItems.value.length <= 1) return;
  laPromptItems.value.splice(idx, 1);
}

// ── 拖拽排序 ──
let _dragIdx = -1;
function onPromptDragStart(e: DragEvent, idx: number) {
  _dragIdx = idx;
  if (e.dataTransfer) {
    e.dataTransfer.effectAllowed = 'move';
  }
}
function onPromptDragOver(e: DragEvent, _idx: number) {
  e.dataTransfer!.dropEffect = 'move';
}
function onPromptDrop(e: DragEvent, idx: number) {
  if (_dragIdx >= 0 && _dragIdx !== idx) {
    const items = laPromptItems.value;
    const moved = items.splice(_dragIdx, 1)[0];
    items.splice(idx, 0, moved);
  }
  _dragIdx = -1;
}

function handleLiveActAudioUpload(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0];
  if (!file) return;
  if (!file.type.includes('wav') && !file.name.endsWith('.wav')) {
    toast.error('请选择 WAV 格式音频文件');
    return;
  }
  if (file.size > 20 * 1024 * 1024) {
    toast.error('音频文件不能超过 20MB');
    return;
  }
  laAudioName.value = file.name;
  const reader = new FileReader();
  reader.onload = () => {
    const result = reader.result as string;
    laAudioBase64.value = result.split(',')[1] || result;
  };
  reader.onerror = () => toast.error('音频读取失败');
  reader.readAsDataURL(file);
}

async function runLiveActGenerate() {
  if (!liveActDetailItem.value || !laAudioBase64.value) return;
  laGenerating.value = true;
  laError.value = '';
  laTaskId.value = '';
  laStreamUrl.value = '';
  laDone.value = false;

  // 重置视频面板（重新生成时要销毁旧 HLS 实例）
  stopLiveActPoll(); // 先停旧轮询
  closeVideoPanel(); // 销毁旧 hls 实例

  try {
    const dh = liveActDetailItem.value;
    const previewUrl = dh.previewUrl || dh.preview_url || '';
    if (!previewUrl) {
      throw new Error('数字人未配置参考图（preview_url）');
    }

    const { data } = await client.post(`/digital-humans/${dh.id}/liveact/start-stream`, {
      image_url: previewUrl,
      audio_base64: laAudioBase64.value,
      fps: laFps.value,
      main_prompt: laPrompt.value.trim() || '一个人在说话',
      prompt_json: laPromptJson.value.trim() || '',
      stream_with_audio: laStreamAudio.value ? 'true' : 'false',
    });

    const result = (data as { data?: Record<string, unknown> })?.data || {};
    laTaskId.value = String(result.task_id || '');
    laStreamUrl.value = String(result.stream_url || '');
    laStage.value = String(result.status || 'queued');
    laMessage.value = '任务已提交，等待 GPU 处理';

    // ★ 不立即打开视频面板 — 等 generated>=total/2 时在 poll 中触发
    toast.success('生成任务已提交');
    startLiveActPoll();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message
      || (e as { message?: string })?.message || '生成失败';
    laError.value = msg;
    toast.error(msg);
  } finally {
    laGenerating.value = false;
  }
}

function startLiveActPoll() {
  stopLiveActPoll();
  laPollTimer = setInterval(() => {
    void refreshLiveActStatus();
  }, 2000);
  void refreshLiveActStatus(); // 立刻查一次
}

function stopLiveActPoll() {
  if (laPollTimer) {
    clearInterval(laPollTimer);
    laPollTimer = null;
  }
}

async function refreshLiveActStatus() {
  if (!liveActDetailItem.value || !laTaskId.value) return;
  try {
    const { data } = await client.get(
      `/digital-humans/${liveActDetailItem.value.id}/liveact/task-status/${laTaskId.value}`,
    );
    const s = (data as { data?: Record<string, unknown> })?.data || {};
    // API 字段：status(queued/running/done/error), stage(queued/audio_ready/ffmpeg_ready/generating/done)
    laStatus.value = String(s.status || '');
    laStage.value = String(s.stage || '');
    laMessage.value = String(s.message || '');
    laDone.value = Boolean(s.is_done);
    laStreamReady.value = Boolean(s.stream_ready);
    laError.value = s.error ? String(s.error) : '';
    if (s.total_chunks != null) laTotalChunks.value = Number(s.total_chunks);
    laGeneratedChunks.value = Number(s.generated_chunks || 0);
    // stream_url 不变，保留首次获取的
    if (s.stream_url) laStreamUrl.value = String(s.stream_url);

    // ★ 规则：从数字人配置读取播放阈值
    //   0 或未设置 → 等 is_done（全部生成后再播）
    //   >0 → generated >= ceil(total * threshold / 100) 时播放
    if (!laVideoPanel.value && laStreamReady.value) {
      const proxyUrl = `/api/digital-humans/${liveActDetailItem.value!.id}/liveact/stream/${laTaskId.value}/live.m3u8`;
      const totalNum = laTotalChunks.value ?? 0;
      const thRaw = liveActDetailItem.value?.liveactPlayThreshold ?? liveActDetailItem.value?.liveact_play_threshold ?? 0;
      const th = Number(thRaw) || 0;

      let shouldPlay = false;
      if (th <= 0) {
        shouldPlay = laDone.value;
      } else if (totalNum > 0) {
        const needChunks = Math.max(1, Math.ceil(totalNum * th / 100));
        shouldPlay = laGeneratedChunks.value >= needChunks;
      }

      if (shouldPlay) {
        laMessage.value = th > 0 ? `${th}% 已生成，开始播放` : '全部生成，开始播放';
        openVideoPanel();
        loadLiveActHls(proxyUrl);
      }
    }

    if (laDone.value) {
      // 已完成但还没切换到视频面板（兜底）
      if (!laVideoPanel.value && laStreamReady.value) {
        openVideoPanel();
        const proxyUrl = `/api/digital-humans/${liveActDetailItem.value!.id}/liveact/stream/${laTaskId.value}/live.m3u8`;
        loadLiveActHls(proxyUrl);
      }
      stopLiveActPoll();
      toast.success('生成完成！');
    }
  } catch {
    // 轮询失败静默忽略
  }
}

/** 基于本地缓存的 ts 分片 + Hls.js 播放 */
async function buildLocalVideo() {
  if (!liveActDetailItem.value) return;
  laLocalBuilding.value = true;
  try {
    const dh = liveActDetailItem.value;

    // 销毁可能存在的 HLS 实例
    if (laHls) { laHls.destroy(); laHls = null; }

    // 强制重建 <video> 元素（key++ 让 Vue 创建全新 DOM）
    laVideoKey.value++;
    laIsLocal.value = true;
    laVideoPanel.value = true;
    await nextTick();

    let video = laVideoEl.value;
    for (let i = 0; i < 10 && !video; i++) {
      await new Promise(r => setTimeout(r, 50));
      video = laVideoEl.value;
    }
    if (!video) throw new Error('视频元素未能在 DOM 中找到');

    const token = localStorage.getItem('auth_token') || '';
    const proxyUrl = `/api/digital-humans/${dh.id}/liveact/local-stream/live.m3u8`;

    if (Hls.isSupported()) {
      laHls = new Hls({
        enableWorker: false,
        lowLatencyMode: false,
        xhrSetup: (xhr) => {
          xhr.setRequestHeader('Authorization', `Bearer ${token}`);
        },
      });
      laHls.loadSource(proxyUrl);
      laHls.attachMedia(video);
      laHls.on(Hls.Events.MANIFEST_PARSED, () => {
        video!.play().catch(e => console.warn('[LiveAct] 本地播放失败:', e));
      });
      laHls.on(Hls.Events.ERROR, (_event, data) => {
        if (data.fatal) { laHls?.destroy(); laHls = null; }
      });
    } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
      video.src = proxyUrl;
      video.play().catch(e => console.warn('[LiveAct] 本地播放失败:', e));
    } else {
      throw new Error('浏览器不支持 HLS 播放');
    }

    toast.success('本地视频加载完成');
  } catch (e: unknown) {
    const msg = (e as { message?: string })?.message || '本地播放失败';
    toast.error(msg);
  } finally {
    laLocalBuilding.value = false;
  }
}

async function copyLiveActStreamUrl() {
  try {
    await navigator.clipboard.writeText(laStreamUrl.value);
    toast.success('已复制流地址');
  } catch {
    toast.error('复制失败');
  }
}

/** 下载生成完成的 LiveAct 视频 */
async function downloadLiveActVideo() {
  if (!liveActDetailItem.value || !laTaskId.value || !laDone.value) return;
  laDownloading.value = true;
  try {
    const dh = liveActDetailItem.value;
    const token = localStorage.getItem('auth_token') || '';
    // 使用 fetch 直接下载二进制文件，避免 axios 将大文件加载到内存
    const resp = await fetch(
      `/api/digital-humans/${dh.id}/liveact/download/${laTaskId.value}`,
      { headers: { Authorization: `Bearer ${token}` } },
    );
    if (!resp.ok) {
      if (resp.status === 409) {
        const errData = await resp.json().catch(() => null);
        throw new Error(errData?.message || '视频尚未生成完成');
      }
      throw new Error(`下载失败 (HTTP ${resp.status})`);
    }
    const blob = await resp.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `liveact_${laTaskId.value}.mp4`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
    toast.success('视频下载完成');
  } catch (e: unknown) {
    const msg = (e as { message?: string })?.message || '下载失败';
    toast.error(msg);
  } finally {
    laDownloading.value = false;
  }
}

/** 打开保存名称弹窗 */
function openSaveDialog() {
  laSaveName.value = '';
  laSaveDialog.value = true;
}

/** 保存生成记录到 MinIO */
async function saveGenerationRecord() {
  if (!liveActDetailItem.value || !laTaskId.value || laSavingRecord.value) return;
  laSavingRecord.value = true;
  const dh = liveActDetailItem.value;
  try {
    const { data } = await client.post(
      `/digital-humans/${dh.id}/liveact/save-generation`,
      {
        task_id: laTaskId.value,
        record_name: laSaveName.value.trim(),
        audio_url: '',
        image_url: dh.previewUrl || (dh as any).preview_url || '',
      },
    );
    toast.success('已保存到 MinIO');
    laSaveDialog.value = false;
    await loadGenerationRecords();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message
      || (e as { message?: string })?.message || '保存失败';
    toast.error(msg);
  } finally {
    laSavingRecord.value = false;
  }
}

/** 加载生成记录列表 */
async function loadGenerationRecords() {
  if (!liveActDetailItem.value) return;
  const dh = liveActDetailItem.value;
  try {
    const { data } = await client.get(`/digital-humans/${dh.id}/liveact/records`);
    laRecords.value = (data as any)?.data || [];
  } catch (e: unknown) {
    console.error('加载生成记录失败:', e);
  }
}

/** 下载记录中的视频 */
async function downloadRecordVideo(rec: any) {
  laDownloading.value = true;
  try {
    const mp4Url = rec.mp4_url || '';
    if (mp4Url) {
      const resp = await fetch(mp4Url);
      if (!resp.ok) throw new Error(`下载失败 (HTTP ${resp.status})`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = (rec.record_name || 'liveact_video') + '.mp4';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      toast.success('下载完成');
    } else {
      const dh = liveActDetailItem.value;
      if (!dh) return;
      const resp = await fetch(
        `/api/digital-humans/${dh.id}/liveact/download/${rec.task_id}`,
        { headers: { Authorization: `Bearer ${localStorage.getItem('auth_token') || ''}` } },
      );
      if (!resp.ok) throw new Error(`下载失败 (HTTP ${resp.status})`);
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = (rec.record_name || 'liveact_video') + '.mp4';
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      toast.success('下载完成');
    }
  } catch (e: unknown) {
    const msg = (e as { message?: string })?.message || '下载失败';
    toast.error(msg);
  } finally {
    laDownloading.value = false;
  }
}

/** 播放生成记录中的视频（通过后端代理，解决 CORS + 相对路径问题） */
async function playRecordVideo(rec: any) {
  const dh = liveActDetailItem.value;
  if (!dh) return;

  // 销毁可能存在的 HLS 实例
  if (laHls) { laHls.destroy(); laHls = null; }

  // 强制重建 <video> 元素
  laVideoKey.value++;
  laIsLocal.value = true;
  laVideoPanel.value = true;
  await nextTick();

  let video = laVideoEl.value;
  for (let i = 0; i < 10 && !video; i++) {
    await new Promise(r => setTimeout(r, 50));
    video = laVideoEl.value;
  }
  if (!video) {
    toast.error('视频元素未能在 DOM 中找到');
    return;
  }

  const token = localStorage.getItem('auth_token') || '';
  const proxyUrl = `/api/digital-humans/${dh.id}/liveact/record-stream/${rec.id}/live.m3u8`;
  console.log('[LiveAct] 播放记录:', rec.record_name, proxyUrl);

  if (Hls.isSupported()) {
    laHls = new Hls({
      enableWorker: false,
      lowLatencyMode: false,
      xhrSetup: (xhr) => {
        xhr.setRequestHeader('Authorization', `Bearer ${token}`);
      },
    });
    laHls.loadSource(proxyUrl);
    laHls.attachMedia(video);
    laHls.on(Hls.Events.MANIFEST_PARSED, () => {
      video!.play().catch(e => console.warn('[LiveAct] 播放记录失败:', e));
    });
    laHls.on(Hls.Events.ERROR, (_event, data) => {
      if (data.fatal) { laHls?.destroy(); laHls = null; }
    });
    toast.success(`正在播放: ${rec.record_name || '未命名'}`);
  } else if (video.canPlayType('application/vnd.apple.mpegurl')) {
    video.src = proxyUrl;
    video.play().catch(e => console.warn('[LiveAct] 原生播放失败:', e));
  } else {
    toast.error('浏览器不支持 HLS 播放');
  }
}

/** 重命名记录 */
async function renameRecord(rec: any) {
  const name = prompt('输入新名称:', rec.record_name || '');
  if (name === null) return;
  try {
    await client.put(`/liveact-records/${rec.id}/name`, { name: name.trim() });
    toast.success('已重命名');
    await loadGenerationRecords();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message
      || (e as { message?: string })?.message || '重命名失败';
    toast.error(msg);
  }
}

/** 删除记录 */
async function deleteRecord(rec: any) {
  if (!confirm(`确认删除「${rec.record_name || '未命名'}」？此操作不可撤销。`)) return;
  try {
    await client.delete(`/liveact-records/${rec.id}`);
    toast.success('已删除');
    await loadGenerationRecords();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message
      || (e as { message?: string })?.message || '删除失败';
    toast.error(msg);
  }
}

/** 格式化时间 */
function formatTime(ts: string | null) {
  if (!ts) return '';
  try {
    const d = new Date(ts);
    const pad = (n: number) => n.toString().padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  } catch {
    return ts;
  }
}

function baseNameFromFile(file: File): string {
  return file.name.replace(/\.[^.]+$/, '').trim();
}

function codeFromFileName(baseName: string): string {
  const slug = baseName.replace(/[^a-zA-Z0-9_-]/g, '_').replace(/_+/g, '_').replace(/^_|_$/g, '');
  return slug.slice(0, 32) || 'avatar';
}

async function handlePreviewUpload(e: Event) {
  const f = (e.target as HTMLInputElement).files?.[0];
  if (!f) return;
  if (!f.type.startsWith('image/')) return toast.error('请选择图片');
  if (f.size > 10 * 1024 * 1024) return toast.error('图片不能超过 10MB');

  const fileBaseName = baseNameFromFile(f);
  if (!editingId.value) {
    form.name = fileBaseName;
    if (!form.code.trim()) form.code = codeFromFileName(fileBaseName);
  }

  uploading.value = true;
  try {
    form.preview_url = await uploadAvatar(f);
    toast.success('预览图已上传');
  } catch (err) {
    toast.error(err instanceof Error ? err.message : '上传失败');
  } finally {
    uploading.value = false;
    (e.target as HTMLInputElement).value = '';
  }
}

async function handleSubmit() {
  if (!form.name.trim()) return toast.error('名称不能为空');
  if (!form.code.trim()) return toast.error('code 不能为空');
  if (activeTab.value !== 'liveact' && !form.avatar_name.trim()) return toast.error(
    activeTab.value === 'live2d' ? '请选择 Live2D 模型' : 'avatar_name 不能为空',
  );
  if (activeTab.value === 'liveact') {
    if (!form.avatar_name.trim()) return toast.error('LiveAct API 地址不能为空');
    if (!form.preview_url.trim()) return toast.error('LiveAct 需要上传参考图');
  }
  submitting.value = true;
  const isLiveActForm = activeTab.value === 'liveact';
  const isLive2DForm = activeTab.value === 'live2d';
  const payload: Record<string, unknown> = {
    name: form.name.trim(),
    code: form.code.trim(),
    engine: isLive2DForm ? 'live2d' : (isLiveActForm ? 'liveact' : 'liteavatar'),
    avatar_name: form.avatar_name.trim(),
    preview_url: form.preview_url.trim(),
    description: form.description.trim(),
    enabled: form.enabled,
  };
  if (!isLive2DForm && !isLiveActForm) {
    payload.auto_download = form.auto_download;
    payload.cache_in_memory = form.cache_in_memory;
  }
  if (isLiveActForm) {
    payload.fps = form.fps;
    payload.use_gpu = form.use_gpu ? 1 : 0;
    payload.enable_fast_mode = form.enable_fast_mode ? 1 : 0;
    payload.debug = form.debug ? 1 : 0;
    payload.sample_rate = form.sample_rate;
    payload.liveact_play_threshold = form.liveact_play_threshold;
  }
  try {
    if (editingId.value) {
      const { data } = await client.put(`/digital-humans/${editingId.value}`, payload);
      const payloadData = (data as { data?: Record<string, unknown>; message?: string })?.data;
      if (payloadData?.auto_download_started) {
        toast.success(String(payloadData.message || data.message || '已更新，资源已开始自动下载'));
        startDownloadPoll();
      } else {
        toast.success(data.message || '已更新');
      }
    } else {
      const { data } = await client.post('/digital-humans', payload);
      const payloadData = (data as { data?: Record<string, unknown>; message?: string })?.data;
      if (payloadData?.auto_download_started) {
        toast.success(String(payloadData.message || data.message || '已创建，资源已开始自动下载'));
        startDownloadPoll();
      } else {
        toast.success(data.message || '已创建');
      }
    }
    closeForm();
    await loadList();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '保存失败');
  } finally {
    submitting.value = false;
  }
}

function confirmDelete(item: DigitalHuman) {
  deletingItem.value = item;
  showDelete.value = true;
}

async function handleDelete() {
  if (!deletingItem.value) return;
  try {
    await client.delete(`/digital-humans/${deletingItem.value.id}`);
    toast.success('已删除');
    showDelete.value = false;
    await loadList();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '删除失败');
  }
}

async function runVerify(item: DigitalHuman) {
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/verify-download`);
    const v = data.data;
    const checks = (v?.checks as string[])?.join('；') || '验证通过';
    toast.success(`可下载: ${v?.can_download ? '是' : '否'} — ${checks}`);
    // 手动验证后立刻对账一次，刷新右上角徽章
    await loadList(true);
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '验证失败');
  }
}

async function runDownload(item: DigitalHuman) {
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/download`);
    toast.success(data.message || '下载已提交，请等待资源就绪');
    await loadList(true);
    startDownloadPoll();
  } catch (e: unknown) {
    const msg = (e as { response?: { data?: { message?: string } } })?.response?.data?.message;
    toast.error(msg || '下载失败');
  }
}

async function runOnline(item: DigitalHuman) {
  if (busyId.value) return;
  const wantCache = flag(item, 'cache_in_memory');
  const tip = wantCache
    ? `「${item.name}」开始上线：会后台预热常驻 worker，请稍候（最长约 3 分钟）…`
    : `「${item.name}」开始上线：仅注册实例，通常很快…`;
  beginBusy(item.id, 'online', tip);
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/online`, null, {
      timeout: ONLINE_TIMEOUT_MS,
    });
    const payload = (data as { data?: Record<string, unknown>; message?: string })?.data;
    const msg = String(payload?.message || data.message || '已上线');
    if (payload?.auto_download_started) {
      toast.success(msg);
      startDownloadPoll();
    } else if (payload?.warm_pending) {
      toast.success(msg || '已上线，正在后台预热（可先打开展示页）');
      startStatusPoll();
    } else {
      toast.success(msg);
    }
    await loadList();
  } catch (e: unknown) {
    const err = e as {
      code?: string;
      message?: string;
      response?: { data?: { message?: string } };
    };
    const msg = err?.response?.data?.message
      || (err?.code === 'ECONNABORTED'
        ? '上线超时（已等约 3 分钟）：请确认 OAC 已重启到最新代码，或先取消「常驻内存」再试'
        : null)
      || err?.message
      || '上线失败';
    toast.error(msg);
  } finally {
    endBusy();
  }
}

async function runOffline(item: DigitalHuman) {
  if (busyId.value) return;
  beginBusy(item.id, 'offline', `「${item.name}」正在下线…`);
  try {
    const { data } = await client.post(`/digital-humans/${item.id}/offline`, null, {
      timeout: ONLINE_TIMEOUT_MS,
    });
    toast.success(data.message || '已下线');
    await loadList();
  } catch (e: unknown) {
    const err = e as {
      code?: string;
      message?: string;
      response?: { data?: { message?: string } };
    };
    const msg = err?.response?.data?.message
      || (err?.code === 'ECONNABORTED' ? '下线超时，请稍后重试或检查 OAC' : null)
      || err?.message
      || '下线失败';
    toast.error(msg);
  } finally {
    endBusy();
  }
}

useModal(showForm, closeForm);
useModal(showDelete, () => { showDelete.value = false; });
useModal(showPreview, closePreview);
useModal(showLiveActDetail, closeLiveActDetail);

onMounted(() => {
  void loadList();
  startStatusPoll();
});
onUnmounted(() => {
  stopStatusPoll();
  stopLiveActPoll();
  closeVideoPanel();
  endBusy();
});
</script>

<style scoped>
.dh-manager { width: 100%; box-sizing: border-box; }
.dh-title-row {
  display: flex;
  align-items: center;
  gap: 8px;
}
.dh-refresh-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  padding: 0;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-secondary);
  cursor: pointer;
}
.dh-refresh-btn:hover:not(:disabled) {
  color: var(--accent);
  border-color: var(--accent);
}
.dh-refresh-btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.dh-refresh-btn__icon--spin {
  animation: spin 0.7s linear infinite;
}
.dh-verified {
  color: var(--text-muted, #8b929a);
  font-size: 12px;
  font-weight: 400;
}
.dh-tabs {
  display: flex;
  gap: 0;
  margin-top: 16px;
  border-bottom: 2px solid var(--border-light);
}
.dh-tab {
  padding: 8px 20px;
  border: none;
  background: transparent;
  color: var(--text-secondary);
  font-size: 14px;
  font-weight: 500;
  cursor: pointer;
  border-bottom: 2px solid transparent;
  margin-bottom: -2px;
  transition: color 0.15s, border-color 0.15s;
}
.dh-tab:hover {
  color: var(--text-primary);
}
.dh-tab--active {
  color: var(--accent);
  border-bottom-color: var(--accent);
}
.dh-select {
  width: 100%;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 14px;
  box-sizing: border-box;
  cursor: pointer;
}
.card-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
  gap: 18px;
}
.dh-card {
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-lg);
  overflow: hidden;
  display: flex;
  flex-direction: column;
}
.dh-card--online { border-color: rgba(var(--accent-rgb), 0.5); }
.dh-card--busy { border-color: #d97706; box-shadow: 0 0 0 1px rgba(217, 119, 6, 0.25); }
.dh-card__busy {
  position: absolute;
  inset: 0;
  z-index: 2;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  background: rgba(10, 12, 16, 0.62);
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  text-align: center;
  padding: 12px;
  backdrop-filter: blur(2px);
}
.dh-card__busy .spinner {
  margin-right: 0;
  border-color: rgba(255, 255, 255, 0.25);
  border-top-color: #fff;
}
.dh-card__busy-sec {
  font-size: 12px;
  font-weight: 500;
  opacity: 0.85;
  font-variant-numeric: tabular-nums;
}
.dh-card__actions button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}
.dh-card__preview {
  position: relative;
  aspect-ratio: 3 / 4;
  min-height: 280px;
  background:
    radial-gradient(120% 80% at 50% 20%, rgba(var(--accent-rgb), 0.08), transparent 55%),
    var(--bg-elevated);
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}
.dh-card__preview img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  object-position: center top;
  display: block;
  transition: opacity 0.15s ease, transform 0.2s ease;
}
.dh-card__preview--clickable { cursor: zoom-in; }
.dh-card__preview--clickable:hover img { opacity: 0.94; transform: scale(1.01); }
.dh-card__placeholder {
  font-size: 56px;
  font-weight: 700;
  color: var(--text-muted);
}
.dh-card__badge {
  position: absolute;
  top: 10px;
  right: 10px;
  font-size: 11px;
  padding: 3px 9px;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.55);
  color: #fff;
  z-index: 1;
  backdrop-filter: blur(4px);
}
.dh-card__badges {
  position: absolute;
  top: 10px;
  right: 10px;
  z-index: 1;
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 4px;
}
.dh-card__badges .dh-card__badge {
  position: static;
}
.dh-card__badge--online { background: #059669; }
.dh-card__badge--ready { background: #0284c7; }
.dh-card__badge--pending { background: #d97706; }
.dh-card__badge--offline { background: #6b7280; }
.dh-card__refresh {
  position: absolute;
  top: 10px;
  left: 10px;
  z-index: 2;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  padding: 0;
  border: none;
  border-radius: 999px;
  background: rgba(0, 0, 0, 0.5);
  color: #fff;
  cursor: pointer;
  backdrop-filter: blur(4px);
}
.dh-card__refresh:hover:not(:disabled) {
  background: rgba(0, 0, 0, 0.7);
}
.dh-card__refresh:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.dh-card__chip--memory {
  font-size: 10px;
  padding: 3px 8px;
  border-radius: 999px;
  color: #fff;
  backdrop-filter: blur(4px);
}
.dh-card__chip--memory-loaded { background: rgba(5, 150, 105, 0.88); }
.dh-card__chip--memory-loading { background: rgba(217, 119, 6, 0.9); }
.dh-card__chip--memory-unloaded { background: rgba(75, 85, 99, 0.82); }
.dh-card__meta {
  position: absolute;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 1;
  padding: 28px 12px 12px;
  background: linear-gradient(to top, rgba(0, 0, 0, 0.72) 0%, rgba(0, 0, 0, 0.35) 55%, transparent 100%);
  pointer-events: none;
}
.dh-card__meta h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: #fff;
  line-height: 1.3;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  text-shadow: 0 1px 2px rgba(0, 0, 0, 0.35);
}
.dh-card__actions {
  display: grid;
  grid-template-columns: repeat(var(--action-count, 3), minmax(0, 1fr));
  gap: 6px;
  padding: 8px 10px 10px;
}
.dh-card__actions .btn-ghost {
  width: 100%;
  min-width: 0;
  justify-content: center;
  text-align: center;
  padding-left: 4px;
  padding-right: 4px;
}
.loading, .empty { text-align: center; padding: 60px 20px; color: var(--text-muted); }
.spinner { display: inline-block; width: 20px; height: 20px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; margin-right: 8px; vertical-align: middle; }
@keyframes spin { to { transform: rotate(360deg); } }
.modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.5); backdrop-filter: blur(6px); display: flex; align-items: center; justify-content: center; z-index: 1000; }
.modal { background: var(--bg-surface); border: 1px solid var(--border-light); border-radius: var(--radius-lg); padding: 24px; box-shadow: var(--shadow-lg); }
.form-modal { width: 520px; max-width: 90vw; max-height: 85vh; overflow-y: auto; }
.form-group { margin-bottom: 14px; }
.form-group label { display: block; font-size: 13px; color: var(--text-secondary); margin-bottom: 4px; font-weight: 500; }
.req { color: var(--error); }
.form-group input, .form-group textarea { width: 100%; padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm); background: var(--bg-elevated); color: var(--text-primary); font-size: 14px; box-sizing: border-box; }
.field-hint { font-size: 11px; color: var(--text-muted); margin-top: 4px; }
.form-row { display: flex; gap: 12px; flex-wrap: wrap; }
.flex-1 { flex: 1; min-width: 140px; }
.checkbox-item { display: flex; align-items: center; gap: 6px; font-size: 13px; margin-right: 12px; }
.form-actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 16px; }
.avatar-upload { display: flex; align-items: center; gap: 12px; }
.avatar-preview { width: 56px; height: 56px; border-radius: var(--radius-full); overflow: hidden; background: var(--bg-elevated); display: flex; align-items: center; justify-content: center; }
.avatar-preview-img { width: 100%; height: 100%; object-fit: cover; }
.avatar-preview-text { font-weight: 700; font-size: 22px; color: var(--text-muted); }
.btn-primary { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--accent); color: #fff; font-size: 14px; font-weight: 600; cursor: pointer; }
.btn-primary:disabled { opacity: 0.6; cursor: not-allowed; }
.btn-ghost { padding: 6px 14px; border: 1px solid var(--border); border-radius: var(--radius-sm); background: transparent; color: var(--text-primary); font-size: 13px; cursor: pointer; }
.btn-ghost--primary { border-color: var(--accent); color: var(--accent); }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); }
.btn-sm { padding: 4px 10px; font-size: 12px; }
.btn-danger { padding: 8px 20px; border: none; border-radius: var(--radius-sm); background: var(--error); color: #fff; cursor: pointer; }

.preview-lightbox {
  position: fixed;
  inset: 0;
  z-index: 1100;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(0, 0, 0, 0.82);
  backdrop-filter: blur(8px);
}
.preview-lightbox__close {
  position: absolute;
  top: 16px;
  right: 20px;
  width: 40px;
  height: 40px;
  border: none;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.12);
  color: #fff;
  font-size: 28px;
  line-height: 1;
  cursor: pointer;
}
.preview-lightbox__close:hover { background: rgba(255, 255, 255, 0.22); }
.preview-lightbox__figure {
  margin: 0;
  max-width: min(92vw, 960px);
  max-height: 90vh;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 12px;
}
.preview-lightbox__figure img {
  max-width: 100%;
  max-height: calc(90vh - 48px);
  object-fit: contain;
  border-radius: var(--radius-md);
  box-shadow: 0 24px 80px rgba(0, 0, 0, 0.45);
}
.preview-lightbox__figure figcaption {
  color: rgba(255, 255, 255, 0.85);
  font-size: 14px;
  text-align: center;
}

/* LiveAct 详情弹窗 */
.liveact-detail-modal {
  width: 960px;
  max-width: 92vw;
  max-height: 88vh;
  overflow-y: auto;
}
.liveact-detail-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.liveact-detail-head h2 { margin: 0; font-size: 18px; }
.liveact-detail-close {
  width: 32px; height: 32px;
  border: 1px solid var(--border-light);
  border-radius: 6px;
  background: transparent;
  color: var(--text-muted);
  font-size: 18px;
  cursor: pointer;
  display: flex; align-items: center; justify-content: center;
}
.liveact-detail-close:hover { color: var(--text-primary); background: var(--bg-elevated); }
.liveact-detail-body { display: flex; flex-direction: column; gap: 18px; }
.liveact-detail-info {
  padding: 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: var(--bg-elevated);
}
.liveact-detail-row {
  display: flex; align-items: baseline; gap: 8px;
  padding: 4px 0;
}
.liveact-detail-label {
  flex-shrink: 0;
  width: 64px;
  font-size: 12px; color: var(--text-muted);
}
.liveact-detail-api { font-size: 12px; word-break: break-all; }
.liveact-detail-desc { font-size: 13px; color: var(--text-secondary); }
.liveact-status-online { color: #059669; font-weight: 600; font-size: 13px; }
.liveact-status-offline { color: #6b7280; font-weight: 600; font-size: 13px; }

/* ── 两栏布局 ────────────────────────────── */
.liveact-detail-layout {
  display: flex;
  gap: 16px;
  min-height: 420px;
}
.liveact-detail-main {
  flex: 0 0 340px;
  min-width: 0;
}
.liveact-detail-player {
  flex: 1;
  min-width: 280px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: var(--bg-deep);
  overflow: hidden;
  display: flex;
  flex-direction: column;
  position: relative;
}

/* 本地视频模式：与照片态一致，撑满播放区 */
.liveact-detail-player--local {
  flex: 1;
}

/* ★ 态0/1: 照片态 + 生成中覆盖 */
.liveact-detail-player--photo,
.liveact-detail-player--generating {
  align-items: center;
  justify-content: center;
  background: #1a1a1f;
}
.liveact-player-photo {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}

/* 生成中动画覆盖层（覆盖在照片上方） */
.liveact-player-generating {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 16px;
  pointer-events: none;
  z-index: 2;
}
.liveact-detail-player--generating .liveact-player-photo {
  filter: brightness(0.65);
  transition: filter 0.3s;
}

/* 旋转环容器 */
.liveact-generating-ring {
  width: 64px;
  height: 64px;
  position: relative;
}

/* 旋转动画 */
.liveact-generating-spinner {
  width: 56px;
  height: 56px;
  border: 3px solid rgba(255,255,255,0.15);
  border-top-color: rgba(255,255,255,0.85);
  border-radius: 50%;
  animation: la-ring-spin 0.9s linear infinite;
  position: absolute;
  top: 4px;
  left: 4px;
}
@keyframes la-ring-spin { to { transform: rotate(360deg); } }

.liveact-generating-text {
  color: rgba(255,255,255,0.85);
  font-size: 13px;
  text-align: center;
  line-height: 1.6;
  display: flex;
  align-items: center;
  gap: 6px;
}

/* 照片态底部进度条 */
.liveact-photo-progress {
  position: absolute;
  bottom: 0;
  left: 0;
  right: 0;
  height: 3px;
  background: rgba(255,255,255,0.1);
  z-index: 3;
}
.liveact-photo-progress-fill {
  height: 100%;
  background: linear-gradient(90deg, #059669, #10b981);
  transition: width 0.4s ease;
  border-radius: 0 2px 2px 0;
}

/* 空状态（无照片时） */
.liveact-player-empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 20px;
}
.liveact-player-empty-hint {
  font-size: 13px;
  color: var(--text-muted);
  text-align: center;
}
.liveact-player-empty-sub {
  font-size: 11px;
  color: var(--text-muted);
  opacity: 0.7;
  text-align: center;
}

/* 本地视频按钮（位于信息区） */
.liveact-local-row {
  padding-top: 8px;
  border-top: 1px solid var(--border-light);
  margin-top: 4px;
}
.liveact-local-build-btn {
  padding: 6px 16px;
  border: 1px solid #059669;
  border-radius: var(--radius-sm);
  background: #059669;
  color: #fff;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  transition: background 0.2s;
  white-space: nowrap;
}
.liveact-local-build-btn:hover:not(:disabled) {
  background: #047857;
}
.liveact-local-build-btn:disabled {
  opacity: 0.65;
  cursor: not-allowed;
}

/* 播放器头部 */
.liveact-player-header {
  display: flex; align-items: center; justify-content: space-between;
  padding: 8px 12px;
  background: var(--bg-surface);
  border-bottom: 1px solid var(--border-light);
  flex-shrink: 0;
}
.liveact-player-title {
  font-size: 12px; font-weight: 600;
  color: var(--text-secondary);
}
.liveact-player-close {
  width: 24px; height: 24px; padding: 0;
  border: none; background: transparent;
  color: var(--text-muted); font-size: 16px;
  cursor: pointer;
  border-radius: 4px;
  display: flex; align-items: center; justify-content: center;
  transition: color 0.15s, background 0.15s;
}
.liveact-player-close:hover { color: var(--text-primary); background: var(--border-light); }

/* 本地视频右上角隐藏关闭按钮 */
.liveact-player-close-overlay {
  position: absolute;
  top: 10px;
  right: 10px;
  width: 30px;
  height: 30px;
  border: none;
  border-radius: 6px;
  background: rgba(0, 0, 0, 0.4);
  color: rgba(255, 255, 255, 0.6);
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
  display: flex;
  align-items: center;
  justify-content: center;
  z-index: 5;
  opacity: 0;
  transition: opacity 0.2s, background 0.2s, color 0.2s;
  backdrop-filter: blur(4px);
}
.liveact-player-video-wrap:hover .liveact-player-close-overlay,
.liveact-player-close-overlay:hover {
  opacity: 1;
}
.liveact-player-close-overlay:hover {
  background: rgba(0, 0, 0, 0.7);
  color: #fff;
}
.liveact-player-download {
  margin-left: auto;
  margin-right: 6px;
  padding: 3px 10px;
  border: 1px solid #059669;
  border-radius: 4px;
  background: #059669;
  color: #fff;
  font-size: 11px;
  font-weight: 600;
  cursor: pointer;
  transition: background 0.15s;
  white-space: nowrap;
}
.liveact-player-download:hover:not(:disabled) {
  background: #047857;
}
.liveact-player-download:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}

/* 视频容器 */
.liveact-player-video-wrap {
  flex: 1;
  position: relative;
  background: #000;
  display: flex;
  align-items: center;
  justify-content: center;
  overflow: hidden;
}

/* 本地视频：无标题栏时撑满整个播放区 */
.liveact-player-video-wrap--local {
  border-radius: var(--radius-md);
}
.liveact-player-video {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
}

/* 加载中 */
.liveact-player-status {
  display: flex; align-items: center; gap: 5px;
  font-size: 11px; color: var(--text-muted);
  margin-left: auto; margin-right: 10px;
}
.liveact-player-dot {
  width: 7px; height: 7px;
  border-radius: 50%;
  background: var(--text-muted);
  flex-shrink: 0;
}
.liveact-player-dot--ready {
  background: #059669;
  animation: la-pulse 1.2s ease-in-out infinite;
}
@keyframes la-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.4; } }
.liveact-player-status-text {
  white-space: nowrap;
}

/* ── 生成测试（左栏） ──────────────────── */
.liveact-detail-test {
  padding: 14px; border: 1px solid var(--border-light);
  border-radius: var(--radius-md); background: var(--bg-elevated);
}
.liveact-detail-test h3 { margin: 0 0 12px; font-size: 15px; }
.liveact-test-offline {
  text-align: center; color: #d97706; font-size: 13px; padding: 20px 0;
}
.liveact-test-row { margin-bottom: 12px; }
.liveact-test-row label { display: block; font-size: 12px; color: var(--text-secondary); margin-bottom: 4px; }
.liveact-test-upload input { font-size: 12px; }
.liveact-test-file { font-size: 12px; color: var(--accent); margin-left: 8px; }
.liveact-test-hint { font-size: 11px; color: var(--text-muted); }
.liveact-test-input {
  width: 100%; padding: 8px 10px; border: 1px solid var(--border-light);
  border-radius: var(--radius-sm); background: var(--bg-surface);
  color: var(--text-primary); font-size: 13px; box-sizing: border-box;
}
/* 提示词可视化编辑器 */
.prompt-editor {
  display: flex; flex-direction: column; gap: 6px;
}
.prompt-editor__row {
  display: flex; align-items: center; gap: 6px;
}
.prompt-editor__drag {
  cursor: grab; font-size: 16px; color: var(--text-muted);
  user-select: none; padding: 2px 4px; line-height: 1;
  transition: color 0.15s;
}
.prompt-editor__drag:hover { color: var(--accent); }
.prompt-editor__drag:active { cursor: grabbing; }
.prompt-editor__input {
  flex: 1; padding: 6px 8px; border: 1px solid var(--border-light);
  border-radius: var(--radius-sm); background: var(--bg-surface);
  color: var(--text-primary); font-size: 12px; box-sizing: border-box;
  transition: border-color 0.15s; min-width: 0;
}
.prompt-editor__input:focus {
  border-color: var(--accent); outline: none;
}
.prompt-editor__time {
  width: 48px; padding: 6px 4px; border: 1px solid var(--border-light);
  border-radius: var(--radius-sm); background: var(--bg-surface);
  color: var(--text-primary); font-size: 11px; text-align: center;
  box-sizing: border-box; transition: border-color 0.15s;
  -moz-appearance: textfield;
}
.prompt-editor__time::-webkit-outer-spin-button,
.prompt-editor__time::-webkit-inner-spin-button { -webkit-appearance: none; margin: 0; }
.prompt-editor__time:focus { border-color: var(--accent); outline: none; }
.prompt-editor__sep {
  font-size: 10px; color: var(--text-muted); flex-shrink: 0;
}
.prompt-editor__remove {
  flex-shrink: 0; width: 26px; height: 26px; border: none; border-radius: 50%;
  background: transparent; color: var(--text-muted); font-size: 14px;
  cursor: pointer; display: flex; align-items: center; justify-content: center;
  transition: all 0.15s;
}
.prompt-editor__remove:hover:not(:disabled) {
  background: rgba(214,69,69,0.12); color: #d64545;
}
.prompt-editor__remove:disabled { opacity: 0.25; cursor: not-allowed; }
.prompt-editor__add {
  width: 100%; padding: 5px 0; border: 1px dashed var(--border);
  border-radius: var(--radius-sm); background: transparent;
  color: var(--accent); font-size: 12px; cursor: pointer;
  transition: all 0.15s;
}
.prompt-editor__add:hover {
  background: rgba(var(--accent-rgb, 99,102,241), 0.08);
  border-color: var(--accent);
}
.liveact-test-actions { display: flex; align-items: center; gap: 10px; margin-top: 12px; }
.liveact-download-btn {
  background: #059669;
}
.liveact-download-btn:hover:not(:disabled) {
  background: #047857;
}
.liveact-download-btn:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
/* 保存到 MinIO 按钮 */
.liveact-save-btn {
  background: #7c3aed;
}
.liveact-save-btn:hover:not(:disabled) {
  background: #6d28d9;
}
.liveact-save-btn:disabled {
  opacity: 0.6; cursor: not-allowed;
}
/* ★ 保存按钮相对定位容器（让弹窗在按钮下方绝对定位） */
.liveact-save-wrap {
  position: relative;
  display: inline-flex;
}
/* 保存名称弹窗 */
.liveact-save-dialog {
  position: absolute;
  top: 100%;
  left: 0;
  z-index: 10;
  margin-top: 8px;
  padding: 14px;
  background: var(--bg-elevated);
  border: 1px solid var(--border);
  border-radius: var(--radius-md);
  box-shadow: var(--shadow-lg);
  min-width: 280px;
}
.liveact-save-dialog__body label {
  display: block;
  font-size: 12px;
  color: var(--text-secondary);
  margin-bottom: 6px;
}
.liveact-save-dialog__input {
  width: 100%;
  padding: 8px 10px;
  font-size: 13px;
  border: 1px solid var(--border);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  box-sizing: border-box;
}
.liveact-save-dialog__actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  margin-top: 10px;
}
/* 生成记录列表 */
.liveact-records {
  margin-top: 16px;
  padding-top: 14px;
  border-top: 1px solid var(--border-light);
}
.liveact-records__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}
.liveact-records__header h4 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}
.liveact-records__empty {
  font-size: 12px;
  color: var(--text-muted);
  text-align: center;
  padding: 10px 0;
}
.liveact-record-item {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  margin-bottom: 6px;
  transition: background 0.15s;
}
.liveact-record-item:hover {
  background: var(--bg-elevated);
}
.liveact-record-item__info {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
  min-width: 0;
}
.liveact-record-item__name {
  font-size: 13px;
  font-weight: 500;
  color: var(--text-primary);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.liveact-record-item__meta {
  font-size: 11px;
  color: var(--text-muted);
}
.liveact-record-item__time {
  font-size: 10px;
  color: var(--text-ghost);
}
.liveact-record-item__actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-shrink: 0;
  margin-left: 8px;
}
.liveact-record-item__actions .btn-sm {
  padding: 2px 8px;
  font-size: 12px;
}
.liveact-test-progress { margin-top: 14px; }
.liveact-progress-bar {
  height: 6px; background: var(--border-light); border-radius: 3px; overflow: hidden;
}
.liveact-progress-fill {
  height: 100%; background: var(--accent); border-radius: 3px;
  transition: width 0.4s ease;
}
.liveact-progress-fill--done { background: #059669; }
.liveact-progress-text {
  margin: 6px 0 0; font-size: 12px; color: var(--text-secondary);
}
.liveact-progress-stage { font-weight: 600; color: var(--accent); }
.liveact-test-stream { margin-top: 12px; padding: 10px; background: var(--bg-surface); border-radius: var(--radius-sm); }
.liveact-test-stream label { display: block; font-size: 11px; color: var(--text-muted); margin-bottom: 4px; }
.liveact-stream-row { display: flex; align-items: center; gap: 8px; }
.liveact-stream-url {
  flex: 1; min-width: 0; font-size: 11px;
  word-break: break-all; color: var(--accent);
}
.liveact-stream-hint { margin: 4px 0 0; font-size: 10px; color: var(--text-muted); }

/* LiveAct 创建表单配置区 */
.liveact-config-section {
  margin: 6px 0 14px;
  padding: 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: var(--bg-elevated);
}
.liveact-config-title {
  margin: 0 0 10px;
  font-size: 13px;
  font-weight: 600;
  color: var(--accent);
}
</style>
