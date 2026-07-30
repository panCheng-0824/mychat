<template>
  <div class="scrapling-page page-shell">
    <header class="page-header">
      <div class="page-header__main">
        <h1 class="page-title">网页抓取</h1>
        <p class="page-subtitle">页面抓取、结构化提取，或直接请求 GET/POST 接口</p>
      </div>
      <div v-if="loadingStatus" class="page-header__status page-header__status--loading">
        <span class="spinner spinner--sm" /> 加载服务状态…
      </div>
      <div v-else-if="statusError" class="page-header__status">
        <span class="status-chip status-chip--warn">状态异常</span>
      </div>
      <div v-else class="page-header__status">
        <span class="status-chip" :class="status.enabled ? 'status-chip--ok' : 'status-chip--warn'">
          {{ status.enabled ? '已启用' : '已禁用' }}
        </span>
        <span class="status-chip" :class="status.fetchers_available ? 'status-chip--ok' : 'status-chip--warn'">
          Fetchers {{ status.fetchers_available ? '可用' : '不可用' }}
        </span>
        <span class="status-chip status-chip--muted">{{ (status.available_modes || []).join(' / ') || '—' }}</span>
      </div>
      <div class="page-header__actions">
        <button class="btn-ghost btn-sm" type="button" @click="openDrawer('demo')">
          示例
        </button>
        <button class="btn-ghost btn-sm" type="button" @click="openDrawer('profile')">
          登录配置
          <span v-if="loginProfiles.length" class="toolbar-badge">{{ loginProfiles.length }}</span>
          <span v-if="staleProfileCount" class="toolbar-badge toolbar-badge--warn">{{ staleProfileCount }}</span>
        </button>
        <button class="btn-ghost btn-sm" type="button" @click="openDrawer('task')">
          任务
          <span v-if="scrapeTasks.length" class="toolbar-badge">{{ scrapeTasks.length }}</span>
        </button>
        <button
          v-if="activeTab !== 'xhs'"
          class="btn-primary btn-sm"
          type="button"
          @click="openTaskSaveWizard"
        >
          保存为任务
        </button>
        <button class="btn-ghost btn-sm" :disabled="loadingStatus" type="button" @click="loadStatus">
          <span v-if="loadingStatus" class="spinner spinner--sm" />
          刷新
        </button>
      </div>
    </header>

    <div v-if="!loadingStatus && !status.fetchers_available" class="status-banner">
      Scrapling fetchers 不可用。当前 Python：
      <code>{{ status.python_executable || '未知' }}</code>
      （{{ status.python_version || '?' }}）。
      请用 <code>chat_bot_agent/.venv/bin/python</code> 重启 chat_bot_agent。
    </div>
    <div v-else-if="statusError" class="state-box state-box--error status-banner">{{ statusError }}</div>

    <div v-if="activeTaskId || taskRequiresLogin || taskNameInput" class="context-bar">
      <span class="context-bar__item">
        <template v-if="activeTaskId">
          当前任务：<strong>{{ taskNameInput || '未命名' }}</strong>
        </template>
        <template v-else>
          <strong>新任务</strong><span class="context-bar__hint">（保存后将写入任务列表）</span>
        </template>
      </span>
      <span v-if="taskRequiresLogin" class="context-bar__item">
        登录：<strong>{{ loginProfileLabel(selectedLoginProfileId) }}</strong>
        <span
          v-if="selectedLoginProfile"
          class="auth-status-pill"
          :class="{
            'auth-status-pill--valid': selectedLoginProfile.auth_status === 'valid',
            'auth-status-pill--expired': selectedLoginProfile.auth_status === 'expired',
            'auth-status-pill--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
          }"
        >
          <span
            class="auth-status-dot"
            :class="{
              'auth-status-dot--valid': selectedLoginProfile.auth_status === 'valid',
              'auth-status-dot--expired': selectedLoginProfile.auth_status === 'expired',
              'auth-status-dot--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
            }"
          />
          {{ profileProbeStatusLabel(selectedLoginProfile) }}
        </span>
      </span>
      <div class="context-bar__actions">
        <button class="btn-ghost btn-sm" type="button" @click="openDrawer('task')">管理任务</button>
        <button v-if="taskRequiresLogin" class="btn-ghost btn-sm" type="button" @click="openDrawer('profile')">管理登录</button>
      </div>
    </div>

    <section class="workspace surface-panel">
      <div class="workspace__head">
        <div class="tab-bar" role="tablist">
          <button class="tab-btn" :class="{ 'tab-btn--active': activeTab === 'fetch' }" type="button" @click="switchTab('fetch')">
            页面抓取
          </button>
          <button class="tab-btn" :class="{ 'tab-btn--active': activeTab === 'select' }" type="button" @click="switchTab('select')">
            结构化提取
          </button>
          <button class="tab-btn" :class="{ 'tab-btn--active': activeTab === 'api' }" type="button" @click="switchTab('api')">
            接口请求
          </button>
          <button class="tab-btn" :class="{ 'tab-btn--active': activeTab === 'xhs' }" type="button" @click="switchTab('xhs')">
            小红书
          </button>
        </div>
        <button v-if="activeTab !== 'xhs'" class="btn-ghost btn-sm" type="button" @click="openDrawer('settings')">
          高级选项
          <span class="settings-preview">{{ settingsSummary }}</span>
        </button>
      </div>

      <!-- 页面抓取 -->
      <div v-show="activeTab === 'fetch'" class="form-panel">
        <div class="form-group">
          <label>目标 URL <span class="req">*</span></label>
          <input v-model="fetchForm.url" placeholder="https://example.com" />
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>抓取模式</label>
            <select v-model="fetchForm.mode">
              <option value="http">http — 静态页（最快）</option>
              <option value="dynamic">dynamic — JS 渲染</option>
              <option value="stealthy">stealthy — 反检测</option>
            </select>
          </div>
          <div class="form-group">
            <label>输出格式</label>
            <select v-model="fetchForm.output">
              <option value="text">text</option>
              <option value="markdown">markdown</option>
              <option value="html">html</option>
            </select>
          </div>
        </div>
        <div class="form-group">
          <label>CSS / XPath 选择器（可选）</label>
          <input v-model="fetchForm.css_selector" placeholder="CSS: .article-body；XPath: //*[@id=&quot;cominfo&quot;]/div[2]" />
        </div>
        <div class="form-group">
          <label>登录配置</label>
          <div class="auth-bind-row">
            <label class="checkbox-label auth-bind-row__check">
              <input v-model="taskRequiresLogin" type="checkbox" />
              需要登录
            </label>
          </div>
          <div v-if="taskRequiresLogin" class="auth-profile-panel">
            <div v-if="selectedLoginProfile" class="auth-profile-card">
              <div class="auth-profile-card__head">
                <div>
                  <p class="auth-profile-card__label">已选登录配置</p>
                  <h4 class="auth-profile-card__title">{{ selectedLoginProfile.site_name }}</h4>
                </div>
                <span
                  class="auth-status-pill"
                  :class="{
                    'auth-status-pill--valid': selectedLoginProfile.auth_status === 'valid',
                    'auth-status-pill--expired': selectedLoginProfile.auth_status === 'expired',
                    'auth-status-pill--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
                  }"
                >
                  <span
                    class="auth-status-dot"
                    :class="{
                      'auth-status-dot--valid': selectedLoginProfile.auth_status === 'valid',
                      'auth-status-dot--expired': selectedLoginProfile.auth_status === 'expired',
                      'auth-status-dot--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
                    }"
                  />
                  {{ profileProbeStatusLabel(selectedLoginProfile) }}
                </span>
              </div>
              <div class="auth-profile-card__meta">
                <span>验证时间：{{ selectedLoginProfile.last_probe_at ? formatAuthUpdatedTime(selectedLoginProfile.last_probe_at) : '暂无' }}</span>
                <span v-if="!profileHasAuth(selectedLoginProfile)">未保存登录态</span>
              </div>
            </div>
            <div v-else class="auth-profile-card auth-profile-card--empty">
              <p class="auth-profile-card__title">尚未选择登录配置</p>
              <p class="auth-profile-card__meta">请选择一个已保存的站点登录配置后再执行请求。</p>
            </div>
            <div class="auth-profile-panel__actions">
              <details class="auth-bind-picker">
                <summary class="btn-ghost btn-sm">切换</summary>
                <div class="auth-bind-picker__body">
                  <select v-model="selectedLoginProfileId" class="auth-bind-row__select">
                    <option value="">— 选择登录配置 —</option>
                    <option v-for="p in loginProfiles" :key="p.id" :value="p.id">
                      {{ p.site_name }}{{ profileHasAuth(p) ? '' : '（无登录态）' }}
                    </option>
                  </select>
                </div>
              </details>
              <button class="btn-link" type="button" @click="openDrawer('profile')">管理登录配置</button>
            </div>
          </div>
          <p class="field-hint">
            勾选后请求会附带所选登录配置的 cookies / storage_state。
          </p>
          <p
            v-if="taskRequiresLogin && selectedLoginProfile && isProfileAuthStale(selectedLoginProfile)"
            class="field-hint field-hint--warn"
          >
            「{{ selectedLoginProfile.site_name }}」已超过建议刷新间隔，仍可尝试抓取
          </p>
        </div>
        <div class="form-actions-bar">
          <button class="btn-ghost btn-sm" type="button" @click="openTaskSaveWizard">
            {{ activeTaskId ? '保存任务' : '保存为任务' }}
          </button>
          <button class="btn-primary" :disabled="fetching" type="button" @click="handleFetch">
            <span v-if="fetching" class="spinner spinner--sm" />
            {{ fetching ? '抓取中…' : '开始抓取' }}
          </button>
        </div>
      </div>

      <div v-if="activeTab === 'fetch' && fetchError" class="result-box result-error">{{ fetchError }}</div>
      <div v-else-if="activeTab === 'fetch' && fetchResult" class="fetch-result">
        <div class="fetch-result__meta">
          <span class="meta-tag">{{ fetchResult.mode }}</span>
          <span class="meta-tag">{{ fetchResult.output }}</span>
          <span class="meta-tag">{{ fetchResult.elapsed_ms }}ms</span>
          <span v-if="fetchResult.truncated" class="meta-tag meta-tag--warn">已截断</span>
          <span v-if="fetchFormatMeta?.output_format" class="meta-tag meta-tag--ai">
            目标 {{ aiFormatTargetLabel('fetch', fetchFormatMeta.output_format) }}
          </span>
          <span v-if="fetchFormatMeta?.model" class="meta-tag meta-tag--ai">{{ fetchFormatMeta.model_name || fetchFormatMeta.model }}</span>
          <span v-if="fetchFormatMeta?.elapsed_ms" class="meta-tag meta-tag--ai">AI {{ fetchFormatMeta.elapsed_ms }}ms</span>
          <span v-if="fetchFormatMeta?.input_truncated" class="meta-tag meta-tag--warn">输入已截断</span>
        </div>
        <div class="result-toolbar">
          <div class="result-toolbar__tabs">
            <button
              class="result-tab"
              :class="{ 'result-tab--active': fetchViewMode === 'raw' && (fetchResult.output !== 'html' || fetchHtmlViewMode === 'source') }"
              type="button"
              @click="fetchViewMode = 'raw'; fetchHtmlViewMode = 'source'"
            >
              原始
            </button>
            <template v-if="fetchResult.output === 'html'">
              <button
                class="result-tab"
                :class="{ 'result-tab--active': fetchViewMode === 'raw' && fetchHtmlViewMode === 'pretty' }"
                type="button"
                @click="fetchViewMode = 'raw'; fetchHtmlViewMode = 'pretty'"
              >
                排版
              </button>
              <button
                class="result-tab"
                :class="{ 'result-tab--active': fetchViewMode === 'raw' && fetchHtmlViewMode === 'preview' }"
                type="button"
                @click="fetchViewMode = 'raw'; fetchHtmlViewMode = 'preview'"
              >
                预览
              </button>
            </template>
            <button
              class="result-tab"
              :class="{ 'result-tab--active': fetchViewMode === 'formatted', 'result-tab--disabled': !fetchFormatted }"
              :disabled="!fetchFormatted"
              type="button"
              @click="fetchViewMode = 'formatted'"
            >
              AI 格式化
            </button>
          </div>
          <div class="result-toolbar__actions">
            <button
              class="btn-ghost btn-sm"
              type="button"
              :disabled="fetchFormatting || !canAiFormat"
              @click="handleAiFormat('fetch')"
            >
              <span v-if="fetchFormatting" class="spinner spinner--sm" />
              {{ fetchFormatting ? '格式化中…' : 'AI 格式化' }}
            </button>
          </div>
        </div>
        <div v-if="fetchFormatError" class="result-box result-error">{{ fetchFormatError }}</div>
        <iframe
          v-if="showFetchHtmlPreview"
          class="fetch-result__preview"
          sandbox=""
          :srcdoc="fetchHtmlPreviewSrcdoc"
          title="HTML 预览"
        />
        <pre v-else class="fetch-result__content">{{ fetchDisplayContent }}</pre>
      </div>

      <!-- 结构化提取 -->
      <div v-show="activeTab === 'select'" class="form-panel">
        <div class="form-group">
          <label>目标 URL <span class="req">*</span></label>
          <input v-model="selectForm.url" placeholder="https://quotes.toscrape.com/" />
        </div>
        <div class="form-row">
          <div class="form-group">
            <label>抓取模式</label>
            <select v-model="selectForm.mode">
              <option value="http">http</option>
              <option value="dynamic">dynamic</option>
              <option value="stealthy">stealthy</option>
            </select>
          </div>
          <label class="checkbox-label">
            <input v-model="selectForm.multiple" type="checkbox" />
            返回全部匹配项 (getall)
          </label>
        </div>
        <div class="selector-list">
          <div class="selector-list__head">
            <span>字段名</span>
            <span>CSS / XPath 选择器</span>
            <span />
          </div>
          <div v-for="(row, index) in selectorRows" :key="row.id" class="selector-row">
            <input v-model="row.field" placeholder="title" />
            <input v-model="row.selector" placeholder="h1::text 或 //*[@id='title']" />
            <button class="btn-icon" type="button" title="删除" @click="removeSelectorRow(index)">×</button>
          </div>
          <button class="btn-ghost btn-sm" type="button" @click="addSelectorRow">+ 添加字段</button>
        </div>
        <div class="form-group">
          <label>登录配置</label>
          <div class="auth-bind-row">
            <label class="checkbox-label auth-bind-row__check">
              <input v-model="taskRequiresLogin" type="checkbox" />
              需要登录
            </label>
          </div>
          <div v-if="taskRequiresLogin" class="auth-profile-panel">
            <div v-if="selectedLoginProfile" class="auth-profile-card">
              <div class="auth-profile-card__head">
                <div>
                  <p class="auth-profile-card__label">已选登录配置</p>
                  <h4 class="auth-profile-card__title">{{ selectedLoginProfile.site_name }}</h4>
                </div>
                <span
                  class="auth-status-pill"
                  :class="{
                    'auth-status-pill--valid': selectedLoginProfile.auth_status === 'valid',
                    'auth-status-pill--expired': selectedLoginProfile.auth_status === 'expired',
                    'auth-status-pill--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
                  }"
                >
                  <span
                    class="auth-status-dot"
                    :class="{
                      'auth-status-dot--valid': selectedLoginProfile.auth_status === 'valid',
                      'auth-status-dot--expired': selectedLoginProfile.auth_status === 'expired',
                      'auth-status-dot--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
                    }"
                  />
                  {{ profileProbeStatusLabel(selectedLoginProfile) }}
                </span>
              </div>
              <div class="auth-profile-card__meta">
                <span>验证时间：{{ selectedLoginProfile.last_probe_at ? formatAuthUpdatedTime(selectedLoginProfile.last_probe_at) : '暂无' }}</span>
                <span v-if="!profileHasAuth(selectedLoginProfile)">未保存登录态</span>
              </div>
            </div>
            <div v-else class="auth-profile-card auth-profile-card--empty">
              <p class="auth-profile-card__title">尚未选择登录配置</p>
              <p class="auth-profile-card__meta">请选择一个已保存的站点登录配置后再执行提取。</p>
            </div>
            <div class="auth-profile-panel__actions">
              <details class="auth-bind-picker">
                <summary class="btn-ghost btn-sm">切换</summary>
                <div class="auth-bind-picker__body">
                  <select v-model="selectedLoginProfileId" class="auth-bind-row__select">
                    <option value="">— 选择登录配置 —</option>
                    <option v-for="p in loginProfiles" :key="p.id" :value="p.id">
                      {{ p.site_name }}{{ profileHasAuth(p) ? '' : '（无登录态）' }}
                    </option>
                  </select>
                </div>
              </details>
              <button class="btn-link" type="button" @click="openDrawer('profile')">管理登录配置</button>
            </div>
          </div>
          <p class="field-hint">
            勾选后提取请求会附带所选登录配置的 cookies / storage_state。
          </p>
          <p
            v-if="taskRequiresLogin && selectedLoginProfile && isProfileAuthStale(selectedLoginProfile)"
            class="field-hint field-hint--warn"
          >
            「{{ selectedLoginProfile.site_name }}」已超过建议刷新间隔，仍可尝试提取
          </p>
        </div>
        <div class="form-actions-bar">
          <button class="btn-ghost btn-sm" type="button" @click="openTaskSaveWizard">
            {{ activeTaskId ? '保存任务' : '保存为任务' }}
          </button>
          <button class="btn-primary" :disabled="selecting" type="button" @click="handleSelect">
            <span v-if="selecting" class="spinner spinner--sm" />
            {{ selecting ? '提取中…' : '开始提取' }}
          </button>
        </div>
      </div>

      <div v-if="activeTab === 'select' && selectError" class="result-box result-error">{{ selectError }}</div>
      <div v-else-if="activeTab === 'select' && selectResult" class="select-result">
        <div class="fetch-result__meta">
          <span class="meta-tag">{{ selectResult.mode }}</span>
          <span class="meta-tag">{{ selectResult.elapsed_ms }}ms</span>
          <span v-if="selectFormatMeta?.output_format" class="meta-tag meta-tag--ai">
            目标 {{ aiFormatTargetLabel('select', selectFormatMeta.output_format) }}
          </span>
          <span v-if="selectFormatMeta?.model" class="meta-tag meta-tag--ai">{{ selectFormatMeta.model_name || selectFormatMeta.model }}</span>
          <span v-if="selectFormatMeta?.elapsed_ms" class="meta-tag meta-tag--ai">AI {{ selectFormatMeta.elapsed_ms }}ms</span>
          <span v-if="selectFormatMeta?.input_truncated" class="meta-tag meta-tag--warn">输入已截断</span>
        </div>
        <div class="result-toolbar">
          <div class="result-toolbar__tabs">
            <button
              class="result-tab"
              :class="{ 'result-tab--active': selectViewMode === 'raw' }"
              type="button"
              @click="selectViewMode = 'raw'"
            >
              原始
            </button>
            <button
              class="result-tab"
              :class="{ 'result-tab--active': selectViewMode === 'formatted', 'result-tab--disabled': !selectFormatted }"
              :disabled="!selectFormatted"
              type="button"
              @click="selectViewMode = 'formatted'"
            >
              AI 格式化
            </button>
          </div>
          <div class="result-toolbar__actions">
            <button
              class="btn-ghost btn-sm"
              type="button"
              :disabled="selectFormatting || !canAiFormat"
              @click="handleAiFormat('select')"
            >
              <span v-if="selectFormatting" class="spinner spinner--sm" />
              {{ selectFormatting ? '格式化中…' : 'AI 格式化' }}
            </button>
          </div>
        </div>
        <div v-if="selectFormatError" class="result-box result-error">{{ selectFormatError }}</div>
        <pre class="fetch-result__content">{{ selectDisplayContent }}</pre>
      </div>

      <!-- 接口请求 GET/POST -->
      <div v-show="activeTab === 'api'" class="workspace__pane workspace__pane--api">
        <div class="workspace__form">
          <div class="form-panel api-panel">
            <div class="api-request-bar">
              <select
                v-model="apiForm.method"
                class="api-request-bar__method"
                :class="apiForm.method === 'GET' ? 'api-request-bar__method--get' : 'api-request-bar__method--post'"
                aria-label="HTTP 方法"
              >
                <option value="GET">GET</option>
                <option value="POST">POST</option>
              </select>
              <input
                v-model="apiForm.url"
                class="api-request-bar__url"
                placeholder="https://api.example.com/v1/resource"
                @keyup.enter="handleApiRequest"
              />
              <button class="btn-primary api-request-bar__send" :disabled="requestingApi" type="button" @click="handleApiRequest">
                <span v-if="requestingApi" class="spinner spinner--sm" />
                {{ requestingApi ? '请求中…' : '发送' }}
              </button>
            </div>

            <div class="api-sections">
              <section class="api-section">
                <h4 class="api-section__title">Query 参数</h4>
                <KvEditor
                  v-model="apiForm.params_json"
                  key-placeholder="page"
                  value-placeholder="1"
                  raw-placeholder='{"page":1,"size":20}'
                />
              </section>
              <section class="api-section">
                <h4 class="api-section__title">请求头</h4>
                <KvEditor
                  v-model="apiForm.headers_json"
                  key-placeholder="Accept"
                  value-placeholder="application/json"
                  raw-placeholder='{"Accept":"application/json","X-Custom":"..."}'
                />
              </section>
            </div>

            <section class="api-section api-section--body">
              <div class="api-section__head">
                <h4 class="api-section__title">请求体</h4>
                <select
                  v-model="apiForm.body_type"
                  class="api-section__body-type"
                  :disabled="apiForm.method === 'GET'"
                >
                  <option value="none">none</option>
                  <option value="json">json</option>
                  <option value="form">form</option>
                  <option value="raw">raw</option>
                </select>
              </div>
              <textarea
                v-model="apiForm.body"
                class="api-body-input"
                rows="6"
                :disabled="apiForm.method === 'GET' || apiForm.body_type === 'none'"
                :placeholder="apiBodyPlaceholder"
              />
            </section>

            <section class="api-auth-section">
              <label class="checkbox-label auth-bind-row__check">
                <input v-model="taskRequiresLogin" type="checkbox" />
                附带 cookies（不走浏览器）
              </label>
              <div class="form-group">
                <label>选择登录配置</label>
                <select
                  v-model="selectedLoginProfileId"
                  class="auth-bind-row__select auth-bind-row__select--full"
                  :disabled="!taskRequiresLogin"
                  @change="onApiLoginProfilePick"
                >
                  <option value="">— 选择登录配置 —</option>
                  <option v-for="p in loginProfiles" :key="p.id" :value="p.id">
                    {{ p.site_name }}{{ profileHasAuth(p) ? '' : '（无登录态）' }}
                  </option>
                </select>
                <p v-if="!loginProfiles.length" class="field-hint field-hint--warn">
                  暂无登录配置，
                  <button class="btn-link" type="button" @click="openDrawer('profile')">去创建</button>
                </p>
                <p v-else-if="taskRequiresLogin && !selectedLoginProfileId" class="field-hint field-hint--warn">
                  请选择一个登录配置
                </p>
              </div>
              <div v-if="taskRequiresLogin && selectedLoginProfile" class="auth-profile-card">
                <div class="auth-profile-card__head">
                  <div>
                    <p class="auth-profile-card__label">已选登录配置</p>
                    <h4 class="auth-profile-card__title">{{ selectedLoginProfile.site_name }}</h4>
                  </div>
                  <span
                    class="auth-status-pill"
                    :class="{
                      'auth-status-pill--valid': selectedLoginProfile.auth_status === 'valid',
                      'auth-status-pill--expired': selectedLoginProfile.auth_status === 'expired',
                      'auth-status-pill--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
                    }"
                  >
                    <span
                      class="auth-status-dot"
                      :class="{
                        'auth-status-dot--valid': selectedLoginProfile.auth_status === 'valid',
                        'auth-status-dot--expired': selectedLoginProfile.auth_status === 'expired',
                        'auth-status-dot--stale': isProfileAuthStale(selectedLoginProfile) && selectedLoginProfile.auth_status !== 'valid' && selectedLoginProfile.auth_status !== 'expired',
                      }"
                    />
                    {{ profileProbeStatusLabel(selectedLoginProfile) }}
                  </span>
                </div>
                <div class="auth-profile-card__meta">
                  <span>验证时间：{{ selectedLoginProfile.last_probe_at ? formatAuthUpdatedTime(selectedLoginProfile.last_probe_at) : '暂无' }}</span>
                  <span v-if="!profileHasAuth(selectedLoginProfile)">未保存登录态</span>
                </div>
              </div>
              <div class="auth-profile-panel__actions">
                <button class="btn-link" type="button" @click="openDrawer('profile')">管理登录配置</button>
              </div>
            </section>

            <div class="form-actions-bar api-panel__footer">
              <button class="btn-ghost btn-sm" type="button" @click="openTaskSaveWizard">
                {{ activeTaskId ? '保存任务' : '保存为任务' }}
              </button>
            </div>
          </div>
        </div>

        <aside class="workspace__result">
          <div class="result-panel">
            <header class="result-panel__head">
              <h3 class="result-panel__title">响应</h3>
              <span v-if="requestingApi" class="result-panel__status">
                <span class="spinner spinner--sm" /> 请求中…
              </span>
              <div v-else-if="apiResult" class="result-panel__meta">
                <span class="meta-tag" :class="apiResult.ok ? 'meta-tag--ok' : 'meta-tag--warn'">
                  {{ apiResult.status_code }}
                </span>
                <span class="meta-tag">{{ apiResult.elapsed_ms }}ms</span>
              </div>
            </header>
            <div class="result-panel__body">
              <div v-if="apiError" class="result-box result-error">{{ apiError }}</div>
              <div v-else-if="apiResult" class="fetch-result fetch-result--panel">
                <div class="fetch-result__meta">
                  <span class="meta-tag">{{ apiResult.method }}</span>
                  <span v-if="apiResult.content_type" class="meta-tag">{{ apiResult.content_type }}</span>
                  <span v-if="apiResult.truncated" class="meta-tag meta-tag--warn">已截断</span>
                  <span v-if="apiResult.cookie_count" class="meta-tag">cookies {{ apiResult.cookie_count }}</span>
                </div>
                <pre class="fetch-result__content fetch-result__content--fill">{{ apiResult.content }}</pre>
              </div>
              <div v-else class="result-empty">
                <p class="result-empty__title">暂无响应</p>
                <p class="result-empty__desc">配置请求后点击「发送」，响应体将显示在此处</p>
              </div>
            </div>
          </div>
        </aside>
      </div>

      <!-- 小红书 API 示例 -->
      <div v-show="activeTab === 'xhs'" class="xhs-demo xhs-demo--tab">
        <header class="xhs-demo__head">
          <div>
            <p class="xhs-demo__desc">
              Playwright 登录态 + xhshow 签名 + 官方 Web API。仅供学习研究，请控制频率。
            </p>
          </div>
          <span
            class="status-chip"
            :class="xhsStatus.available ? 'status-chip--ok' : 'status-chip--warn'"
          >
            xhshow {{ xhsStatus.available ? (xhsStatus.xhshow_version || '可用') : '不可用' }}
          </span>
        </header>

        <div class="xhs-demo__form form-panel">
          <div class="form-group">
            <label>登录配置 <span class="req">*</span></label>
            <select v-model="xhsProfileId">
              <option value="">— 选择含登录态的配置 —</option>
              <option
                v-for="p in xhsLoginProfiles"
                :key="p.id"
                :value="p.id"
              >
                {{ p.site_name }}{{ profileHasAuth(p) ? '' : '（无登录态）' }}
              </option>
            </select>
            <p class="field-hint">
              在「登录配置」新建站点，登录页填
              <code>{{ XHS_LOGIN_URL }}</code>
              ，扫码登录后保存。
              <button class="btn-link" type="button" @click="prepareXhsLoginProfile">快速新建</button>
            </p>
          </div>
          <div class="form-row">
            <div class="form-group">
              <label>搜索关键词 <span class="req">*</span></label>
              <input v-model="xhsKeyword" placeholder="例如：编程副业" @keyup.enter="runXhsSearch" />
            </div>
            <div class="form-group">
              <label>排序</label>
              <select v-model="xhsSort">
                <option value="general">综合</option>
                <option value="popularity_descending">最热</option>
                <option value="time_descending">最新</option>
              </select>
            </div>
          </div>
          <div class="xhs-demo__actions form-actions-bar">
            <button class="btn-ghost btn-sm" type="button" @click="openDrawer('profile')">管理登录配置</button>
            <button
              class="btn-primary"
              type="button"
              :disabled="xhsSearching || !xhsStatus.available"
              @click="runXhsSearch"
            >
              <span v-if="xhsSearching" class="spinner spinner--sm" />
              {{ xhsSearching ? '搜索中…' : '搜索笔记' }}
            </button>
          </div>
        </div>

        <div v-if="xhsError" class="result-box result-error">{{ xhsError }}</div>

        <div v-if="xhsNotes.length" class="xhs-demo__results">
          <p class="xhs-demo__meta">
            关键词「{{ xhsLastKeyword }}」· {{ xhsNotes.length }} 条 · {{ xhsSearchElapsed }}ms
          </p>
          <div class="xhs-note-list xhs-note-list--tab">
            <button
              v-for="note in xhsNotes"
              :key="note.note_id"
              class="xhs-note-card"
              :class="{ 'xhs-note-card--active': xhsSelectedNoteId === note.note_id }"
              type="button"
              @click="selectXhsNote(note)"
            >
              <div class="xhs-note-card__title">{{ note.title || note.desc?.slice(0, 40) || note.note_id }}</div>
              <div class="xhs-note-card__meta">
                <span>{{ note.nickname || '未知作者' }}</span>
                <span>赞 {{ note.liked_count || 0 }}</span>
                <span>评 {{ note.comment_count || 0 }}</span>
              </div>
            </button>
          </div>
        </div>

        <div v-if="xhsSelectedNote" class="xhs-demo__detail">
          <h4 class="xhs-demo__detail-title">{{ xhsSelectedNote.title || '笔记详情' }}</h4>
          <p class="xhs-demo__detail-desc">{{ xhsSelectedNote.desc }}</p>
          <div class="xhs-demo__detail-meta">
            <span>{{ xhsSelectedNote.nickname }}</span>
            <span v-if="xhsSelectedNote.ip_location">{{ xhsSelectedNote.ip_location }}</span>
            <span>赞 {{ xhsSelectedNote.liked_count }}</span>
            <span>藏 {{ xhsSelectedNote.collected_count }}</span>
            <span v-if="xhsDetailElapsed">详情 {{ xhsDetailElapsed }}ms</span>
            <span v-if="xhsCommentsElapsed">评论 {{ xhsCommentsElapsed }}ms</span>
          </div>
          <div v-if="xhsDetailLoading || xhsCommentsLoading" class="xhs-demo__loading">
            <span class="spinner spinner--sm" /> 加载详情与评论…
          </div>
          <ul v-if="xhsComments.length" class="xhs-comment-list xhs-comment-list--tab">
            <li v-for="c in xhsComments" :key="c.comment_id || c.content" class="xhs-comment-item">
              <div class="xhs-comment-item__head">
                <strong>{{ c.nickname || '匿名' }}</strong>
                <span v-if="c.ip_location">{{ c.ip_location }}</span>
                <span>赞 {{ c.like_count || 0 }}</span>
              </div>
              <p class="xhs-comment-item__content">{{ c.content }}</p>
            </li>
          </ul>
          <p v-else-if="!xhsDetailLoading && !xhsCommentsLoading" class="field-hint">暂无评论或评论未公开</p>
        </div>
      </div>
    </section>

    <!-- 抽屉 -->
    <Teleport to="body">
      <!-- 示例 -->
      <div v-if="showDemoDrawer" class="drawer-overlay" data-lenis-prevent @click.self="closeDrawers">
        <aside class="drawer drawer--wide">
          <header class="drawer__head">
            <div>
              <h2 class="drawer__title">示例数据</h2>
              <p class="drawer__desc">填入表单或一键运行，公开站无需登录</p>
            </div>
            <button class="drawer__close" type="button" aria-label="关闭" @click="closeDrawers">×</button>
          </header>
          <div class="drawer__body">
            <div class="demo-grid demo-grid--drawer">
              <div
                v-for="demo in demoPresets"
                :key="demo.id"
                class="demo-card"
                :class="{ 'demo-card--active': activeDemoId === demo.id }"
              >
                <div class="demo-card__head">
                  <span class="demo-card__tag">{{ demo.tab === 'fetch' ? '页面抓取' : '结构化提取' }}</span>
                  <span class="demo-card__mode">{{ demo.mode }}</span>
                </div>
                <h3 class="demo-card__title">{{ demo.title }}</h3>
                <p class="demo-card__desc">{{ demo.description }}</p>
                <code class="demo-card__url">{{ demo.url }}</code>
                <div class="demo-card__actions">
                  <button class="btn-ghost btn-sm" type="button" @click="applyDemoAndClose(demo)">填入</button>
                  <button
                    class="btn-primary btn-sm"
                    type="button"
                    :disabled="fetching || selecting"
                    @click="runDemoAndClose(demo)"
                  >
                    <span v-if="runningDemoId === demo.id" class="spinner spinner--sm" />
                    {{ runningDemoId === demo.id ? '运行中…' : '填入并运行' }}
                  </button>
                </div>
              </div>
            </div>
          </div>
        </aside>
      </div>

      <!-- 登录配置 -->
      <div v-if="showProfileDrawer" class="drawer-overlay" data-lenis-prevent @click.self="closeDrawers">
        <aside class="drawer drawer--wide">
          <header class="drawer__head">
            <div>
              <h2 class="drawer__title">站点登录配置</h2>
              <p class="drawer__desc">维护登录地址与登录态，供需登录的抓取任务引用</p>
            </div>
            <button class="drawer__close" type="button" aria-label="关闭" @click="closeDrawers">×</button>
          </header>
          <div class="drawer__body">
            <div class="drawer-section">
              <h3 class="drawer-section__title">编辑配置</h3>
              <div class="task-save-bar task-save-bar--stack">
                <input v-model="profileForm.site_name" class="task-save-bar__input" placeholder="站点名称，如：企查查" />
                <input v-model="profileForm.login_url" class="task-save-bar__input" placeholder="登录页 URL" />
                <input
                  v-model.number="profileForm.refresh_interval_hours"
                  class="task-save-bar__input task-save-bar__input--narrow"
                  type="number"
                  min="1"
                  max="8760"
                  placeholder="刷新间隔(小时)"
                  title="超过此间隔仅提示，不阻止运行"
                />
                <input
                  v-model="profileForm.probe_url"
                  class="task-save-bar__input"
                  placeholder="探活 URL（留空则默认登录页）"
                />
                <div class="task-save-bar__actions">
                  <button class="btn-primary btn-sm" type="button" @click="saveLoginProfile(false)">保存</button>
                  <button v-if="activeProfileId" class="btn-ghost btn-sm" type="button" @click="saveLoginProfile(true)">更新选中</button>
                  <button class="btn-ghost btn-sm" type="button" @click="resetProfileForm(); activeProfileId = ''">新建</button>
                </div>
              </div>
              <div class="task-auth-panel">
                <div class="task-auth-panel__head">
                  <span class="task-auth-panel__title">获取登录态</span>
                  <span v-if="profileHasAuth(profileFormAsProfile)" class="demo-card__auth-badge">已保存登录态</span>
                  <span v-else-if="authLoginSessionId" class="demo-card__auth-badge demo-card__auth-badge--active">登录中…</span>
                  <span
                    v-else-if="profileProbeStatusLabel(profileFormAsProfile)"
                    class="demo-card__auth-badge"
                    :class="{ 'demo-card__auth-badge--warn': isProfileAuthStale(profileFormAsProfile) || profileFormAsProfile.auth_status === 'expired' }"
                  >
                    {{ profileProbeStatusLabel(profileFormAsProfile) }}
                  </span>
                </div>
                <div class="task-auth-panel__actions">
                  <button class="btn-ghost btn-sm" type="button" :disabled="authLoginBusy || !!authLoginSessionId" @click="startSiteLogin">登录</button>
                  <button class="btn-primary btn-sm" type="button" :disabled="authLoginBusy || !authLoginSessionId" @click="finishSiteLogin">登录结束</button>
                  <button v-if="authLoginSessionId" class="btn-ghost btn-sm" type="button" :disabled="authLoginBusy" @click="cancelSiteLogin">取消</button>
                  <button class="btn-ghost btn-sm" type="button" :disabled="profileProbeBusy || !activeProfileId" @click="triggerProfileProbe()">
                    {{ profileProbeBusy ? '验证中…' : '立即验证' }}
                  </button>
                  <button class="btn-ghost btn-sm" type="button" :disabled="!activeProfileId" @click="exportActiveProfile">导出</button>
                  <label class="btn-ghost btn-sm import-label">
                    导入
                    <input type="file" accept="application/json,.json" class="import-input" @change="onImportProfileFile" />
                  </label>
                </div>
                <p v-if="profileForm.auth_updated_at" class="field-hint field-hint--auth">
                  登录态更新于 {{ formatAuthUpdatedTime(profileForm.auth_updated_at) }}
                  · 建议 {{ profileForm.refresh_interval_hours }} 小时内刷新
                </p>
                <p v-if="profileForm.last_probe_at" class="field-hint field-hint--auth">
                  最近验证：{{ formatAuthUpdatedTime(profileForm.last_probe_at) }}
                  · {{ profileProbeStatusLabel(profileFormAsProfile) }}
                  <template v-if="profileForm.last_probe_message"> · {{ profileForm.last_probe_message }}</template>
                </p>
                <details class="advanced-panel" :open="profileAdvancedOpen">
                  <summary>手动维护 storage_state / cookies</summary>
                  <div class="advanced-panel__body">
                    <div class="form-group">
                      <label>Cookies JSON（可选）</label>
                      <textarea v-model="profileForm.cookies_json" rows="3" placeholder='{"QCCSESSID":"..."}' />
                    </div>
                    <div class="form-group">
                      <label>Playwright storage_state JSON</label>
                      <textarea v-model="profileForm.storage_state_json" rows="6" placeholder='{"cookies":[...],"origins":[...]}' />
                    </div>
                  </div>
                </details>
              </div>
            </div>
            <div class="drawer-section">
              <div class="drawer-section__head">
                <h3 class="drawer-section__title">已保存的配置</h3>
                <button
                  class="btn-ghost btn-sm"
                  type="button"
                  :disabled="profileProbeBusy || !loginProfiles.some((profile) => isProfileAuthStale(profile))"
                  @click="bulkProbeStaleProfiles"
                >
                  一键验证全部 stale
                </button>
              </div>
              <div v-if="profilesLoading" class="state-box task-empty">正在加载…</div>
              <div v-else-if="profilesError" class="state-box state-box--error">{{ profilesError }}</div>
              <div v-else-if="!loginProfiles.length" class="state-box task-empty">暂无登录配置</div>
              <div v-else class="task-grid task-grid--drawer">
                <div
                  v-for="profile in loginProfiles"
                  :key="profile.id"
                  class="task-card"
                  :class="{
                    'task-card--active': activeProfileId === profile.id,
                    'task-card--auth-valid': profile.auth_status === 'valid',
                    'task-card--auth-expired': profile.auth_status === 'expired',
                  }"
                >
                  <div class="task-card__head">
                    <span class="demo-card__tag">登录配置</span>
                    <span v-if="profileHasAuth(profile)" class="demo-card__auth-badge">含登录态</span>
                    <span
                      v-if="profileProbeStatusLabel(profile)"
                      class="demo-card__auth-badge"
                      :class="{ 'demo-card__auth-badge--warn': isProfileAuthStale(profile) || profile.auth_status === 'expired' }"
                    >
                      {{ profileProbeStatusLabel(profile) }}
                    </span>
                  </div>
                  <h3 class="task-card__title">{{ profile.site_name }}</h3>
                  <code class="demo-card__url">{{ profile.probe_url || profile.login_url }}</code>
                  <p v-if="profile.auth_updated_at" class="task-card__meta task-card__meta--auth">
                    更新于 {{ formatAuthUpdatedTime(profile.auth_updated_at) }}
                  </p>
                  <p v-if="profile.last_probe_at" class="task-card__meta task-card__meta--auth">
                    验证于 {{ formatAuthUpdatedTime(profile.last_probe_at) }}
                  </p>
                  <div class="demo-card__actions">
                    <button class="btn-ghost btn-sm" type="button" @click="loadLoginProfile(profile)">编辑</button>
                    <button class="btn-ghost btn-sm" type="button" :disabled="profileProbeBusy" @click="triggerProfileProbe(profile.id)">
                      {{ profileProbeBusy && activeProfileId === profile.id ? '验证中…' : '验证' }}
                    </button>
                    <button class="btn-ghost btn-sm" type="button" @click="exportLoginProfileFile(profile.id)">导出</button>
                    <button class="btn-ghost btn-sm" type="button" @click="deleteLoginProfile(profile.id)">删除</button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </aside>
      </div>

      <!-- 任务管理 -->
      <div v-if="showTaskDrawer" class="drawer-overlay" data-lenis-prevent @click.self="closeDrawers">
        <aside class="drawer drawer--wide">
          <header class="drawer__head">
            <div>
              <h2 class="drawer__title">抓取任务</h2>
              <p class="drawer__desc">保存常用配置；需登录时关联上方登录配置</p>
            </div>
            <button class="drawer__close" type="button" aria-label="关闭" @click="closeDrawers">×</button>
          </header>
          <div class="drawer__body">
            <div class="drawer-section">
              <div class="drawer-section__head">
                <h3 class="drawer-section__title">已保存的任务</h3>
                <button class="btn-primary btn-sm" type="button" @click="openTaskSaveWizardFromDrawer">
                  保存当前为任务
                </button>
              </div>
              <div class="task-save-bar task-save-bar--stack" style="margin-bottom: 12px">
                <div class="task-save-bar__actions">
                  <button class="btn-ghost btn-sm" type="button" @click="startNewTask">清空表单</button>
                  <button class="btn-ghost btn-sm" type="button" :disabled="!activeTaskId" @click="exportActiveTask">导出选中</button>
                  <label class="btn-ghost btn-sm import-label">
                    导入
                    <input type="file" accept="application/json,.json" class="import-input" @change="onImportTaskFile" />
                  </label>
                </div>
              </div>
              <div v-if="tasksLoading" class="state-box task-empty">正在加载…</div>
              <div v-else-if="tasksError" class="state-box state-box--error">{{ tasksError }}</div>
              <div v-else-if="!scrapeTasks.length" class="state-box task-empty">暂无任务，配置主表单后点「保存为任务」</div>
              <div v-else class="task-grid task-grid--drawer">
                <div
                  v-for="task in scrapeTasks"
                  :key="task.id"
                  class="task-card"
                  :class="{ 'task-card--active': activeTaskId === task.id }"
                >
                  <div class="task-card__head">
                    <span class="demo-card__tag">{{ taskTabLabel(task.tab) }}</span>
                    <span class="demo-card__mode">{{ task.tab === 'api' ? (task.api_method || 'GET') : task.mode }}</span>
                    <span v-if="task.requires_login" class="demo-card__auth-badge">{{ loginProfileLabel(task.login_profile_id) }}</span>
                  </div>
                  <h3 class="task-card__title">{{ task.name }}</h3>
                  <code class="demo-card__url">{{ task.url }}</code>
                  <p class="task-card__meta">更新于 {{ formatTaskTime(task.updated_at) }}</p>
                  <div class="demo-card__actions">
                    <button class="btn-ghost btn-sm" type="button" @click="loadTaskAndClose(task)">加载</button>
                    <button class="btn-primary btn-sm" type="button" :disabled="fetching || selecting || requestingApi" @click="runTaskAndClose(task)">
                      <span v-if="runningTaskId === task.id" class="spinner spinner--sm" />
                      {{ runningTaskId === task.id ? '运行中…' : '运行' }}
                    </button>
                    <button class="btn-ghost btn-sm" type="button" @click="deleteTask(task.id)">删除</button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </aside>
      </div>

      <!-- 高级选项 -->
      <div v-if="showSettingsDrawer" class="drawer-overlay" data-lenis-prevent @click.self="closeDrawers">
        <aside class="drawer">
          <header class="drawer__head">
            <div>
              <h2 class="drawer__title">高级选项</h2>
              <p class="drawer__desc">浏览器行为、超时、AI 格式化与登录关联</p>
            </div>
            <button class="drawer__close" type="button" aria-label="关闭" @click="closeDrawers">×</button>
          </header>
          <div class="drawer__body">
            <div v-if="activeTab !== 'api'" class="drawer-section">
              <h3 class="drawer-section__title">浏览器</h3>
              <div class="checkbox-stack">
                <label class="checkbox-label">
                  <input v-model="activeForm.headless" type="checkbox" />
                  Headless 浏览器
                </label>
                <label class="checkbox-label">
                  <input v-model="activeForm.solve_cloudflare" type="checkbox" />
                  尝试绕过 Cloudflare
                </label>
                <label class="checkbox-label">
                  <input v-model="activeForm.real_chrome" type="checkbox" />
                  使用本机 Chrome（推荐）
                </label>
                <label class="checkbox-label">
                  <input v-model="activeForm.network_idle" type="checkbox" />
                  等待 network idle
                </label>
              </div>
            </div>
            <div class="drawer-section">
              <h3 class="drawer-section__title">请求限制</h3>
              <div class="form-row">
                <div class="form-group">
                  <label>超时（秒）</label>
                  <input v-model.number="advancedOptions.timeout" type="number" min="5" max="120" placeholder="默认 30" />
                </div>
                <div v-if="activeTab === 'fetch' || activeTab === 'api'" class="form-group">
                  <label>最大返回字符数</label>
                  <input
                    v-model.number="advancedOptions.max_length"
                    type="number"
                    placeholder="默认 12000；0 或负数表示不限制"
                  />
                  <p class="field-hint">留空使用默认上限；填 0 或负数表示不截断</p>
                </div>
              </div>
            </div>
            <div v-if="activeTab !== 'api'" class="drawer-section">
              <h3 class="drawer-section__title">AI 格式化</h3>
              <div class="form-group">
                <label>文本模型 <span class="req">*</span></label>
                <select
                  v-model="advancedOptions.ai_format_model_config_id"
                  class="task-save-bar__select"
                  :disabled="!textModelConfigs.length"
                >
                  <option :value="null" disabled>— 请选择 text（文本）类型模型 —</option>
                  <option v-for="m in textModelConfigs" :key="m.id" :value="m.id">
                    {{ m.name }} · {{ m.model }}
                  </option>
                </select>
                <p v-if="!textModelConfigs.length" class="field-hint">
                  暂无 text 类型模型，请先在「模型」页面添加并设置分类为「Text（文本生成）」
                </p>
                <p v-else-if="!advancedOptions.ai_format_model_config_id" class="field-hint field-hint--warn">
                  请选择一个文本模型后再使用 AI 格式化
                </p>
                <p v-else class="field-hint">
                  仅列出 text 类型模型；AI 输出目标随抓取「输出格式」：text→JSON、markdown→Markdown、html→可预览 Markdown
                </p>
              </div>
              <div class="form-group">
                <label>额外指令（可选）</label>
                <textarea
                  v-model="advancedOptions.ai_format_instruction"
                  rows="3"
                  placeholder="例如：只保留公司基本信息，输出为表格"
                />
              </div>
            </div>
            <div class="drawer-section">
              <h3 class="drawer-section__title">登录关联</h3>
              <label class="checkbox-label">
                <input v-model="taskRequiresLogin" type="checkbox" />
                需要登录
              </label>
              <select v-model="selectedLoginProfileId" class="task-save-bar__select" :disabled="!taskRequiresLogin">
                <option value="">— 选择登录配置 —</option>
                <option v-for="p in loginProfiles" :key="p.id" :value="p.id">
                  {{ p.site_name }}{{ profileHasAuth(p) ? '' : '（无登录态）' }}
                </option>
              </select>
              <p v-if="taskRequiresLogin && selectedLoginProfileId" class="field-hint field-hint--auth">
                登录态来自：{{ loginProfileLabel(selectedLoginProfileId) }}
                <template v-if="selectedLoginProfile && isProfileAuthStale(selectedLoginProfile)">
                  · 已超过建议刷新间隔（仍可运行）
                </template>
              </p>
              <p v-else-if="taskRequiresLogin && !selectedLoginProfileId" class="field-hint field-hint--warn">
                请选择一个已维护登录态的配置
              </p>
              <p v-else class="field-hint">
                公开页可不选；需登录站点请勾选并选择配置后直接抓取/提取
              </p>
              <button class="btn-ghost btn-sm" type="button" @click="openDrawer('profile')">管理登录配置</button>
            </div>
          </div>
        </aside>
      </div>
    </Teleport>

    <!-- 任务保存向导 -->
    <div
      v-if="showTaskSaveWizard"
      class="drawer-overlay"
      data-lenis-prevent
      @click.self="closeTaskSaveWizard"
    >
      <aside class="drawer drawer--wizard">
        <header class="drawer__head">
          <div>
            <h2 class="drawer__title">{{ activeTaskId ? '更新任务' : '保存为任务' }}</h2>
            <p class="drawer__desc">分步确认名称、登录绑定后保存</p>
          </div>
          <button class="drawer__close" type="button" aria-label="关闭" @click="closeTaskSaveWizard">×</button>
        </header>
        <div class="drawer__body">
          <ol class="wizard-steps">
            <li :class="{ 'wizard-steps__item--active': taskWizardStep === 1, 'wizard-steps__item--done': taskWizardStep > 1 }">1. 名称</li>
            <li :class="{ 'wizard-steps__item--active': taskWizardStep === 2, 'wizard-steps__item--done': taskWizardStep > 2 }">2. 登录</li>
            <li :class="{ 'wizard-steps__item--active': taskWizardStep === 3 }">3. 确认</li>
          </ol>

          <div v-if="taskWizardStep === 1" class="wizard-panel">
            <div class="form-group">
              <label>任务名称 <span class="req">*</span></label>
              <input v-model="taskNameInput" class="task-save-bar__input" placeholder="例如：企查查企业详情" />
            </div>
            <div class="wizard-summary">
              <p><strong>类型：</strong>{{ taskTabLabel(activeTab) }}</p>
              <p><strong>URL：</strong>{{ wizardTargetUrl || '（未填写）' }}</p>
              <p v-if="activeTab !== 'api'"><strong>模式：</strong>{{ activeTab === 'fetch' ? fetchForm.mode : selectForm.mode }}</p>
              <p v-else><strong>方法：</strong>{{ apiForm.method }}</p>
            </div>
            <div class="wizard-actions">
              <button class="btn-ghost btn-sm" type="button" @click="closeTaskSaveWizard">取消</button>
              <button class="btn-primary btn-sm" type="button" @click="nextTaskWizardStep">下一步</button>
            </div>
          </div>

          <div v-else-if="taskWizardStep === 2" class="wizard-panel">
            <label class="checkbox-label" style="margin-bottom: 10px">
              <input v-model="taskRequiresLogin" type="checkbox" />
              需要登录
            </label>
            <div v-if="taskRequiresLogin" class="auth-profile-panel">
              <select v-model="selectedLoginProfileId" class="auth-bind-row__select auth-bind-row__select--full">
                <option value="">— 选择登录配置 —</option>
                <option v-for="p in loginProfiles" :key="p.id" :value="p.id">
                  {{ p.site_name }}{{ profileHasAuth(p) ? '' : '（无登录态）' }}
                </option>
              </select>
              <div v-if="selectedLoginProfile" class="auth-profile-card">
                <div class="auth-profile-card__head">
                  <h4 class="auth-profile-card__title">{{ selectedLoginProfile.site_name }}</h4>
                  <span class="auth-status-pill">{{ profileProbeStatusLabel(selectedLoginProfile) }}</span>
                </div>
              </div>
              <button class="btn-link" type="button" @click="openDrawer('profile'); closeTaskSaveWizard()">管理登录配置</button>
            </div>
            <p v-else class="field-hint">公开页面可不绑定登录配置。</p>
            <div class="wizard-actions">
              <button class="btn-ghost btn-sm" type="button" @click="taskWizardStep = 1">上一步</button>
              <button class="btn-primary btn-sm" type="button" @click="nextTaskWizardStep">下一步</button>
            </div>
          </div>

          <div v-else class="wizard-panel">
            <div class="wizard-summary">
              <p><strong>名称：</strong>{{ taskNameInput.trim() || '（将使用默认名称）' }}</p>
              <p><strong>类型：</strong>{{ taskTabLabel(activeTab) }}</p>
              <p><strong>URL：</strong>{{ wizardTargetUrl }}</p>
              <p><strong>登录：</strong>{{ taskRequiresLogin ? loginProfileLabel(selectedLoginProfileId) : '不需要' }}</p>
            </div>
            <div class="wizard-actions wizard-actions--stack">
              <button class="btn-primary" type="button" :disabled="taskWizardSaving" @click="confirmTaskWizard('save')">
                {{ taskWizardSaving ? '保存中…' : (activeTaskId ? '保存更新' : '保存任务') }}
              </button>
              <button class="btn-ghost" type="button" :disabled="taskWizardSaving" @click="confirmTaskWizard('save_and_run')">
                保存并立即运行
              </button>
              <button class="btn-ghost" type="button" :disabled="taskWizardSaving" @click="confirmTaskWizard('save_and_new')">
                保存并新建
              </button>
              <button class="btn-ghost btn-sm" type="button" :disabled="taskWizardSaving" @click="taskWizardStep = 2">上一步</button>
            </div>
          </div>
        </div>
      </aside>
    </div>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, onMounted } from 'vue';
import client from '../api/client';
import type { ApiResponse, ModelConfig } from '../types';
import { toast } from '../composables/useToast';
import { prettyPrintHtml, buildHtmlPreviewSrcdoc } from '../utils/prettyHtml';
import KvEditor from '../components/KvEditor.vue';
import {
  createLoginProfileId,
  deleteLoginProfileRemote,
  downloadJson,
  emptyLoginProfileFields,
  exportLoginProfile,
  fetchLoginProfiles,
  importLoginProfile,
  isProfileAuthStale,
  probeLoginProfile,
  profileHasAuth,
  upsertLoginProfile,
  type ScrapeLoginProfile,
} from '../composables/useScrapeLoginProfiles';
import {
  createScrapeTaskId,
  deleteScrapeTaskRemote,
  exportScrapeTask,
  fetchScrapeTasks,
  formatAuthUpdatedTime,
  formatTaskTime,
  importScrapeTask,
  normalizeAdvanced,
  normalizeMaxLength,
  isMaxLengthUnlimited,
  normalizeTimeoutSec,
  upsertScrapeTask,
  type ScrapeApiBodyType,
  type ScrapeApiMethod,
  type ScrapeTask,
  type ScrapeTaskTab,
} from '../composables/useScrapeTasks';
import {
  XHS_LOGIN_URL,
  fetchXhsStatus,
  isXhsLoginProfile,
  parseStorageState,
  xhsFetchComments,
  xhsFetchNote,
  xhsSearchNotes,
  type XhsComment,
  type XhsNote,
  type XhsStatus,
} from '../composables/useXhsDemo';

interface ScraplingStatus {
  enabled?: boolean;
  parser_available?: boolean;
  fetchers_available?: boolean;
  available_modes?: string[];
  default_mode?: string;
  default_timeout?: number;
  max_content_length?: number;
  python_executable?: string;
  python_version?: string;
}

interface FetchResult {
  url: string;
  mode: string;
  output: string;
  content: string;
  truncated?: boolean;
  elapsed_ms?: number;
}

interface SelectResult {
  url: string;
  mode: string;
  data: Record<string, unknown>;
  elapsed_ms?: number;
}

interface ApiRequestResult {
  url: string;
  method: string;
  status_code: number;
  ok?: boolean;
  content_type?: string;
  content: string;
  data?: unknown;
  truncated?: boolean;
  elapsed_ms?: number;
  cookie_count?: number;
}

interface FormatMeta {
  model?: string;
  model_name?: string;
  elapsed_ms?: number;
  input_truncated?: boolean;
  output_format?: string;
}

function aiFormatTargetLabel(source: 'fetch' | 'select', outputFormat?: string) {
  if (source === 'select' || outputFormat === 'json') return 'JSON';
  if (outputFormat === 'markdown') return 'Markdown';
  if (outputFormat === 'html') return 'Markdown（HTML→MD）';
  return 'JSON（文本→JSON）';
}

interface DemoPreset {
  id: string;
  title: string;
  description: string;
  tab: 'fetch' | 'select';
  url: string;
  mode: 'http' | 'dynamic' | 'stealthy';
  fetch?: {
    output: 'text' | 'markdown' | 'html';
    css_selector?: string;
    headless?: boolean;
    solve_cloudflare?: boolean;
    real_chrome?: boolean;
  };
  select?: {
    multiple: boolean;
    selectors: Record<string, string>;
    headless?: boolean;
    solve_cloudflare?: boolean;
    real_chrome?: boolean;
  };
  advanced?: {
    timeout?: number;
    max_length?: number;
    cookies_json?: string;
    storage_state_json?: string;
    open?: boolean;
  };
}

/** 公开演示站，http 模式即可运行，无需浏览器 */
const demoPresets: DemoPreset[] = [
  {
    id: 'quotes-fetch-text',
    title: '名言站 · 首页正文',
    description: '抓取 quotes.toscrape.com 全部可见文本，适合首次连通性测试。',
    tab: 'fetch',
    url: 'https://quotes.toscrape.com/',
    mode: 'http',
    fetch: { output: 'text' },
  },
  {
    id: 'quotes-fetch-css',
    title: '名言站 · 仅名言句子',
    description: '用 CSS 选择器 .quote .text::text 只提取名言正文。',
    tab: 'fetch',
    url: 'https://quotes.toscrape.com/',
    mode: 'http',
    fetch: { output: 'text', css_selector: '.quote .text::text' },
  },
  {
    id: 'quotes-fetch-md',
    title: '名言站 · Markdown',
    description: '将 body 转为 Markdown，便于 Agent 阅读。',
    tab: 'fetch',
    url: 'https://quotes.toscrape.com/',
    mode: 'http',
    fetch: { output: 'markdown' },
  },
  {
    id: 'example-fetch',
    title: 'Example.com · 最小验证',
    description: '极简静态页，网络正常时通常 1 秒内返回。',
    tab: 'fetch',
    url: 'https://example.com/',
    mode: 'http',
    fetch: { output: 'text', css_selector: 'h1::text, p::text' },
  },
  {
    id: 'quotes-select',
    title: '名言站 · 名言与作者',
    description: '结构化提取多条名言和作者，multiple=true 返回列表。',
    tab: 'select',
    url: 'https://quotes.toscrape.com/',
    mode: 'http',
    select: {
      multiple: true,
      selectors: {
        quote: '.quote .text::text',
        author: '.quote .author::text',
        tag: '.quote .tag::text',
      },
    },
  },
  {
    id: 'books-select',
    title: '书籍站 · 书名与价格',
    description: 'books.toscrape.com 首页商品列表，提取书名、价格、库存。',
    tab: 'select',
    url: 'https://books.toscrape.com/',
    mode: 'http',
    select: {
      multiple: true,
      selectors: {
        title: 'article.product_pod h3 a::text',
        price: '.price_color::text',
        stock: '.instock.availability::text',
      },
    },
  },
  {
    id: 'qcc-fetch',
    title: '企查查 · 公司详情页',
    description: '需登录：在「登录配置」抽屉完成站点登录后保存任务；stealthy + 本机 Chrome。',
    tab: 'fetch',
    url: 'https://www.qcc.com/firm/xxxxxxxx.html',
    mode: 'stealthy',
    fetch: {
      output: 'markdown',
      headless: false,
      solve_cloudflare: true,
      real_chrome: true,
    },
    advanced: {
      timeout: 90,
      max_length: 50000,
      open: true,
    },
  },
  {
    id: 'qcc-select',
    title: '企查查 · 结构化字段',
    description: '需登录：在「登录配置」抽屉登录并保存任务；选择器请按实际页面调整。',
    tab: 'select',
    url: 'https://www.qcc.com/firm/xxxxxxxx.html',
    mode: 'stealthy',
    select: {
      multiple: false,
      headless: false,
      solve_cloudflare: true,
      real_chrome: true,
      selectors: {
        company_name: 'h1::text',
        page_title: 'title::text',
      },
    },
    advanced: {
      timeout: 90,
      open: true,
    },
  },
];

const SCRAPLING_TIMEOUT = 120000;
const advancedOpen = ref(false);
const profileAdvancedOpen = ref(false);

const showDemoDrawer = ref(false);
const showProfileDrawer = ref(false);
const showTaskDrawer = ref(false);
const showSettingsDrawer = ref(false);

function closeDrawers() {
  showDemoDrawer.value = false;
  showProfileDrawer.value = false;
  showTaskDrawer.value = false;
  showSettingsDrawer.value = false;
}

function openDrawer(which: 'demo' | 'profile' | 'task' | 'settings') {
  showDemoDrawer.value = which === 'demo';
  showProfileDrawer.value = which === 'profile';
  showTaskDrawer.value = which === 'task';
  showSettingsDrawer.value = which === 'settings';
}

function onApiLoginProfilePick() {
  if (selectedLoginProfileId.value) {
    taskRequiresLogin.value = true;
  }
}

type ScraplingTab = 'fetch' | 'select' | 'api' | 'xhs';

function switchTab(tab: ScraplingTab) {
  activeTab.value = tab;
  if (tab === 'xhs') {
    void loadXhsStatus();
  }
}

function taskTabLabel(tab: ScrapeTaskTab | string) {
  if (tab === 'fetch') return '页面抓取';
  if (tab === 'api') return '接口请求';
  return '结构化提取';
}

const activeForm = computed(() => (activeTab.value === 'fetch' ? fetchForm : selectForm));

const settingsSummary = computed(() => {
  const parts: string[] = [];
  if (activeTab.value === 'api') {
    parts.push(apiForm.method);
    if (apiForm.method === 'POST' && apiForm.body_type !== 'none') {
      parts.push(apiForm.body_type);
    }
  } else if (activeTab.value !== 'xhs') {
    const form = activeForm.value;
    if (!form.headless) parts.push('有界面');
    if (form.real_chrome) parts.push('Chrome');
    if (form.solve_cloudflare) parts.push('CF');
    if (form.network_idle) parts.push('idle');
  }
  if (advancedOptions.timeout) parts.push(`${normalizeTimeoutSec(advancedOptions.timeout)}s`);
  if ((activeTab.value === 'fetch' || activeTab.value === 'api') && advancedOptions.max_length != null) {
    if (isMaxLengthUnlimited(advancedOptions.max_length)) parts.push('不限长度');
    else parts.push(`≤${normalizeMaxLength(advancedOptions.max_length)}`);
  }
  if (activeTab.value !== 'api' && advancedOptions.ai_format_model_config_id) {
    parts.push(`AI: ${aiFormatModelLabel(advancedOptions.ai_format_model_config_id)}`);
  }
  if (taskRequiresLogin.value) {
    parts.push(selectedLoginProfileId.value ? `登录:${loginProfileLabel(selectedLoginProfileId.value)}` : '需登录');
  }
  return parts.length ? parts.join(' · ') : '默认';
});

const staleProfileCount = computed(() =>
  loginProfiles.value.filter((p) => profileHasAuth(p) && isProfileAuthStale(p)).length,
);

const xhsStatus = ref<XhsStatus>({ available: false });
const xhsProfileId = ref('');
const xhsKeyword = ref('编程副业');
const xhsSort = ref<'general' | 'popularity_descending' | 'time_descending'>('general');
const xhsSearching = ref(false);
const xhsError = ref('');
const xhsNotes = ref<XhsNote[]>([]);
const xhsLastKeyword = ref('');
const xhsSearchElapsed = ref(0);
const xhsSelectedNoteId = ref('');
const xhsSelectedNote = ref<XhsNote | null>(null);
const xhsComments = ref<XhsComment[]>([]);
const xhsDetailLoading = ref(false);
const xhsCommentsLoading = ref(false);
const xhsDetailElapsed = ref(0);
const xhsCommentsElapsed = ref(0);

const xhsLoginProfiles = computed(() => {
  const withAuth = loginProfiles.value.filter((p) => profileHasAuth(p));
  const xhsFirst = withAuth.filter((p) => isXhsLoginProfile(p));
  const others = withAuth.filter((p) => !isXhsLoginProfile(p));
  return [...xhsFirst, ...others];
});

async function loadXhsStatus() {
  try {
    xhsStatus.value = await fetchXhsStatus();
  } catch {
    xhsStatus.value = { available: false };
  }
}

function getXhsProfile() {
  const profile = loginProfiles.value.find((p) => p.id === xhsProfileId.value);
  if (!profile) {
    throw new Error('请选择登录配置');
  }
  return profile;
}

function prepareXhsLoginProfile() {
  resetProfileForm();
  activeProfileId.value = '';
  profileForm.site_name = '小红书';
  profileForm.login_url = XHS_LOGIN_URL;
  profileAdvancedOpen.value = true;
  openDrawer('profile');
  toast.info('请点击「开始登录」，在 Chrome 中扫码后「登录结束」并保存');
}

async function runXhsSearch() {
  xhsError.value = '';
  xhsNotes.value = [];
  xhsSelectedNoteId.value = '';
  xhsSelectedNote.value = null;
  xhsComments.value = [];
  const keyword = xhsKeyword.value.trim();
  if (!keyword) {
    xhsError.value = '请填写搜索关键词';
    return;
  }
  let storageState: Record<string, unknown>;
  try {
    storageState = parseStorageState(getXhsProfile());
  } catch (e: any) {
    xhsError.value = e?.message || '登录配置无效';
    return;
  }
  xhsSearching.value = true;
  try {
    const result = await xhsSearchNotes({
      storage_state: storageState,
      keyword,
      page: 1,
      page_size: 20,
      sort: xhsSort.value,
    });
    xhsNotes.value = result.notes || [];
    xhsLastKeyword.value = keyword;
    xhsSearchElapsed.value = result.elapsed_ms || 0;
    if (!xhsNotes.value.length) {
      xhsError.value = result.raw_item_count === 0
        ? '未搜索到笔记，请换关键词或重新保存登录配置'
        : '搜索结果解析失败，请稍后重试';
    }
  } catch (e: any) {
    xhsError.value = e?.message || '搜索失败';
  } finally {
    xhsSearching.value = false;
  }
}

async function selectXhsNote(note: XhsNote) {
  if (!note.note_id || !note.xsec_token) {
    xhsError.value = '笔记缺少 note_id 或 xsec_token';
    return;
  }
  xhsSelectedNoteId.value = note.note_id;
  xhsSelectedNote.value = note;
  xhsComments.value = [];
  xhsError.value = '';
  let storageState: Record<string, unknown>;
  try {
    storageState = parseStorageState(getXhsProfile());
  } catch (e: any) {
    xhsError.value = e?.message || '登录配置无效';
    return;
  }

  xhsDetailLoading.value = true;
  xhsCommentsLoading.value = true;
  try {
    const [detailRes, commentsRes] = await Promise.all([
      xhsFetchNote({
        storage_state: storageState,
        note_id: note.note_id,
        xsec_token: note.xsec_token,
        xsec_source: note.xsec_source || 'pc_search',
      }),
      xhsFetchComments({
        storage_state: storageState,
        note_id: note.note_id,
        xsec_token: note.xsec_token,
        max_count: 20,
      }),
    ]);
    xhsSelectedNote.value = detailRes.note;
    xhsDetailElapsed.value = detailRes.elapsed_ms || 0;
    xhsComments.value = commentsRes.comments || [];
    xhsCommentsElapsed.value = commentsRes.elapsed_ms || 0;
  } catch (e: any) {
    xhsError.value = e?.message || '加载笔记详情失败';
  } finally {
    xhsDetailLoading.value = false;
    xhsCommentsLoading.value = false;
  }
}

const loginProfiles = ref<ScrapeLoginProfile[]>([]);
const activeProfileId = ref('');
const profilesLoading = ref(false);
const profilesError = ref('');

const profileForm = reactive({
  site_name: '',
  login_url: '',
  storage_state_json: '',
  cookies_json: '',
  auth_updated_at: null as number | null,
  refresh_interval_hours: 168,
  keep_alive_enabled: true,
  keep_alive_interval_hours: 24,
  probe_url: '',
  last_probe_at: null as number | null,
  last_probe_status: null as string | null,
  last_probe_message: '',
  last_probe_url: '',
  auth_status: 'missing' as string | null,
});

const scrapeTasks = ref<ScrapeTask[]>([]);
const activeTaskId = ref('');
const taskNameInput = ref('');
const taskRequiresLogin = ref(false);
const selectedLoginProfileId = ref('');
const runningTaskId = ref('');
const tasksLoading = ref(false);
const tasksError = ref('');

const authLoginSessionId = ref('');
const authLoginBusy = ref(false);
const profileProbeBusy = ref(false);

const advancedOptions = reactive({
  timeout: null as number | null,
  max_length: null as number | null,
  cookies_json: '',
  storage_state_json: '',
  ai_format_model_config_id: null as number | null,
  ai_format_instruction: '',
});

const profileFormAsProfile = computed((): ScrapeLoginProfile => ({
  id: activeProfileId.value,
  site_name: profileForm.site_name,
  login_url: profileForm.login_url,
  storage_state_json: profileForm.storage_state_json,
  cookies_json: profileForm.cookies_json,
  auth_updated_at: profileForm.auth_updated_at,
  refresh_interval_hours: profileForm.refresh_interval_hours,
  keep_alive_enabled: profileForm.keep_alive_enabled,
  keep_alive_interval_hours: profileForm.keep_alive_interval_hours,
  probe_url: profileForm.probe_url,
  last_probe_at: profileForm.last_probe_at,
  last_probe_status: profileForm.last_probe_status,
  last_probe_message: profileForm.last_probe_message,
  last_probe_url: profileForm.last_probe_url,
  auth_status: profileForm.auth_status,
  created_at: 0,
  updated_at: 0,
}));

const selectedLoginProfile = computed(() =>
  loginProfiles.value.find((p) => p.id === selectedLoginProfileId.value),
);

const activeTab = ref<ScraplingTab>('fetch');
const activeDemoId = ref('');
const runningDemoId = ref('');
const loadingStatus = ref(true);
const statusError = ref('');
const status = reactive<ScraplingStatus>({});

const fetchForm = reactive({
  url: 'https://quotes.toscrape.com/',
  mode: 'http',
  output: 'text',
  css_selector: '',
  headless: true,
  solve_cloudflare: false,
  real_chrome: true,
  network_idle: true,
});

const fetching = ref(false);
const fetchError = ref('');
const fetchResult = ref<FetchResult | null>(null);

const selectForm = reactive({
  url: 'https://quotes.toscrape.com/',
  mode: 'http',
  multiple: true,
  headless: true,
  solve_cloudflare: false,
  real_chrome: true,
  network_idle: true,
});

interface SelectorRow { id: number; field: string; selector: string; }
let selectorId = 0;
const selectorRows = ref<SelectorRow[]>([
  { id: ++selectorId, field: 'quote', selector: '.quote .text::text' },
  { id: ++selectorId, field: 'author', selector: '.quote .author::text' },
]);

const selecting = ref(false);
const selectError = ref('');
const selectResult = ref<SelectResult | null>(null);

const apiForm = reactive({
  url: 'https://httpbin.org/get',
  method: 'GET' as ScrapeApiMethod,
  headers_json: '',
  params_json: '',
  body: '',
  body_type: 'json' as ScrapeApiBodyType,
});

const requestingApi = ref(false);
const apiError = ref('');
const apiResult = ref<ApiRequestResult | null>(null);

const apiBodyPlaceholder = computed(() =>
  apiForm.body_type === 'form' ? '{"key":"value"}' : '{"id":1}',
);

const modelConfigs = ref<ModelConfig[]>([]);
const textModelConfigs = computed(() =>
  modelConfigs.value.filter((m) => (m.modelType || 'text') === 'text'),
);
const canAiFormat = computed(
  () => textModelConfigs.value.length > 0 && !!advancedOptions.ai_format_model_config_id,
);

function aiFormatModelLabel(modelConfigId?: number | null) {
  if (!modelConfigId) return '未选择';
  const model = textModelConfigs.value.find((m) => m.id === modelConfigId);
  if (model) return `${model.name} (${model.model})`;
  return `模型 #${modelConfigId}（非文本或已删除）`;
}

function ensureValidAiFormatModelSelection() {
  const id = advancedOptions.ai_format_model_config_id;
  if (!id) return;
  if (!textModelConfigs.value.some((m) => m.id === id)) {
    advancedOptions.ai_format_model_config_id = null;
  }
}

const fetchViewMode = ref<'raw' | 'formatted'>('raw');
const fetchHtmlViewMode = ref<'source' | 'pretty' | 'preview'>('pretty');
const selectViewMode = ref<'raw' | 'formatted'>('raw');
const fetchFormatted = ref('');
const selectFormatted = ref('');
const fetchFormatMeta = ref<FormatMeta | null>(null);
const selectFormatMeta = ref<FormatMeta | null>(null);
const fetchFormatting = ref(false);
const selectFormatting = ref(false);
const fetchFormatError = ref('');
const selectFormatError = ref('');

const isFetchHtmlOutput = computed(
  () => fetchResult.value?.output === 'html' && fetchViewMode.value === 'raw',
);

const showFetchHtmlPreview = computed(
  () => isFetchHtmlOutput.value && fetchHtmlViewMode.value === 'preview',
);

const fetchHtmlPreviewSrcdoc = computed(() =>
  fetchResult.value?.content ? buildHtmlPreviewSrcdoc(fetchResult.value.content) : '',
);

const fetchDisplayContent = computed(() => {
  if (fetchViewMode.value === 'formatted' && fetchFormatted.value) {
    return fetchFormatted.value;
  }
  const content = fetchResult.value?.content || '';
  if (fetchResult.value?.output === 'html' && fetchViewMode.value === 'raw') {
    if (fetchHtmlViewMode.value === 'source') return content;
    if (fetchHtmlViewMode.value === 'pretty') return prettyPrintHtml(content);
  }
  return content;
});

const selectDisplayContent = computed(() => {
  if (selectViewMode.value === 'formatted' && selectFormatted.value) {
    return selectFormatted.value;
  }
  return selectResult.value ? formatJson(selectResult.value.data) : '';
});

function clearFetchFormatState() {
  fetchFormatted.value = '';
  fetchFormatMeta.value = null;
  fetchFormatError.value = '';
  fetchViewMode.value = 'raw';
  fetchHtmlViewMode.value = 'pretty';
}

function clearSelectFormatState() {
  selectFormatted.value = '';
  selectFormatMeta.value = null;
  selectFormatError.value = '';
  selectViewMode.value = 'raw';
}

async function loadModelConfigs() {
  try {
    const { data } = await client.get<ApiResponse<ModelConfig[]>>('/model-configs', {
      params: { model_type: 'text' },
    });
    modelConfigs.value = (data.data || []).map((c: Record<string, unknown>) => ({
      id: c.id as number,
      name: c.name as string,
      provider: c.provider as ModelConfig['provider'],
      model: c.model as string,
      baseUrl: (c.baseUrl ?? c.base_url ?? '') as string,
      isDefault: (c.isDefault ?? c.is_default ?? 0) as number,
      modelType: (c.modelType ?? c.model_type ?? 'text') as string,
    }));
    ensureValidAiFormatModelSelection();
  } catch (e) {
    console.error('[Scrapling] 加载文本模型配置失败', e);
  }
}

async function handleAiFormat(source: 'fetch' | 'select') {
  const isFetch = source === 'fetch';
  const result = isFetch ? fetchResult.value : selectResult.value;
  if (!result) return;
  if (!canAiFormat.value) {
    const msg = advancedOptions.ai_format_model_config_id
      ? '所选模型无效，请在高级选项中重新选择 text（文本）类型模型'
      : '请先在高级选项中选择 text（文本）类型模型';
    if (isFetch) fetchFormatError.value = msg;
    else selectFormatError.value = msg;
    toast.error(msg);
    openDrawer('settings');
    return;
  }

  const content = isFetch
    ? (result as FetchResult).content
    : formatJson((result as SelectResult).data);

  if (isFetch) {
    fetchFormatting.value = true;
    fetchFormatError.value = '';
  } else {
    selectFormatting.value = true;
    selectFormatError.value = '';
  }

  try {
    const payload: Record<string, unknown> = {
      source,
      content,
      url: result.url,
      output_format: isFetch ? fetchForm.output : 'json',
    };
    if (advancedOptions.ai_format_model_config_id) {
      payload.model_config_id = advancedOptions.ai_format_model_config_id;
    }
    if (advancedOptions.ai_format_instruction.trim()) {
      payload.instruction = advancedOptions.ai_format_instruction.trim();
    }
    const { data } = await client.post<ApiResponse<{
      formatted: string;
      output_format?: string;
      model?: string;
      model_name?: string;
      elapsed_ms?: number;
      input_truncated?: boolean;
    }>>('/scrapling/format', payload, { timeout: 180000 });
    const formatted = unwrapApiResponse(data);
    const meta: FormatMeta = {
      model: formatted.model,
      model_name: formatted.model_name,
      elapsed_ms: formatted.elapsed_ms,
      input_truncated: formatted.input_truncated,
      output_format: formatted.output_format,
    };
    if (isFetch) {
      fetchFormatted.value = formatted.formatted;
      fetchFormatMeta.value = meta;
      fetchViewMode.value = 'formatted';
    } else {
      selectFormatted.value = formatted.formatted;
      selectFormatMeta.value = meta;
      selectViewMode.value = 'formatted';
    }
    toast.success('AI 格式化完成');
  } catch (e: any) {
    const msg = e?.message || e?.response?.data?.message || 'AI 格式化失败';
    if (isFetch) fetchFormatError.value = msg;
    else selectFormatError.value = msg;
    toast.error(msg);
  } finally {
    if (isFetch) fetchFormatting.value = false;
    else selectFormatting.value = false;
  }
}

function addSelectorRow() {
  selectorRows.value.push({ id: ++selectorId, field: '', selector: '' });
}

function removeSelectorRow(index: number) {
  if (selectorRows.value.length <= 1) return;
  selectorRows.value.splice(index, 1);
}

function buildSelectors(): Record<string, string> {
  const map: Record<string, string> = {};
  for (const row of selectorRows.value) {
    const field = row.field.trim();
    const selector = row.selector.trim();
    if (field && selector) map[field] = selector;
  }
  return map;
}

function formatJson(data: unknown) {
  return JSON.stringify(data, null, 2);
}

/** 校验 chat_server 统一响应：HTTP 200 但 code≠200 时也要当错误处理 */
function unwrapApiResponse<T>(data: ApiResponse<T>): T {
  if (data.code !== 200) {
    throw new Error(data.message || `请求失败 (${data.code})`);
  }
  if (data.data == null) {
    throw new Error(data.message || '接口返回空数据');
  }
  return data.data;
}

function isQccDemo(demo: DemoPreset) {
  return demo.id.startsWith('qcc-');
}

function loginProfileLabel(profileId?: string | null) {
  if (!profileId) return '未选择登录配置';
  const profile = loginProfiles.value.find((p) => p.id === profileId);
  return profile?.site_name || profileId;
}

function profileProbeStatusLabel(profile: ScrapeLoginProfile | undefined) {
  const status = profile?.auth_status || profile?.last_probe_status;
  if (status === 'valid') return '已验证';
  if (status === 'expired') return '已失效';
  if (status === 'error') return '验证失败';
  if (status === 'stale') return '待续期';
  if (status === 'missing') return '无登录态';
  return isProfileAuthStale(profile || profileFormAsProfile.value) ? '建议刷新' : '未验证';
}

function resetProfileForm() {
  const empty = emptyLoginProfileFields();
  profileForm.site_name = empty.site_name;
  profileForm.login_url = empty.login_url;
  profileForm.storage_state_json = empty.storage_state_json;
  profileForm.cookies_json = empty.cookies_json;
  profileForm.auth_updated_at = empty.auth_updated_at ?? null;
  profileForm.refresh_interval_hours = empty.refresh_interval_hours;
  profileForm.keep_alive_enabled = empty.keep_alive_enabled ?? true;
  profileForm.keep_alive_interval_hours = empty.keep_alive_interval_hours ?? 24;
  profileForm.probe_url = empty.probe_url || '';
  profileForm.last_probe_at = empty.last_probe_at ?? null;
  profileForm.last_probe_status = empty.last_probe_status ?? null;
  profileForm.last_probe_message = empty.last_probe_message || '';
  profileForm.last_probe_url = empty.last_probe_url || '';
  profileForm.auth_status = empty.auth_status ?? 'missing';
}

function loadLoginProfile(profile: ScrapeLoginProfile) {
  activeProfileId.value = profile.id;
  profileForm.site_name = profile.site_name;
  profileForm.login_url = profile.login_url;
  profileForm.storage_state_json = profile.storage_state_json || '';
  profileForm.cookies_json = profile.cookies_json || '';
  profileForm.auth_updated_at = profile.auth_updated_at ?? null;
  profileForm.refresh_interval_hours = profile.refresh_interval_hours || 168;
  profileForm.keep_alive_enabled = profile.keep_alive_enabled ?? true;
  profileForm.keep_alive_interval_hours = profile.keep_alive_interval_hours || 24;
  profileForm.probe_url = profile.probe_url || '';
  profileForm.last_probe_at = profile.last_probe_at ?? null;
  profileForm.last_probe_status = profile.last_probe_status ?? null;
  profileForm.last_probe_message = profile.last_probe_message || '';
  profileForm.last_probe_url = profile.last_probe_url || '';
  profileForm.auth_status = profile.auth_status ?? null;
  profileAdvancedOpen.value = true;
}

async function reloadProfiles() {
  profilesLoading.value = true;
  profilesError.value = '';
  try {
    loginProfiles.value = await fetchLoginProfiles();
    if (!xhsProfileId.value && xhsLoginProfiles.value.length) {
      xhsProfileId.value = xhsLoginProfiles.value[0].id;
    }
  } catch (e: any) {
    profilesError.value = e?.message || '加载登录配置失败';
  } finally {
    profilesLoading.value = false;
  }
}

async function saveLoginProfile(updateExisting = false) {
  if (!profileForm.site_name.trim()) {
    toast.error('请填写站点名称');
    return;
  }
  if (!profileForm.login_url.trim()) {
    toast.error('请填写登录页 URL');
    return;
  }
  const now = Date.now();
  const existing = updateExisting
    ? loginProfiles.value.find((p) => p.id === activeProfileId.value)
    : undefined;
  const profile: ScrapeLoginProfile = {
    id: existing?.id || createLoginProfileId(),
    site_name: profileForm.site_name.trim(),
    login_url: profileForm.login_url.trim(),
    storage_state_json: profileForm.storage_state_json,
    cookies_json: profileForm.cookies_json,
    auth_updated_at: profileForm.auth_updated_at,
    refresh_interval_hours: profileForm.refresh_interval_hours || 168,
    keep_alive_enabled: profileForm.keep_alive_enabled,
    keep_alive_interval_hours: profileForm.keep_alive_interval_hours || 24,
    probe_url: profileForm.probe_url.trim(),
    last_probe_at: profileForm.last_probe_at,
    last_probe_status: profileForm.last_probe_status,
    last_probe_message: profileForm.last_probe_message,
    last_probe_url: profileForm.last_probe_url,
    auth_status: profileForm.auth_status,
    created_at: existing?.created_at || now,
    updated_at: now,
  };
  try {
    const saved = await upsertLoginProfile(profile);
    loginProfiles.value = [saved, ...loginProfiles.value.filter((p) => p.id !== saved.id)];
    loadLoginProfile(saved);
    toast.success(updateExisting ? '登录配置已更新' : '登录配置已保存');
  } catch (e: any) {
    toast.error(e?.message || '保存登录配置失败');
  }
}

function deleteLoginProfile(profileId: string) {
  void (async () => {
    try {
      await deleteLoginProfileRemote(profileId);
      loginProfiles.value = loginProfiles.value.filter((p) => p.id !== profileId);
      if (activeProfileId.value === profileId) {
        activeProfileId.value = '';
        resetProfileForm();
      }
      if (selectedLoginProfileId.value === profileId) selectedLoginProfileId.value = '';
      toast.info('登录配置已删除');
    } catch (e: any) {
      toast.error(e?.message || '删除失败');
    }
  })();
}

async function exportLoginProfileFile(profileId: string) {
  try {
    const data = await exportLoginProfile(profileId);
    const profile = loginProfiles.value.find((p) => p.id === profileId);
    downloadJson(`${profile?.site_name || 'login'}-${profileId}.json`, data);
  } catch (e: any) {
    toast.error(e?.message || '导出失败');
  }
}

async function exportActiveProfile() {
  if (!activeProfileId.value) return;
  await exportLoginProfileFile(activeProfileId.value);
}

function replaceProfileInList(profile: ScrapeLoginProfile) {
  loginProfiles.value = [profile, ...loginProfiles.value.filter((p) => p.id !== profile.id)];
  if (activeProfileId.value === profile.id) {
    loadLoginProfile(profile);
  }
}

async function triggerProfileProbe(profileId = activeProfileId.value, silent = false) {
  if (!profileId) {
    if (!silent) toast.error('请先选择登录配置');
    return null;
  }
  profileProbeBusy.value = true;
  try {
    const profile = await probeLoginProfile(profileId);
    replaceProfileInList(profile);
    if (!silent) {
      if (profile.auth_status === 'valid') {
        toast.success(`登录态验证通过：${profile.site_name}`);
      } else {
        toast.info(profile.last_probe_message || `登录态状态：${profileProbeStatusLabel(profile)}`);
      }
    }
    return profile;
  } catch (e: any) {
    if (!silent) toast.error(e?.message || '登录态验证失败');
    return null;
  } finally {
    profileProbeBusy.value = false;
  }
}

async function bulkProbeStaleProfiles() {
  const staleProfiles = loginProfiles.value.filter((profile) => isProfileAuthStale(profile));
  for (const profile of staleProfiles) {
    await triggerProfileProbe(profile.id, true);
  }
  toast.success('批量验证完成');
}

async function onImportProfileFile(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  try {
    const text = await file.text();
    const payload = JSON.parse(text) as Record<string, unknown>;
    const saved = await importLoginProfile(payload);
    loginProfiles.value = [saved, ...loginProfiles.value.filter((p) => p.id !== saved.id)];
    loadLoginProfile(saved);
    toast.success('登录配置已导入');
  } catch (e: any) {
    toast.error(e?.message || '导入失败');
  }
}

function resolveTargetUrl(): string {
  if (activeTab.value === 'fetch') return fetchForm.url.trim();
  if (activeTab.value === 'api') return apiForm.url.trim();
  return selectForm.url.trim();
}

function resolveVerifyUrl(): string | undefined {
  const targetUrl = resolveTargetUrl();
  if (!targetUrl || targetUrl.includes('xxxxxxxx')) return undefined;
  return targetUrl;
}

function resolveLoginProfileForRun(task?: ScrapeTask): ScrapeLoginProfile | undefined {
  const requiresLogin = task?.requires_login ?? taskRequiresLogin.value;
  if (!requiresLogin) return undefined;
  const profileId = task?.login_profile_id || selectedLoginProfileId.value;
  if (!profileId) return undefined;
  return loginProfiles.value.find((p) => p.id === profileId);
}

function warnIfAuthStale(profile: ScrapeLoginProfile | undefined) {
  if (profile && isProfileAuthStale(profile)) {
    toast.info(`登录配置「${profile.site_name}」已超过建议刷新间隔，仍可尝试运行`, 5000);
  }
}

function validateBeforeRun(task?: ScrapeTask): string | null {
  const requiresLogin = task?.requires_login ?? taskRequiresLogin.value;
  if (!requiresLogin) return null;
  const profileId = task?.login_profile_id || selectedLoginProfileId.value;
  if (!profileId) {
    return '需要登录时请选择登录配置';
  }
  const profile = loginProfiles.value.find((p) => p.id === profileId);
  if (!profile || !profileHasAuth(profile)) {
    return '所选登录配置无效或未维护登录态';
  }
  warnIfAuthStale(profile);
  return null;
}

async function ensureLoginProfileReady(task?: ScrapeTask) {
  const requiresLogin = task?.requires_login ?? taskRequiresLogin.value;
  if (!requiresLogin) return true;
  const profileId = task?.login_profile_id || selectedLoginProfileId.value;
  if (!profileId) return false;
  const profile = loginProfiles.value.find((p) => p.id === profileId);
  if (!profile) return false;
  if (!isProfileAuthStale(profile) && profile.auth_status !== 'expired') {
    return true;
  }
  const refreshed = await triggerProfileProbe(profileId, true);
  return !!refreshed && refreshed.auth_status !== 'expired' && profileHasAuth(refreshed);
}

async function reloadTasks(selectFirst = false) {
  tasksLoading.value = true;
  tasksError.value = '';
  try {
    scrapeTasks.value = await fetchScrapeTasks();
    if (selectFirst && scrapeTasks.value.length && !activeTaskId.value) {
      loadTask(scrapeTasks.value[0]);
    }
  } catch (e: any) {
    tasksError.value = e?.message || '加载任务失败';
  } finally {
    tasksLoading.value = false;
  }
}

function captureAdvancedFromForm(): ScrapeTask['advanced'] {
  return normalizeAdvanced({
    timeout: advancedOptions.timeout,
    max_length: advancedOptions.max_length,
    cookies_json: '',
    storage_state_json: '',
    ai_format_model_config_id: advancedOptions.ai_format_model_config_id,
    ai_format_instruction: advancedOptions.ai_format_instruction,
  });
}

function captureCurrentTaskConfig(tab: ScrapeTaskTab): Omit<ScrapeTask, 'id' | 'name' | 'created_at' | 'updated_at'> {
  const advanced = captureAdvancedFromForm();
  const base = {
    requires_login: taskRequiresLogin.value,
    login_profile_id: taskRequiresLogin.value ? selectedLoginProfileId.value || null : null,
  };
  if (tab === 'fetch') {
    return {
      ...base,
      tab: 'fetch',
      url: fetchForm.url.trim(),
      mode: fetchForm.mode as ScrapeTask['mode'],
      headless: fetchForm.headless,
      solve_cloudflare: fetchForm.solve_cloudflare,
      real_chrome: fetchForm.real_chrome,
      network_idle: fetchForm.network_idle,
      advanced,
      output: fetchForm.output as ScrapeTask['output'],
      css_selector: fetchForm.css_selector,
    };
  }
  if (tab === 'api') {
    const method = apiForm.method;
    const bodyType: ScrapeApiBodyType = method === 'GET' ? 'none' : apiForm.body_type;
    return {
      ...base,
      tab: 'api',
      url: apiForm.url.trim(),
      mode: 'http',
      headless: true,
      solve_cloudflare: false,
      real_chrome: true,
      network_idle: true,
      advanced,
      api_method: method,
      api_headers_json: apiForm.headers_json,
      api_params_json: apiForm.params_json,
      api_body: apiForm.body,
      api_body_type: bodyType,
    };
  }
  return {
    ...base,
    tab: 'select',
    url: selectForm.url.trim(),
    mode: selectForm.mode as ScrapeTask['mode'],
    headless: selectForm.headless,
    solve_cloudflare: selectForm.solve_cloudflare,
    real_chrome: selectForm.real_chrome,
    network_idle: selectForm.network_idle,
    advanced,
    multiple: selectForm.multiple,
    selectors: buildSelectors(),
  };
}

function applyAdvancedToForm(advanced: ScrapeTask['advanced'], open = true) {
  const normalized = normalizeAdvanced(advanced);
  advancedOptions.timeout = normalized.timeout;
  advancedOptions.max_length = normalized.max_length;
  advancedOptions.ai_format_model_config_id = normalized.ai_format_model_config_id ?? null;
  advancedOptions.ai_format_instruction = normalized.ai_format_instruction || '';
  ensureValidAiFormatModelSelection();
  advancedOpen.value = open;
}

function startNewTask() {
  resetTaskForm();
  toast.info('已切换到新任务');
}

function resetTaskForm() {
  activeTaskId.value = '';
  activeDemoId.value = '';
  taskNameInput.value = '';
  taskRequiresLogin.value = false;
  selectedLoginProfileId.value = '';
  activeTab.value = 'fetch';
  fetchForm.url = 'https://quotes.toscrape.com/';
  fetchForm.mode = 'http';
  fetchForm.output = 'text';
  fetchForm.css_selector = '';
  fetchForm.headless = true;
  fetchForm.solve_cloudflare = false;
  fetchForm.real_chrome = true;
  fetchForm.network_idle = true;
  selectForm.url = 'https://quotes.toscrape.com/';
  selectForm.mode = 'http';
  selectForm.multiple = true;
  selectForm.headless = true;
  selectForm.solve_cloudflare = false;
  selectForm.real_chrome = true;
  selectForm.network_idle = true;
  selectorRows.value = [
    { id: ++selectorId, field: 'quote', selector: '.quote .text::text' },
    { id: ++selectorId, field: 'author', selector: '.quote .author::text' },
  ];
  apiForm.url = 'https://httpbin.org/get';
  apiForm.method = 'GET';
  apiForm.headers_json = '';
  apiForm.params_json = '';
  apiForm.body = '';
  apiForm.body_type = 'json';
  advancedOptions.timeout = null;
  advancedOptions.max_length = null;
  advancedOptions.ai_format_model_config_id = null;
  advancedOptions.ai_format_instruction = '';
  advancedOpen.value = false;
  fetchError.value = '';
  fetchResult.value = null;
  clearFetchFormatState();
  selectError.value = '';
  selectResult.value = null;
  clearSelectFormatState();
  apiError.value = '';
  apiResult.value = null;
}

function loadTask(task: ScrapeTask) {
  activeTaskId.value = task.id;
  activeDemoId.value = task.source_demo_id || '';
  taskNameInput.value = task.name;
  taskRequiresLogin.value = !!task.requires_login;
  selectedLoginProfileId.value = task.login_profile_id || '';
  activeTab.value = task.tab;
  applyAdvancedToForm(task.advanced, true);

  if (task.tab === 'fetch') {
    fetchForm.url = task.url;
    fetchForm.mode = task.mode;
    fetchForm.output = task.output || 'text';
    fetchForm.css_selector = task.css_selector || '';
    fetchForm.headless = task.headless;
    fetchForm.solve_cloudflare = task.solve_cloudflare;
    fetchForm.real_chrome = task.real_chrome;
    fetchForm.network_idle = task.network_idle;
    fetchError.value = '';
    fetchResult.value = null;
    clearFetchFormatState();
    return;
  }

  if (task.tab === 'api') {
    apiForm.url = task.url;
    apiForm.method = task.api_method || 'GET';
    apiForm.headers_json = task.api_headers_json || '';
    apiForm.params_json = task.api_params_json || '';
    apiForm.body = task.api_body || '';
    apiForm.body_type = task.api_body_type || (apiForm.method === 'GET' ? 'none' : 'json');
    apiError.value = '';
    apiResult.value = null;
    return;
  }

  selectForm.url = task.url;
  selectForm.mode = task.mode;
  selectForm.multiple = task.multiple ?? false;
  selectForm.headless = task.headless;
  selectForm.solve_cloudflare = task.solve_cloudflare;
  selectForm.real_chrome = task.real_chrome;
  selectForm.network_idle = task.network_idle;
  selectorRows.value = Object.entries(task.selectors || {}).map(([field, selector]) => ({
    id: ++selectorId,
    field,
    selector,
  }));
  if (!selectorRows.value.length) {
    selectorRows.value = [{ id: ++selectorId, field: '', selector: '' }];
  }
  selectError.value = '';
  selectResult.value = null;
  clearSelectFormatState();
}

type SaveTaskMode = 'save' | 'save_and_new' | 'save_and_run';

const showTaskSaveWizard = ref(false);
const taskWizardStep = ref(1);
const taskWizardSaving = ref(false);

const wizardTargetUrl = computed(() => {
  if (activeTab.value === 'fetch') return fetchForm.url.trim();
  if (activeTab.value === 'api') return apiForm.url.trim();
  if (activeTab.value === 'select') return selectForm.url.trim();
  return '';
});

function closeTaskSaveWizard() {
  showTaskSaveWizard.value = false;
  taskWizardStep.value = 1;
  taskWizardSaving.value = false;
}

function openTaskSaveWizard() {
  if (activeTab.value === 'xhs') {
    toast.error('小红书 Tab 请使用登录配置，不保存为通用抓取任务');
    return;
  }
  if (!wizardTargetUrl.value) {
    toast.error('请先填写目标 URL');
    return;
  }
  if (activeTab.value === 'select' && !Object.keys(buildSelectors()).length) {
    toast.error('结构化任务请至少填写一组字段');
    return;
  }
  if (!taskNameInput.value.trim()) {
    taskNameInput.value =
      activeTab.value === 'fetch'
        ? '页面抓取任务'
        : activeTab.value === 'api'
          ? '接口请求任务'
          : '结构化提取任务';
  }
  taskWizardStep.value = 1;
  showTaskSaveWizard.value = true;
}

function openTaskSaveWizardFromDrawer() {
  closeDrawers();
  openTaskSaveWizard();
}

function nextTaskWizardStep() {
  if (taskWizardStep.value === 1) {
    if (!taskNameInput.value.trim()) {
      toast.error('请填写任务名称');
      return;
    }
    taskWizardStep.value = 2;
    return;
  }
  if (taskWizardStep.value === 2) {
    if (taskRequiresLogin.value && !selectedLoginProfileId.value) {
      toast.error('需要登录时请选择一个登录配置');
      return;
    }
    taskWizardStep.value = 3;
  }
}

function saveCurrentAsTask(mode: SaveTaskMode) {
  void saveCurrentAsTaskAsync(mode);
}

async function confirmTaskWizard(mode: SaveTaskMode) {
  taskWizardSaving.value = true;
  try {
    const ok = await saveCurrentAsTaskAsync(mode);
    if (ok) closeTaskSaveWizard();
  } finally {
    taskWizardSaving.value = false;
  }
}

async function saveCurrentAsTaskAsync(mode: SaveTaskMode): Promise<boolean> {
  const tab = activeTab.value;
  if (tab === 'xhs') {
    toast.error('小红书 Tab 请使用登录配置，不保存为通用抓取任务');
    return false;
  }
  const name =
    taskNameInput.value.trim() ||
    (tab === 'fetch' ? '页面抓取任务' : tab === 'api' ? '接口请求任务' : '结构化提取任务');
  const url =
    tab === 'fetch' ? fetchForm.url.trim() : tab === 'api' ? apiForm.url.trim() : selectForm.url.trim();
  if (!url) {
    toast.error('请先填写目标 URL');
    return false;
  }
  if (tab === 'select' && !Object.keys(buildSelectors()).length) {
    toast.error('结构化任务请至少填写一组字段');
    return false;
  }
  if (taskRequiresLogin.value && !selectedLoginProfileId.value) {
    toast.error('需要登录时请选择一个登录配置');
    return false;
  }

  const now = Date.now();
  const existing = activeTaskId.value
    ? scrapeTasks.value.find((task) => task.id === activeTaskId.value)
    : undefined;
  const isUpdate = !!existing;

  const task: ScrapeTask = {
    id: existing?.id || createScrapeTaskId(),
    name,
    created_at: existing?.created_at || now,
    updated_at: now,
    source_demo_id: activeDemoId.value || existing?.source_demo_id,
    ...captureCurrentTaskConfig(tab),
  };

  try {
    const saved = await upsertScrapeTask(task);
    scrapeTasks.value = [
      saved,
      ...scrapeTasks.value.filter((item) => item.id !== saved.id),
    ];
    if (mode === 'save_and_new') {
      resetTaskForm();
      toast.success(isUpdate ? '任务已更新，可继续录入新任务' : '任务已保存，可继续录入新任务');
      return true;
    }

    activeTaskId.value = saved.id;
    taskNameInput.value = saved.name;
    taskRequiresLogin.value = !!saved.requires_login;
    selectedLoginProfileId.value = saved.login_profile_id || '';
    toast.success(isUpdate ? '任务已保存' : '任务已创建');

    if (mode === 'save_and_run') {
      await runTask(saved);
    }
    return true;
  } catch (e: any) {
    toast.error(e?.message || '保存任务失败');
    return false;
  }
}

function deleteTask(taskId: string) {
  void deleteTaskAsync(taskId);
}

async function deleteTaskAsync(taskId: string) {
  try {
    await deleteScrapeTaskRemote(taskId);
    scrapeTasks.value = scrapeTasks.value.filter((item) => item.id !== taskId);
    if (activeTaskId.value === taskId) activeTaskId.value = '';
    toast.info('任务已删除');
  } catch (e: any) {
    toast.error(e?.message || '删除任务失败');
  }
}

async function runTask(task: ScrapeTask) {
  const err = validateBeforeRun(task);
  if (err) {
    toast.error(err);
    return;
  }
  if (!(await ensureLoginProfileReady(task))) {
    toast.error('登录态探活失败或已失效，请重新登录后再试');
    return;
  }
  loadTask(task);
  runningTaskId.value = task.id;
  try {
    if (task.tab === 'fetch') await handleFetch(task);
    else if (task.tab === 'api') await handleApiRequest(task);
    else await handleSelect(task);
  } finally {
    runningTaskId.value = '';
  }
}

function loadTaskAndClose(task: ScrapeTask) {
  loadTask(task);
  closeDrawers();
}

async function runTaskAndClose(task: ScrapeTask) {
  closeDrawers();
  await runTask(task);
}

function applyDemoAndClose(demo: DemoPreset) {
  applyDemo(demo);
  closeDrawers();
}

async function runDemoAndClose(demo: DemoPreset) {
  closeDrawers();
  await runDemo(demo);
}

async function exportActiveTask() {
  if (!activeTaskId.value) return;
  try {
    const data = await exportScrapeTask(activeTaskId.value);
    downloadJson(`${taskNameInput.value || 'task'}-${activeTaskId.value}.json`, data);
  } catch (e: any) {
    toast.error(e?.message || '导出失败');
  }
}

async function onImportTaskFile(ev: Event) {
  const input = ev.target as HTMLInputElement;
  const file = input.files?.[0];
  input.value = '';
  if (!file) return;
  try {
    const text = await file.text();
    const payload = JSON.parse(text) as Record<string, unknown>;
    const saved = await importScrapeTask(payload);
    scrapeTasks.value = [saved, ...scrapeTasks.value.filter((t) => t.id !== saved.id)];
    loadTask(saved);
    toast.success('任务已导入');
  } catch (e: any) {
    toast.error(e?.message || '导入失败');
  }
}

async function startSiteLogin() {
  const loginUrl = profileForm.login_url.trim();
  if (!loginUrl) {
    toast.error('请先填写登录页 URL');
    return;
  }
  authLoginBusy.value = true;
  try {
    const { data } = await client.post<ApiResponse<{ session_id: string; message?: string }>>(
      '/scrapling/auth/start',
      { url: loginUrl },
      { timeout: 60000 },
    );
    const payload = unwrapApiResponse(data);
    authLoginSessionId.value = payload.session_id;
    toast.info(payload.message || '请在弹出的 Chrome 窗口中完成站点登录');
  } catch (e: any) {
    toast.error(e?.message || '无法启动登录窗口');
  } finally {
    authLoginBusy.value = false;
  }
}

async function finishSiteLogin() {
  if (!authLoginSessionId.value) {
    toast.error('请先点击「登录」');
    return;
  }
  authLoginBusy.value = true;
  try {
    const body: Record<string, string> = { session_id: authLoginSessionId.value };
    const verifyUrl = resolveVerifyUrl();
    if (verifyUrl) body.verify_url = verifyUrl;
    const { data } = await client.post<ApiResponse<{
      storage_state: Record<string, unknown>;
      cookies_simple?: Record<string, string>;
      cookie_count?: number;
    }>>('/scrapling/auth/finish', body, { timeout: 120000 });
    const payload = unwrapApiResponse(data);
    profileForm.storage_state_json = JSON.stringify(payload.storage_state, null, 2);
    profileForm.cookies_json = JSON.stringify(payload.cookies_simple || {}, null, 2);
    profileForm.auth_updated_at = Date.now();
    authLoginSessionId.value = '';
    if (profileForm.site_name.trim() && profileForm.login_url.trim()) {
      await saveLoginProfile(!!activeProfileId.value);
    }
    toast.success(`登录态已保存（${payload.cookie_count ?? 0} 个 Cookie）`);
  } catch (e: any) {
    toast.error(e?.message || '保存登录态失败');
  } finally {
    authLoginBusy.value = false;
  }
}

async function cancelSiteLogin() {
  if (!authLoginSessionId.value) return;
  authLoginBusy.value = true;
  try {
    await client.post('/scrapling/auth/cancel', { session_id: authLoginSessionId.value }, { timeout: 30000 });
    authLoginSessionId.value = '';
    toast.info('已取消登录');
  } catch (e: any) {
    toast.error(e?.message || '取消登录失败');
  } finally {
    authLoginBusy.value = false;
  }
}

function parseOptionalJson(text: string, fieldName: string): unknown | undefined {
  const trimmed = text.trim();
  if (!trimmed) return undefined;
  try {
    return JSON.parse(trimmed);
  } catch {
    throw new Error(`${fieldName} 不是合法 JSON`);
  }
}

function buildAuthPayload(task?: ScrapeTask, includeMaxLength = false): Record<string, unknown> {
  const payload: Record<string, unknown> = {};
  const timeoutSec = normalizeTimeoutSec(advancedOptions.timeout);
  const maxLength = normalizeMaxLength(advancedOptions.max_length);
  if (timeoutSec != null) payload.timeout = timeoutSec;
  if (includeMaxLength && maxLength != null) payload.max_length = maxLength;
  const profile = resolveLoginProfileForRun(task);
  if (profile) {
    const cookies = parseOptionalJson(profile.cookies_json || '', 'Cookies');
    if (cookies !== undefined) payload.cookies = cookies;
    const storageState = parseOptionalJson(profile.storage_state_json || '', 'Storage State');
    if (storageState !== undefined) payload.storage_state = storageState;
  }
  return payload;
}

function requestTimeoutMs(): number {
  const sec = normalizeTimeoutSec(advancedOptions.timeout) ?? 30;
  return Math.max(SCRAPLING_TIMEOUT, sec * 1000 + 15000);
}

function applyAdvancedDemo(advanced?: DemoPreset['advanced']) {
  advancedOptions.timeout = normalizeTimeoutSec(advanced?.timeout ?? null);
  advancedOptions.max_length = normalizeMaxLength(advanced?.max_length ?? null);
  advancedOpen.value = advanced?.open ?? false;
}

function applyDemo(demo: DemoPreset) {
  activeDemoId.value = demo.id;
  activeTab.value = demo.tab;
  taskNameInput.value = demo.title;
  applyAdvancedDemo(demo.advanced);
  if (isQccDemo(demo)) {
    taskRequiresLogin.value = true;
    const qccProfile = loginProfiles.value.find((p) => p.site_name.includes('企查查') || p.login_url.includes('qcc.com'));
    if (qccProfile) {
      selectedLoginProfileId.value = qccProfile.id;
    } else {
      resetProfileForm();
      profileForm.site_name = '企查查';
      profileForm.login_url = 'https://www.qcc.com/';
    }
  }

  if (demo.tab === 'fetch' && demo.fetch) {
    fetchForm.url = demo.url;
    fetchForm.mode = demo.mode;
    fetchForm.output = demo.fetch.output;
    fetchForm.css_selector = demo.fetch.css_selector || '';
    fetchForm.headless = demo.fetch.headless ?? true;
    fetchForm.solve_cloudflare = demo.fetch.solve_cloudflare ?? false;
    fetchForm.real_chrome = demo.fetch.real_chrome ?? true;
    fetchError.value = '';
    fetchResult.value = null;
    clearFetchFormatState();
    return;
  }

  if (demo.tab === 'select' && demo.select) {
    selectForm.url = demo.url;
    selectForm.mode = demo.mode;
    selectForm.multiple = demo.select.multiple;
    selectForm.headless = demo.select.headless ?? true;
    selectForm.solve_cloudflare = demo.select.solve_cloudflare ?? false;
    selectForm.real_chrome = demo.select.real_chrome ?? true;
    selectorRows.value = Object.entries(demo.select.selectors).map(([field, selector]) => ({
      id: ++selectorId,
      field,
      selector,
    }));
    selectError.value = '';
    selectResult.value = null;
    clearSelectFormatState();
  }
}

async function runDemo(demo: DemoPreset) {
  applyDemo(demo);
  runningDemoId.value = demo.id;
  try {
    if (demo.tab === 'fetch') {
      await handleFetch();
    } else {
      await handleSelect();
    }
  } finally {
    runningDemoId.value = '';
  }
}

async function loadStatus() {
  loadingStatus.value = true;
  statusError.value = '';
  try {
    const { data } = await client.get<ApiResponse<ScraplingStatus>>('/scrapling/status');
    Object.assign(status, unwrapApiResponse(data));
  } catch (e: any) {
    statusError.value = e?.message || e?.response?.data?.message || '无法获取 Scrapling 状态';
  } finally {
    loadingStatus.value = false;
  }
}

async function handleFetch(task?: ScrapeTask) {
  const err = validateBeforeRun(task);
  if (err) {
    fetchError.value = err;
    toast.error(err);
    return;
  }
  if (!(await ensureLoginProfileReady(task))) {
    const msg = '登录态探活失败或已失效，请重新登录后再试';
    fetchError.value = msg;
    toast.error(msg);
    return;
  }
  if (!fetchForm.url.trim()) {
    fetchError.value = '请输入 URL';
    return;
  }
  fetching.value = true;
  fetchError.value = '';
  fetchResult.value = null;
  clearFetchFormatState();
  try {
    const payload: Record<string, unknown> = {
      url: fetchForm.url.trim(),
      mode: fetchForm.mode,
      output: fetchForm.output,
      headless: fetchForm.headless,
      solve_cloudflare: fetchForm.solve_cloudflare,
      real_chrome: fetchForm.real_chrome,
      network_idle: fetchForm.network_idle,
      ...buildAuthPayload(task, true),
    };
    if (fetchForm.css_selector.trim()) {
      payload.css_selector = fetchForm.css_selector.trim();
    }
    const { data } = await client.post<ApiResponse<FetchResult>>('/scrapling/fetch', payload, {
      timeout: requestTimeoutMs(),
    });
    fetchResult.value = unwrapApiResponse(data);
    if (fetchResult.value.output === 'html') {
      fetchHtmlViewMode.value = 'pretty';
    }
  } catch (e: any) {
    const msg = e?.message || e?.response?.data?.message || '抓取请求失败';
    fetchError.value = msg;
    toast.error(msg);
  } finally {
    fetching.value = false;
  }
}

async function handleSelect(task?: ScrapeTask) {
  const err = validateBeforeRun(task);
  if (err) {
    selectError.value = err;
    toast.error(err);
    return;
  }
  if (!(await ensureLoginProfileReady(task))) {
    const msg = '登录态探活失败或已失效，请重新登录后再试';
    selectError.value = msg;
    toast.error(msg);
    return;
  }
  const selectors = buildSelectors();
  if (!selectForm.url.trim()) {
    selectError.value = '请输入 URL';
    return;
  }
  if (!Object.keys(selectors).length) {
    selectError.value = '请至少填写一组有效的字段名和 CSS 选择器';
    return;
  }
  selecting.value = true;
  selectError.value = '';
  selectResult.value = null;
  clearSelectFormatState();
  try {
    const { data } = await client.post<ApiResponse<SelectResult>>('/scrapling/select', {
      url: selectForm.url.trim(),
      mode: selectForm.mode,
      selectors,
      multiple: selectForm.multiple,
      headless: selectForm.headless,
      solve_cloudflare: selectForm.solve_cloudflare,
      real_chrome: selectForm.real_chrome,
      network_idle: selectForm.network_idle,
      ...buildAuthPayload(task, false),
    }, { timeout: requestTimeoutMs() });
    selectResult.value = unwrapApiResponse(data);
  } catch (e: any) {
    const msg = e?.message || e?.response?.data?.message || '提取请求失败';
    selectError.value = msg;
    toast.error(msg);
  } finally {
    selecting.value = false;
  }
}

async function handleApiRequest(task?: ScrapeTask) {
  const err = validateBeforeRun(task);
  if (err) {
    apiError.value = err;
    toast.error(err);
    return;
  }
  if (!(await ensureLoginProfileReady(task))) {
    const msg = '登录态探活失败或已失效，请重新登录后再试';
    apiError.value = msg;
    toast.error(msg);
    return;
  }
  if (!apiForm.url.trim()) {
    apiError.value = '请输入接口 URL';
    return;
  }

  let headers: Record<string, unknown> | undefined;
  let params: Record<string, unknown> | undefined;
  try {
    headers = parseOptionalJson(apiForm.headers_json, '请求头') as Record<string, unknown> | undefined;
    params = parseOptionalJson(apiForm.params_json, 'Query 参数') as Record<string, unknown> | undefined;
    if (headers != null && (typeof headers !== 'object' || Array.isArray(headers))) {
      throw new Error('请求头必须是 JSON 对象');
    }
    if (params != null && (typeof params !== 'object' || Array.isArray(params))) {
      throw new Error('Query 参数必须是 JSON 对象');
    }
  } catch (e: any) {
    const msg = e?.message || '请求参数 JSON 无效';
    apiError.value = msg;
    toast.error(msg);
    return;
  }

  const method = apiForm.method;
  const bodyType: ScrapeApiBodyType = method === 'GET' ? 'none' : apiForm.body_type;
  let body: unknown = undefined;
  if (method === 'POST' && bodyType !== 'none') {
    const raw = apiForm.body.trim();
    if (raw) {
      if (bodyType === 'raw') {
        body = apiForm.body;
      } else {
        try {
          body = JSON.parse(raw);
        } catch {
          const msg = bodyType === 'form' ? 'form Body 需为合法 JSON 对象' : 'JSON Body 不是合法 JSON';
          apiError.value = msg;
          toast.error(msg);
          return;
        }
      }
    }
  }

  requestingApi.value = true;
  apiError.value = '';
  apiResult.value = null;
  try {
    const payload: Record<string, unknown> = {
      url: apiForm.url.trim(),
      method,
      body_type: bodyType,
      ...buildAuthPayload(task, true),
    };
    if (headers) payload.headers = headers;
    if (params) payload.params = params;
    if (body !== undefined) payload.body = body;

    const { data } = await client.post<ApiResponse<ApiRequestResult>>('/scrapling/request', payload, {
      timeout: requestTimeoutMs(),
    });
    apiResult.value = unwrapApiResponse(data);
  } catch (e: any) {
    const msg = e?.message || e?.response?.data?.message || '接口请求失败';
    apiError.value = msg;
    toast.error(msg);
  } finally {
    requestingApi.value = false;
  }
}

onMounted(async () => {
  await reloadProfiles();
  await reloadTasks(false);
  await loadModelConfigs();
  loadStatus();
});
</script>

<style scoped>
.scrapling-page { width: 100%; box-sizing: border-box; }

.page-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 12px 16px;
  margin-bottom: 16px;
}
.page-header__main { flex: 1; min-width: 200px; }
.page-header__status {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  align-self: center;
}
.page-header__status--loading {
  font-size: 12px;
  color: var(--text-muted);
  gap: 8px;
}
.page-header__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-self: center;
}
.page-subtitle {
  margin: 4px 0 0;
  font-size: 13px;
  color: var(--text-secondary);
}
.toolbar-badge {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 16px;
  height: 16px;
  padding: 0 4px;
  margin-left: 4px;
  border-radius: var(--radius-full);
  background: var(--accent-soft);
  color: var(--accent);
  font-size: 10px;
  font-weight: 700;
}
.toolbar-badge--warn {
  background: rgba(var(--warning-rgb), 0.15);
  color: var(--warning);
}
.status-chip--muted {
  background: var(--bg-elevated);
  color: var(--text-muted);
}

.context-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  padding: 10px 14px;
  margin-bottom: 16px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  font-size: 13px;
  color: var(--text-secondary);
}
.context-bar__item strong { color: var(--text-primary); font-weight: 600; }
.context-bar__warn {
  margin-left: 6px;
  font-size: 11px;
  color: var(--warning);
  font-weight: 600;
}
.context-bar__hint {
  margin-left: 6px;
  font-size: 12px;
  color: var(--text-muted);
  font-weight: 400;
}
.context-bar__actions {
  margin-left: auto;
  display: flex;
  gap: 6px;
}

.workspace {
  display: flex;
  flex-direction: column;
  gap: 0;
  padding: 16px 18px 18px;
  min-height: calc(100vh - 220px);
}
.workspace__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 14px;
  margin-bottom: 14px;
  border-bottom: 1px solid var(--border-light);
}
.workspace__pane {
  display: grid;
  grid-template-columns: minmax(320px, 1fr) minmax(280px, 1fr);
  gap: 16px;
  align-items: start;
  min-height: 0;
}
.workspace__pane--api {
  grid-template-columns: minmax(360px, 1.05fr) minmax(300px, 0.95fr);
}
.workspace__form {
  min-width: 0;
}
.workspace__result {
  min-width: 0;
  position: sticky;
  top: 16px;
  align-self: start;
  max-height: calc(100vh - 180px);
}
.result-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  min-height: 420px;
  max-height: calc(100vh - 180px);
  border: 1px solid var(--border-light);
  border-radius: var(--radius-md);
  background: var(--bg-elevated);
  overflow: hidden;
}
.result-panel__head {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
  padding: 12px 14px;
  border-bottom: 1px solid var(--border-light);
  background: var(--bg-surface);
  flex-shrink: 0;
}
.result-panel__title {
  margin: 0;
  font-size: 13px;
  font-weight: 700;
  color: var(--text-primary);
}
.result-panel__status {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--text-muted);
}
.result-panel__meta {
  margin-left: auto;
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
}
.result-panel__body {
  flex: 1;
  min-height: 0;
  overflow: auto;
  padding: 12px;
  display: flex;
  flex-direction: column;
}
.result-empty {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  padding: 32px 20px;
  text-align: center;
  border: 1px dashed var(--border-light);
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  min-height: 280px;
}
.result-empty__title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-secondary);
}
.result-empty__desc {
  margin: 0;
  font-size: 12.5px;
  line-height: 1.55;
  color: var(--text-muted);
  max-width: 28ch;
}

.api-panel {
  gap: 16px;
}
.api-request-bar {
  display: flex;
  align-items: stretch;
  gap: 0;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  overflow: hidden;
  background: var(--bg-elevated);
}
.api-request-bar__method {
  flex: 0 0 92px;
  padding: 9px 10px;
  border: none;
  border-right: 1px solid var(--border-light);
  border-radius: 0;
  background: transparent;
  color: var(--text-primary);
  font-size: 13px;
  font-weight: 700;
  outline: none;
  cursor: pointer;
}
.api-request-bar__method--get {
  color: var(--success);
  background: rgba(var(--success-rgb), 0.08);
}
.api-request-bar__method--post {
  color: var(--accent);
  background: rgba(var(--accent-rgb), 0.08);
}
.api-request-bar__method:focus {
  box-shadow: inset 0 0 0 2px var(--accent-soft);
}
.api-request-bar__url {
  flex: 1;
  min-width: 0;
  padding: 9px 13px;
  border: none;
  border-radius: 0;
  background: transparent;
  color: var(--text-primary);
  font-size: 13.5px;
  font-family: var(--font-mono);
  outline: none;
}
.api-request-bar__url:focus {
  box-shadow: inset 0 0 0 2px var(--accent-soft);
}
.api-request-bar__send {
  flex-shrink: 0;
  min-width: 84px;
  border-radius: 0;
  border-left: 1px solid var(--border-light);
}
.workspace__pane--api .workspace__form {
  min-width: 0;
}
.api-sections {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.api-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}
.api-section--body {
  padding: 12px;
}
.api-section__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.api-section__title {
  margin: 0;
  font-size: 12px;
  font-weight: 700;
  color: var(--text-secondary);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.api-section__body-type {
  padding: 5px 10px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 12px;
  outline: none;
}
.api-body-input {
  width: 100%;
  box-sizing: border-box;
  padding: 10px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 13px;
  font-family: var(--font-mono);
  line-height: 1.5;
  resize: vertical;
  outline: none;
  min-height: 120px;
}
.api-body-input:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
}
.api-body-input:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.api-auth-section {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 12px;
  border: 1px dashed var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  position: relative;
  z-index: 2;
}
.api-auth-section .form-group {
  margin: 0;
}
.api-auth-section .auth-bind-row__select {
  padding: 9px 13px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-surface);
  color: var(--text-primary);
  font-size: 13.5px;
  cursor: pointer;
  appearance: auto;
}
.api-auth-section .auth-bind-row__select:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.api-auth-section .auth-bind-row__select:focus {
  border-color: var(--accent);
  box-shadow: 0 0 0 3px var(--accent-soft);
  outline: none;
}
.api-panel__footer {
  margin-top: 2px;
}

@media (max-width: 960px) {
  .workspace__pane,
  .workspace__pane--api {
    grid-template-columns: 1fr;
  }
  .workspace__result {
    position: static;
    max-height: none;
  }
  .result-panel {
    min-height: 300px;
    max-height: min(520px, 60vh);
  }
  .api-sections {
    grid-template-columns: 1fr;
  }
  .api-request-bar {
    flex-wrap: wrap;
    overflow: visible;
  }
  .api-request-bar__method {
    flex: 0 0 auto;
    border-right: none;
    border-bottom: 1px solid var(--border-light);
    border-radius: var(--radius-sm) 0 0 0;
  }
  .api-request-bar__url {
    flex: 1 1 100%;
    order: 2;
    border-top: 1px solid var(--border-light);
    border-radius: 0;
  }
  .api-request-bar__send {
    margin-left: auto;
    order: 3;
    border-left: none;
    border-top: 1px solid var(--border-light);
    width: 100%;
    justify-content: center;
  }
  .workspace__pane--api .workspace__form {
    min-width: 0;
  }
}

.settings-preview {
  margin-left: 6px;
  font-size: 11px;
  font-weight: 500;
  color: var(--text-muted);
}
.form-actions-bar {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  align-items: center;
  gap: 8px;
  padding-top: 4px;
  border-top: 1px solid var(--border-light);
}

.auth-bind-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.auth-bind-row__check {
  flex-shrink: 0;
  white-space: nowrap;
}
.auth-bind-row__select {
  flex: 1;
  min-width: 180px;
}

.drawer-overlay {
  position: fixed;
  inset: 0;
  z-index: 1000;
  background: rgba(0, 0, 0, 0.45);
  backdrop-filter: blur(4px);
  display: flex;
  justify-content: flex-end;
  animation: overlay-in 0.25s ease;
}
.drawer {
  width: min(420px, 100vw);
  max-width: 100%;
  height: 100%;
  display: flex;
  flex-direction: column;
  background: var(--bg-surface);
  border-left: 1px solid var(--border-light);
  box-shadow: var(--shadow-float);
  animation: drawer-in 0.28s cubic-bezier(0.34, 1.2, 0.64, 1);
}
.drawer--wide { width: min(560px, 100vw); }
.drawer__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  padding: 18px 20px;
  border-bottom: 1px solid var(--border-light);
  flex-shrink: 0;
}
.drawer__title {
  margin: 0;
  font-size: 16px;
  font-weight: 700;
  color: var(--text-primary);
}
.drawer__desc {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--text-muted);
  line-height: 1.5;
}
.drawer__close {
  width: 32px;
  height: 32px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: transparent;
  color: var(--text-muted);
  font-size: 20px;
  line-height: 1;
  cursor: pointer;
  flex-shrink: 0;
}
.drawer__close:hover { color: var(--text-primary); border-color: var(--border); }
.drawer__body {
  flex: 1;
  overflow-y: auto;
  padding: 16px 20px 24px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.drawer-section { display: flex; flex-direction: column; gap: 12px; }
.drawer-section__title {
  margin: 0;
  font-size: 12px;
  font-weight: 700;
  color: var(--text-muted);
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.task-save-bar--stack {
  flex-direction: column;
  align-items: stretch;
}
.task-save-bar__row {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}
.task-save-bar__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.task-save-bar__input--narrow { max-width: 160px; }
.task-grid--drawer { grid-template-columns: 1fr; }
.demo-grid--drawer { grid-template-columns: 1fr; }
.checkbox-stack {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
@keyframes drawer-in {
  from { transform: translateX(100%); }
  to { transform: translateX(0); }
}
@keyframes overlay-in {
  from { opacity: 0; }
  to { opacity: 1; }
}

.section { margin-bottom: 28px; }
.section-title {
  font-size: 14px; font-weight: 600; color: var(--text-primary);
  margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid var(--border-light);
}
.section-hint {
  font-size: 12px; font-weight: 400; color: var(--text-muted); margin-left: 8px;
}
.demo-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(280px, 1fr));
  gap: 12px;
}
.demo-card {
  padding: 16px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  display: flex;
  flex-direction: column;
  gap: 8px;
  transition: border-color 0.2s, box-shadow 0.2s;
}
.demo-card:hover { border-color: var(--accent); }
.demo-card--active {
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent);
  background: var(--accent-soft);
}
.demo-card__head { display: flex; gap: 8px; flex-wrap: wrap; }
.demo-card__tag, .demo-card__mode {
  font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: var(--radius-full);
  letter-spacing: 0.02em;
}
.demo-card__tag { background: var(--accent-soft); color: var(--accent); }
.demo-card__mode { background: var(--bg-elevated); color: var(--text-muted); }
.demo-card__title { margin: 0; font-size: 14px; font-weight: 600; color: var(--text-primary); }
.demo-card__desc { margin: 0; font-size: 12.5px; line-height: 1.55; color: var(--text-secondary); flex: 1; }
.demo-card__url {
  display: block;
  font-size: 11px;
  color: var(--text-muted);
  font-family: var(--font-mono);
  word-break: break-all;
  padding: 6px 8px;
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
}
.demo-card__auth {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px;
  border-radius: var(--radius-sm);
  background: rgba(var(--accent-rgb), 0.06);
  border: 1px solid rgba(var(--accent-rgb), 0.18);
}
.demo-card__auth-badge {
  align-self: flex-start;
  font-size: 10px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: var(--radius-full);
  background: rgba(var(--success-rgb), 0.15);
  color: var(--success);
}
.demo-card__auth-badge--active {
  background: rgba(var(--warning-rgb), 0.15);
  color: var(--warning);
}
.demo-card__auth-badge--warn {
  background: rgba(var(--warning-rgb), 0.15);
  color: var(--warning);
}
.auth-status-pill {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 3px 10px;
  border-radius: var(--radius-full);
  background: var(--bg-elevated);
  color: var(--text-muted);
  font-size: 11px;
  font-weight: 600;
}
.auth-status-pill--valid {
  background: rgba(var(--success-rgb), 0.15);
  color: var(--success);
}
.auth-status-pill--expired {
  background: rgba(var(--danger-rgb, 220, 38, 38), 0.15);
  color: var(--danger, #dc2626);
}
.auth-status-pill--stale {
  background: rgba(var(--warning-rgb), 0.15);
  color: var(--warning);
}
.auth-status-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: var(--text-muted);
  flex: 0 0 auto;
}
.auth-status-dot--valid { background: var(--success); }
.auth-status-dot--expired { background: var(--danger, #dc2626); }
.auth-status-dot--stale { background: var(--warning); }
.demo-card__auth-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.demo-card__actions { display: flex; justify-content: flex-end; gap: 8px; margin-top: 4px; flex-wrap: wrap; }

.xhs-demo {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.xhs-demo--tab {
  margin-top: 4px;
}
.xhs-demo__head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.xhs-demo__title { margin: 0; font-size: 15px; font-weight: 600; color: var(--text-primary); }
.xhs-demo__desc { margin: 4px 0 0; font-size: 12.5px; line-height: 1.55; color: var(--text-secondary); }
.xhs-demo__form { display: flex; flex-direction: column; gap: 10px; }
.xhs-demo__actions { display: flex; gap: 8px; flex-wrap: wrap; }
.xhs-demo__meta { margin: 0; font-size: 12px; color: var(--text-muted); }
.xhs-demo__results { display: flex; flex-direction: column; gap: 8px; }
.xhs-note-list { display: flex; flex-direction: column; gap: 8px; max-height: 220px; overflow: auto; }
.xhs-note-list--tab { max-height: 280px; }
.xhs-note-card {
  text-align: left;
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 10px 12px;
  background: var(--bg-elevated);
  cursor: pointer;
}
.xhs-note-card:hover, .xhs-note-card--active { border-color: var(--accent); }
.xhs-note-card__title { font-size: 13px; font-weight: 600; color: var(--text-primary); margin-bottom: 4px; }
.xhs-note-card__meta { display: flex; gap: 10px; font-size: 11.5px; color: var(--text-muted); flex-wrap: wrap; }
.xhs-demo__detail {
  border: 1px solid var(--border-subtle);
  border-radius: 10px;
  padding: 12px;
  background: var(--bg-surface);
}
.xhs-demo__detail-title { margin: 0 0 8px; font-size: 14px; }
.xhs-demo__detail-desc {
  margin: 0 0 8px;
  font-size: 12.5px;
  line-height: 1.6;
  color: var(--text-secondary);
  white-space: pre-wrap;
  max-height: 120px;
  overflow: auto;
}
.xhs-demo__detail-meta { display: flex; gap: 10px; flex-wrap: wrap; font-size: 11.5px; color: var(--text-muted); margin-bottom: 10px; }
.xhs-demo__loading { font-size: 12px; color: var(--text-muted); display: flex; align-items: center; gap: 6px; }
.xhs-comment-list { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; max-height: 200px; overflow: auto; }
.xhs-comment-list--tab { max-height: 320px; }
.xhs-comment-item { border-top: 1px solid var(--border-subtle); padding-top: 8px; }
.xhs-comment-item__head { display: flex; gap: 8px; font-size: 11.5px; color: var(--text-muted); margin-bottom: 4px; flex-wrap: wrap; }
.xhs-comment-item__content { margin: 0; font-size: 12.5px; line-height: 1.5; color: var(--text-secondary); white-space: pre-wrap; }
.btn-link {
  border: none;
  background: none;
  color: var(--accent);
  cursor: pointer;
  padding: 0;
  font-size: inherit;
  text-decoration: underline;
}

.task-save-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 12px;
}
.task-save-bar__input {
  flex: 1;
  min-width: 220px;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 13px;
}
.task-save-bar__select {
  min-width: 180px;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 13px;
}
.import-label {
  cursor: pointer;
  display: inline-flex;
  align-items: center;
}
.import-label input[type='file'] {
  display: none;
}
.task-auth-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 14px;
  margin-bottom: 12px;
  border-radius: var(--radius-md);
  background: rgba(var(--accent-rgb), 0.06);
  border: 1px solid rgba(var(--accent-rgb), 0.18);
}
.task-auth-panel__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.task-auth-panel__title {
  font-size: 13px;
  font-weight: 600;
  color: var(--text-primary);
}
.task-auth-panel__url label {
  display: block;
  font-size: 12px;
  color: var(--text-secondary);
  margin-bottom: 4px;
}
.task-auth-panel__url input {
  width: 100%;
  box-sizing: border-box;
  padding: 8px 12px;
  border: 1px solid var(--border-light);
  border-radius: var(--radius-sm);
  background: var(--bg-elevated);
  color: var(--text-primary);
  font-size: 13px;
}
.task-auth-panel__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.drawer-section__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.drawer-section__head .drawer-section__title {
  margin-bottom: 0;
}
.task-empty {
  padding: 16px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px dashed var(--border-light);
  color: var(--text-secondary);
  font-size: 13px;
  line-height: 1.6;
}
.task-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(300px, 1fr));
  gap: 12px;
}
.task-card {
  padding: 16px;
  border-radius: var(--radius-md);
  background: var(--bg-surface);
  border: 1px solid var(--border-light);
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.task-card--auth-valid {
  border-color: rgba(var(--success-rgb), 0.45);
}
.task-card--auth-expired {
  border-color: rgba(var(--danger-rgb, 220, 38, 38), 0.45);
}
.task-card--active {
  border-color: var(--accent);
  box-shadow: 0 0 0 1px var(--accent);
  background: var(--accent-soft);
}
.task-card__head { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.task-card__title { margin: 0; font-size: 14px; font-weight: 600; color: var(--text-primary); }
.task-card__meta { margin: 0; font-size: 11px; color: var(--text-muted); }
.task-card__meta--auth { color: var(--accent, #2563eb); }
.field-hint--auth { color: var(--accent, #2563eb); font-weight: 500; }
.field-hint--warn { color: var(--warning, #d97706); }
.auth-bind-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.auth-profile-panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 10px;
}
.auth-profile-panel__actions {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.auth-profile-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 14px;
  border-radius: var(--radius-md);
  border: 1px solid rgba(var(--accent-rgb), 0.18);
  background: rgba(var(--accent-rgb), 0.06);
}
.auth-profile-card--empty {
  border-style: dashed;
  background: var(--bg-elevated);
}
.auth-profile-card__head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 10px;
  flex-wrap: wrap;
}
.auth-profile-card__label {
  margin: 0 0 4px;
  font-size: 11px;
  color: var(--text-muted);
}
.auth-profile-card__title {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
  color: var(--text-primary);
}
.auth-profile-card__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  font-size: 12px;
  color: var(--text-secondary);
}
.auth-bind-picker {
  position: relative;
}
.auth-bind-picker summary {
  list-style: none;
}
.auth-bind-picker summary::-webkit-details-marker {
  display: none;
}
.auth-bind-picker__body {
  margin-top: 8px;
  min-width: 240px;
}
.auth-bind-row__select {
  width: 100%;
  min-width: 220px;
}

.page-title {
  font-size: 22px; font-weight: 700; margin: 0 0 4px;
  background: linear-gradient(120deg, var(--text-primary) 30%, var(--accent));
  -webkit-background-clip: text; background-clip: text;
  -webkit-text-fill-color: transparent;
}

.status-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(160px, 1fr)); gap: 10px; }
.status-banner {
  grid-column: 1 / -1;
  padding: 12px 14px;
  border-radius: var(--radius-md);
  background: rgba(var(--warning-rgb), 0.12);
  border: 1px solid rgba(var(--warning-rgb), 0.35);
  color: var(--warning);
  font-size: 13px;
  line-height: 1.55;
}
.status-card {
  padding: 14px 16px; border-radius: var(--radius-md);
  background: var(--bg-surface); border: 1px solid var(--border-light);
  display: flex; flex-direction: column; gap: 8px;
}
.status-card__label { font-size: 12px; color: var(--text-muted); }
.status-card__value { font-size: 13px; font-weight: 600; color: var(--text-primary); word-break: break-all; }
.status-chip {
  display: inline-flex; align-self: flex-start;
  font-size: 11px; font-weight: 700; padding: 3px 10px; border-radius: var(--radius-full);
}
.status-chip--ok { background: rgba(var(--success-rgb), 0.15); color: var(--success); }
.status-chip--warn { background: rgba(var(--warning-rgb), 0.15); color: var(--warning); }

.tab-bar { display: flex; gap: 6px; margin-bottom: 0; flex-wrap: wrap; }
.workspace__head .tab-bar { margin-bottom: 0; }
.tab-btn {
  padding: 7px 16px; border: 1px solid transparent; border-radius: var(--radius-sm);
  background: transparent; color: var(--text-secondary); font-size: 13px; font-weight: 600; cursor: pointer;
  transition: background 0.15s, color 0.15s, border-color 0.15s;
}
.tab-btn:hover { background: var(--bg-elevated); color: var(--text-primary); }
.tab-btn--active { background: var(--accent-soft); border-color: rgba(var(--accent-rgb), 0.25); color: var(--accent); }

.form-panel {
  display: flex; flex-direction: column; gap: 14px;
  padding: 18px; border-radius: var(--radius-md);
  background: var(--bg-surface); border: 1px solid var(--border-light);
}
.form-group { display: flex; flex-direction: column; gap: 6px; }
.form-group label { font-size: 12.5px; color: var(--text-secondary); font-weight: 500; }
.form-group input, .form-group select {
  width: 100%;
  box-sizing: border-box;
  padding: 9px 13px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 13.5px; outline: none;
}
.form-group input:focus, .form-group select:focus {
  border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft);
}
.form-group textarea {
  padding: 9px 13px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 13px;
  font-family: var(--font-mono); line-height: 1.5; resize: vertical; outline: none;
}
.form-group textarea:focus {
  border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft);
}
.field-hint {
  margin: 4px 0 0; font-size: 12px; line-height: 1.5; color: var(--text-muted);
}
.advanced-panel {
  border: 1px dashed var(--border-light);
  border-radius: var(--radius-sm);
  padding: 0 12px;
  background: var(--bg-elevated);
}
.advanced-panel summary {
  cursor: pointer;
  font-size: 13px;
  font-weight: 600;
  color: var(--text-secondary);
  padding: 10px 0;
  list-style: none;
}
.advanced-panel summary::-webkit-details-marker { display: none; }
.advanced-panel__body {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding-bottom: 12px;
}
.form-row { display: flex; gap: 14px; flex-wrap: wrap; align-items: flex-end; }
.form-row .form-group { flex: 1; min-width: 180px; }
.req { color: var(--error); }
.checkbox-label {
  display: inline-flex; align-items: center; gap: 6px;
  font-size: 13px; color: var(--text-secondary); cursor: pointer;
}
.form-actions-inline { display: flex; justify-content: flex-end; }

.selector-list { display: flex; flex-direction: column; gap: 8px; }
.selector-list__head {
  display: grid; grid-template-columns: 1fr 2fr 32px; gap: 8px;
  font-size: 11px; font-weight: 600; color: var(--text-muted); text-transform: uppercase;
}
.selector-row { display: grid; grid-template-columns: 1fr 2fr 32px; gap: 8px; align-items: center; }
.selector-row input {
  padding: 8px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 13px;
}
.btn-icon {
  width: 32px; height: 32px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: transparent; color: var(--text-muted); cursor: pointer; font-size: 18px; line-height: 1;
}
.btn-icon:hover { color: var(--error); border-color: var(--error); }

.fetch-result, .select-result { margin-top: 14px; }
.fetch-result--panel {
  margin-top: 0;
  flex: 1;
  display: flex;
  flex-direction: column;
  min-height: 0;
}
.fetch-result--panel .fetch-result__meta { flex-shrink: 0; }
.fetch-result__meta { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }
.meta-tag {
  font-size: 11px; font-weight: 600; padding: 3px 10px; border-radius: var(--radius-sm);
  background: var(--accent-soft); color: var(--accent);
}
.meta-tag--ok { background: rgba(var(--success-rgb), 0.15); color: var(--success); }
.meta-tag--warn { background: rgba(var(--warning-rgb), 0.15); color: var(--warning); }
.meta-tag--ai { background: rgba(var(--accent-rgb, 99, 102, 241), 0.12); color: var(--accent); }

.result-toolbar {
  display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
  gap: 10px; margin-bottom: 10px;
}
.result-toolbar__tabs { display: flex; gap: 4px; }
.result-tab {
  padding: 5px 12px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: transparent; color: var(--text-muted); font-size: 12px; cursor: pointer;
}
.result-tab--active {
  background: var(--accent-soft); border-color: var(--accent); color: var(--accent); font-weight: 600;
}
.result-tab--disabled, .result-tab:disabled { opacity: 0.45; cursor: not-allowed; }
.result-toolbar__actions { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }

.fetch-result__content {
  margin: 0; padding: 14px 16px; border-radius: var(--radius-md);
  background: var(--bg-elevated); border: 1px solid var(--border-light);
  font-family: var(--font-mono); font-size: 12.5px; line-height: 1.65;
  white-space: pre-wrap; word-break: break-word; max-height: 480px; overflow: auto;
}
.fetch-result__content--fill {
  flex: 1;
  max-height: none;
  min-height: 180px;
  background: var(--bg-surface);
}
.fetch-result__preview {
  width: 100%; min-height: 360px; max-height: 480px;
  border: 1px solid var(--border-light); border-radius: var(--radius-md);
  background: #fff;
}

.result-box {
  margin-top: 12px; padding: 12px 16px; border-radius: var(--radius-md); font-size: 13px;
}
.result-error {
  background: rgba(var(--error-rgb), 0.08); border: 1px solid rgba(var(--error-rgb), 0.25); color: var(--error);
}
.state-box--error {
  padding: 16px; border-radius: var(--radius-md);
  background: rgba(var(--error-rgb), 0.08); color: var(--error); font-size: 13px;
}
.skeleton-card { min-height: 72px; }
.skeleton--line { display: block; height: 14px; width: 70%; border-radius: 4px; }

.btn-primary, .btn-ghost, .btn-sm { /* 复用 MemoryView 按钮风格 */ }
.btn-primary {
  padding: 9px 22px; border: none; border-radius: var(--radius-sm);
  background: var(--accent); color: #fff; font-size: 13.5px; font-weight: 600; cursor: pointer;
  display: inline-flex; align-items: center; gap: 6px;
}
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-ghost {
  padding: 7px 16px; border: 1px solid var(--border); border-radius: var(--radius-sm);
  background: transparent; color: var(--text-secondary); font-size: 13px; cursor: pointer;
}
.btn-sm { padding: 5px 12px; font-size: 12px; }
.spinner { display: inline-block; width: 14px; height: 14px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; }
@keyframes spin { to { transform: rotate(360deg); } }

.auth-bind-row__select--full {
  width: 100%;
  min-width: 0;
  margin-top: 8px;
}
.drawer--wizard {
  width: min(520px, 96vw);
}
.wizard-steps {
  display: flex;
  gap: 8px;
  list-style: none;
  margin: 0 0 16px;
  padding: 0;
}
.wizard-steps li {
  flex: 1;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
  padding: 8px 6px;
  border-radius: var(--radius-full);
  border: 1px solid var(--border-light);
  color: var(--text-muted);
  background: var(--bg-elevated);
}
.wizard-steps__item--active {
  color: var(--accent) !important;
  border-color: var(--accent) !important;
  background: var(--accent-soft) !important;
}
.wizard-steps__item--done {
  color: var(--success) !important;
  border-color: rgba(var(--success-rgb), 0.45) !important;
}
.wizard-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.wizard-summary {
  padding: 12px 14px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-light);
  background: var(--bg-elevated);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.wizard-summary p {
  margin: 0;
  font-size: 13px;
  color: var(--text-secondary);
  word-break: break-all;
}
.wizard-actions {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  flex-wrap: wrap;
  margin-top: 8px;
}
.wizard-actions--stack {
  flex-direction: column;
  align-items: stretch;
}
</style>
