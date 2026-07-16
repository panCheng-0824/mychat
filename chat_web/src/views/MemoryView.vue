<template>
  <div class="memory-page page-shell">
    <header class="page-header">
      <div>
        <h1 class="page-title">Memory 记忆管理</h1>
        <p>管理长期记忆租户、测试内容入库与检索</p>
      </div>
      <button class="btn-primary" @click="openCreateTenant">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/></svg>
        新建租户
      </button>
    </header>

    <!-- ============ 租户列表 ============ -->
    <section class="section">
      <h2 class="section-title">租户配置</h2>
      <div v-if="loadingTenants" class="tenant-list">
        <div v-for="n in 3" :key="n" class="tenant-skeleton">
          <span class="skeleton skeleton--avatar" />
          <span class="skeleton skeleton--line" />
        </div>
      </div>
      <div v-else-if="!tenants.length" class="state-box state-box--empty">
        <span class="state-box__icon">
          <svg width="32" height="32" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M8 4v5"/></svg>
        </span>
        <p class="state-box__desc">暂无租户，创建一个开始使用</p>
        <button class="btn-ghost btn-sm" @click="openCreateTenant">+ 新建租户</button>
      </div>
      <div v-else class="tenant-list">
        <div v-for="t in tenants" :key="t.tenantId" class="tenant-card spotlight-card card-stagger"
             :class="{ 'tenant-card--selected': selectedTenant === t.tenantId }"
             @click="selectTenant(t.tenantId)"
             @mousemove="onSpotlight" @mouseleave="onSpotlightLeave">
          <div class="tenant-card__main">
            <span class="tenant-card__name">{{ t.tenantName || t.tenantId }}</span>
            <span class="tenant-card__id">{{ t.tenantId }}</span>
            <span class="tenant-card__status" :class="'status--' + t.status">{{ t.status }}</span>
          </div>
          <span v-if="selectedTenant === t.tenantId" class="tenant-card__selected-tag">已选中</span>
          <div class="tenant-card__actions" @click.stop>
            <button class="btn-ghost btn-sm" @click="openEditTenant(t)">编辑配置</button>
            <button class="btn-ghost btn-sm btn-ghost--danger" @click="confirmDeleteTenant(t)">删除</button>
          </div>
        </div>
      </div>
    </section>

    <!-- 未选租户引导 -->
    <div v-if="!loadingTenants && tenants.length && !selectedTenant" class="select-hint">
      <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18l6-6-6-6"/></svg>
      选择上方任一租户，开始内容入库与记忆检索测试
    </div>

    <!-- ============ 选中租户后：Ingest + Search ============ -->
    <template v-if="selectedTenant">
      <section class="section">
        <h2 class="section-title">内容入库
          <span class="tooltip" title="将会话文本写入长期记忆，自动提取摘要、锚点、人物画像、项目知识、关联事实">ℹ</span>
        </h2>
        <div class="ingest-panel">
          <textarea v-model="ingestContent" class="ingest-input" rows="10"
            placeholder="粘贴对话内容…&#10;&#10;格式示例：&#10;[第1轮] 用户：PostgreSQL 查询优化有哪些方法？&#10;[第1轮] AI助手：可以从索引优化、查询计划分析入手…" />
          <div class="ingest-actions">
            <label class="ingest-session">
              会话 ID: <input v-model="ingestSessionId" placeholder="web-test" style="width:120px" />
            </label>
            <button class="btn-primary" :disabled="ingesting" @click="handleIngest">
              <span v-if="ingesting" class="spinner spinner--sm" />
              {{ ingesting ? '入库中…' : '提交入库' }}
            </button>
          </div>
          <!-- 错误态 -->
          <div v-if="ingestResult && ingestView.error" class="result-box result-error">
            <pre>{{ ingestView.error }}</pre>
          </div>
          <!-- 结构化成功态 -->
          <div v-else-if="ingestResult && ingestView.structured" class="ingest-result">
            <div class="ingest-result__head">
              <span class="status-chip" :class="'status-chip--' + ingestView.status">{{ ingestView.statusLabel }}</span>
              <span v-if="ingestView.ingestId" class="ingest-result__id">{{ ingestView.ingestId }}</span>
            </div>
            <p v-if="ingestView.summary" class="ingest-result__summary">{{ ingestView.summary }}</p>
            <div v-if="ingestView.anchors.length" class="anchor-chips">
              <span v-for="(a, i) in ingestView.anchors" :key="i" class="anchor-chip">{{ a }}</span>
            </div>
            <div class="count-badges">
              <span class="count-badge count-badge--new">新增 {{ ingestView.created }}</span>
              <span class="count-badge count-badge--upd">更新 {{ ingestView.updated }}</span>
              <span class="count-badge count-badge--exp">过期 {{ ingestView.expired }}</span>
            </div>
            <details class="raw-json">
              <summary>原始 JSON</summary>
              <pre>{{ ingestResult }}</pre>
            </details>
          </div>
          <!-- 兜底：非结构化文本/对象 -->
          <div v-else-if="ingestResult" class="result-box result-ok">
            <pre>{{ ingestResult }}</pre>
          </div>
        </div>
      </section>

      <section class="section">
        <h2 class="section-title">记忆检索
          <span class="tooltip" title="双引擎（LightRAG 语义图谱 + GrepRAG 关键词倒排）并行检索后 LLM 精排">ℹ</span>
        </h2>
        <div class="search-panel">
          <div class="search-bar">
            <input v-model="searchQuery" class="search-input" placeholder="输入查询关键词…" @keyup.enter="handleSearch" />
            <button class="btn-primary" :disabled="searching" @click="handleSearch">
              <span v-if="searching" class="spinner spinner--sm" />
              {{ searching ? '搜索中…' : '搜索' }}
            </button>
          </div>
          <div class="search-params">
            <label>Top-K: <input v-model.number="searchTopK" type="number" min="1" max="20" style="width:50px" /></label>
            <label>最低分: <input v-model.number="searchThreshold" type="number" min="0" max="10" step="0.5" style="width:50px" /></label>
          </div>
          <div v-if="searchResults !== null" class="search-results">
            <p v-if="searchResults.total_candidates != null" class="result-meta">
              候选 {{ searchResults.total_candidates }} 条，返回 {{ (searchResults.results || []).length }} 条
              <span v-if="searchResults.degradation && searchResults.degradation !== 'none'" class="degradation-badge">降级: {{ searchResults.degradation }}</span>
            </p>
            <div v-if="!searchResults.results?.length" class="state-box">无匹配结果</div>
            <div v-for="r in searchResults.results" :key="r.memory_id" class="search-result-card">
              <div class="result-head">
                <span class="result-type" :class="'mem-type--' + r.type">{{ r.type || '?' }}</span>
                <span class="result-title">{{ r.title }}</span>
                <span class="result-source" v-if="r.source">来源: {{ r.source }}</span>
                <span class="result-score">相关度: {{ r.total ?? r.score ?? '?' }}</span>
              </div>
              <p class="result-summary">{{ r.summary }}</p>
              <div class="result-meta-row">
                <span>引用 {{ r.citation_count ?? 0 }} 次</span>
                <span v-if="r.created_at">创建于 {{ r.created_at }}</span>
              </div>
            </div>
          </div>
        </div>
      </section>
    </template>

    <!-- ============ 租户创建弹窗 ============ -->
    <Teleport to="body">
      <div v-if="showTenantForm" class="modal-overlay" data-lenis-prevent @click.self="closeTenantForm">
        <div class="modal form-modal form-modal--wide">
          <h2>{{ isEditingTenant ? '编辑记忆租户' : '新建记忆租户' }}</h2>
          <div v-if="loadingTenantDetail" class="form-loading">
            <span class="spinner" /> 加载配置中…
          </div>
          <template v-else>

          <!-- 基本信息 -->
          <fieldset class="form-fieldset">
            <legend>基本信息</legend>
            <div class="form-row">
              <div class="form-group">
                <label>租户 ID <span class="req">*</span>
                  <span class="tooltip" title="唯一标识，对应群聊的 group_id，不可重复">ℹ</span>
                </label>
                <input v-model="tenantForm.tenant_id" placeholder="如 group-abc"
                       :disabled="isEditingTenant"
                       :class="{ 'input-error shake': tenantIdError }"
                       @input="tenantIdError = false" />
                <span v-if="tenantIdError" class="field-error">请输入租户 ID</span>
              </div>
              <div class="form-group">
                <label>租户名称
                  <span class="tooltip" title="便于识别的显示名称">ℹ</span>
                </label>
                <input v-model="tenantForm.tenant_name" placeholder="如：代码助手群" />
              </div>
            </div>
          </fieldset>

          <!-- LLM 任务模型分配 -->
          <fieldset class="form-fieldset">
            <legend>LLM 任务模型
              <span class="tooltip" title="每项 Memory 任务选取一个已配置的模型。模型在「模型配置」页面统一管理">ℹ</span>
            </legend>
            <p class="form-hint">从「模型配置」中选取 text 类型的模型分配给各任务</p>
            <div class="form-row">
              <div class="form-group">
                <label>Summarize 摘要提取
                  <span class="tooltip" title="从对话提取摘要和资产变更，轻模型即可，推荐 Haiku">ℹ</span>
                </label>
                <select v-model="tenantForm.tasks.summarize">
                  <option :value="null">-- 未选择 --</option>
                  <option v-for="m in textModels" :key="m.id" :value="m.id">{{ m.name }}（{{ m.model }}）</option>
                </select>
              </div>
              <div class="form-group">
                <label>Merge Judge 合并判断
                  <span class="tooltip" title="判断新旧记忆关系，需强推理，推荐 Sonnet">ℹ</span>
                </label>
                <select v-model="tenantForm.tasks.merge_judge">
                  <option :value="null">-- 未选择 --</option>
                  <option v-for="m in textModels" :key="m.id" :value="m.id">{{ m.name }}（{{ m.model }}）</option>
                </select>
              </div>
            </div>
            <div class="form-row">
              <div class="form-group">
                <label>Rerank 精排打分
                  <span class="tooltip" title="搜索结果打分排序，推荐 Sonnet">ℹ</span>
                </label>
                <select v-model="tenantForm.tasks.rerank">
                  <option :value="null">-- 未选择 --</option>
                  <option v-for="m in textModels" :key="m.id" :value="m.id">{{ m.name }}（{{ m.model }}）</option>
                </select>
              </div>
              <div class="form-group">
                <label>Inject Select 注入选择
                  <span class="tooltip" title="在 Token 预算内选取最相关记忆，轻模型即可">ℹ</span>
                </label>
                <select v-model="tenantForm.tasks.inject_select">
                  <option :value="null">-- 未选择 --</option>
                  <option v-for="m in textModels" :key="m.id" :value="m.id">{{ m.name }}（{{ m.model }}）</option>
                </select>
              </div>
            </div>
            <div class="form-row">
              <div class="form-group">
                <label>Expiry Review 过期审查
                  <span class="tooltip" title="定时审查过期记忆，轻模型即可">ℹ</span>
                </label>
                <select v-model="tenantForm.tasks.expiry_review">
                  <option :value="null">-- 未选择 --</option>
                  <option v-for="m in textModels" :key="m.id" :value="m.id">{{ m.name }}（{{ m.model }}）</option>
                </select>
              </div>
              <div class="form-group">
                <label>Embedding 模型
                  <span class="tooltip" title="文本向量化，用于语义搜索。需选 embedding 类型的模型">ℹ</span>
                </label>
                <select v-model="tenantForm.tasks.embedding">
                  <option :value="null">-- 未选择（使用默认） --</option>
                  <option v-for="m in embeddingModels" :key="m.id" :value="m.id">{{ m.name }}（{{ m.model }}）</option>
                </select>
              </div>
            </div>
          </fieldset>

          <!-- 存储连接 -->
          <fieldset class="form-fieldset">
            <legend>存储连接
              <span class="tooltip" title="Memory 需要四层存储：Neo4j（图）、Milvus（向量）、Redis（缓存）、SQLite（倒排索引）">ℹ</span>
            </legend>
            <div class="form-row">
              <div class="form-group">
                <label>Neo4j URI
                  <span class="tooltip" title="图数据库地址，用于 LightRAG 实体关系图谱存储">ℹ</span>
                </label>
                <input v-model="tenantForm.storage.neo4j_uri" placeholder="bolt://localhost:7687" />
              </div>
              <div class="form-group">
                <label>Neo4j 用户
                  <span class="tooltip" title="Neo4j 认证用户名，默认 neo4j">ℹ</span>
                </label>
                <input v-model="tenantForm.storage.neo4j_user" placeholder="neo4j" />
              </div>
            </div>
            <div class="form-row">
              <div class="form-group">
                <label>Neo4j 密码
                  <span class="tooltip" title="Neo4j 认证密码，留空则从环境变量 NEO4J_PASSWORD 读取">ℹ</span>
                </label>
                <input v-model="tenantForm.storage.neo4j_password" type="password" placeholder="留空则用环境变量" />
              </div>
              <div class="form-group">
                <label>Milvus 地址
                  <span class="tooltip" title="向量数据库，用于语义搜索。格式 host:port。设为空则禁用向量检索，降级为纯 GrepRAG">ℹ</span>
                </label>
                <div class="form-row" style="gap:6px">
                  <input v-model="tenantForm.storage.milvus_host" placeholder="localhost" style="flex:1" />
                  <input v-model="tenantForm.storage.milvus_port" placeholder="19530" style="width:70px" />
                </div>
              </div>
            </div>
          </fieldset>

          <!-- Ingest 策略 -->
          <fieldset class="form-fieldset">
            <legend>Ingest 入库策略
              <span class="tooltip" title="控制滑动窗口溢出触发条件和合并行为">ℹ</span>
            </legend>
            <div class="form-row">
              <div class="form-group">
                <label>Token 上限
                  <span class="tooltip" title="单窗口内的最大 Token 数，超出后自动将旧轮次写入记忆">ℹ</span>
                </label>
                <input v-model.number="tenantForm.ingest.max_tokens" type="number" min="1000" />
              </div>
              <div class="form-group">
                <label>轮次上限
                  <span class="tooltip" title="单窗口内的最大对话轮数，超出后自动 ingest">ℹ</span>
                </label>
                <input v-model.number="tenantForm.ingest.max_rounds" type="number" min="3" />
              </div>
            </div>
            <div class="form-row">
              <div class="form-group">
                <label>保留衔接轮数
                  <span class="tooltip" title="窗口溢出时保留最后 N 轮不做 ingest，保持上下文连贯">ℹ</span>
                </label>
                <input v-model.number="tenantForm.ingest.overlap" type="number" min="0" max="5" />
              </div>
              <div class="form-group">
                <label>候选截断数
                  <span class="tooltip" title="merge_judge 阶段最多取多少条已有记忆送入 LLM 判断，防止上下文溢出">ℹ</span>
                </label>
                <input v-model.number="tenantForm.ingest.merge_candidate_limit" type="number" min="5" max="50" />
              </div>
            </div>
            <div class="form-row">
              <div class="form-group">
                <label>合并模式
                  <span class="tooltip" title="default=两步调用(摘要+判断)；combined=小租户优化模式，合并为一次 LLM 调用">ℹ</span>
                </label>
                <select v-model="tenantForm.ingest.merge_mode">
                  <option value="default">default — 分步调用</option>
                  <option value="combined">combined — 合并调用（小租户推荐）</option>
                </select>
              </div>
              <div class="form-group" style="display:flex;align-items:flex-end;padding-bottom:4px">
                <label class="checkbox-label">
                  <input type="checkbox" v-model="tenantForm.ingest.auto_ingest" />
                  自动入库
                  <span class="tooltip" title="开启后 chat_agent 会在窗口溢出时自动触发 ingest，关闭则仅手动">ℹ</span>
                </label>
              </div>
            </div>
          </fieldset>

          <!-- Search & Rerank -->
          <fieldset class="form-fieldset">
            <legend>Search & Rerank
              <span class="tooltip" title="控制双引擎检索召回量和 LLM 精排参数">ℹ</span>
            </legend>
            <div class="form-row">
              <div class="form-group">
                <label>双引擎召回数
                  <span class="tooltip" title="LightRAG 和 GrepRAG 各自返回的候选记忆数量">ℹ</span>
                </label>
                <input v-model.number="tenantForm.search.recall_count" type="number" min="5" max="100" />
              </div>
              <div class="form-group">
                <label>精排返回数 (Top-K)
                  <span class="tooltip" title="Rerank 精排后最终返回给调用方的记忆数量">ℹ</span>
                </label>
                <input v-model.number="tenantForm.rerank.top_k" type="number" min="1" max="20" />
              </div>
              <div class="form-group">
                <label>最低分阈值
                  <span class="tooltip" title="Rerank 总分低于此值的记忆将被丢弃，范围 0-10">ℹ</span>
                </label>
                <input v-model.number="tenantForm.rerank.score_threshold" type="number" min="0" max="10" step="0.5" />
              </div>
            </div>
            <p class="form-section-label">精排权重分配（总和建议为 1.0）</p>
            <div class="form-row">
              <div class="form-group">
                <label>相关性
                  <span class="tooltip" title="内容与查询相关性的权重">ℹ</span>
                </label>
                <input v-model.number="tenantForm.rerank.weights.relevance" type="number" min="0" max="1" step="0.1" />
              </div>
              <div class="form-group">
                <label>时效性
                  <span class="tooltip" title="信息新鲜度的权重，越新的记忆得分越高">ℹ</span>
                </label>
                <input v-model.number="tenantForm.rerank.weights.freshness" type="number" min="0" max="1" step="0.1" />
              </div>
              <div class="form-group">
                <label>权威性
                  <span class="tooltip" title="信息来源权威性的权重，引用次数越多越权威">ℹ</span>
                </label>
                <input v-model.number="tenantForm.rerank.weights.authority" type="number" min="0" max="1" step="0.1" />
              </div>
            </div>
          </fieldset>

          <!-- 过期策略 -->
          <fieldset class="form-fieldset">
            <legend>过期策略
              <span class="tooltip" title="控制记忆的生命周期：何时过期、高重要性保护、清理频率">ℹ</span>
            </legend>
            <div class="form-row">
              <div class="form-group">
                <label>默认过期天数
                  <span class="tooltip" title="记忆创建后的默认存活天数，到期后进入过期审查">ℹ</span>
                </label>
                <input v-model.number="tenantForm.expiry.default_ttl_days" type="number" min="7" />
              </div>
              <div class="form-group">
                <label>高重要性阈值
                  <span class="tooltip" title="importance 超过此值的记忆即使过期也保留（仅降权不删除）">ℹ</span>
                </label>
                <input v-model.number="tenantForm.expiry.min_importance_to_keep" type="number" min="0" max="1" step="0.1" />
              </div>
            </div>
            <div class="form-row">
              <div class="form-group">
                <label>引用衰减天数
                  <span class="tooltip" title="超过此天数未被引用的记忆，重要性会逐步衰减">ℹ</span>
                </label>
                <input v-model.number="tenantForm.expiry.citation_decay_days" type="number" min="7" />
              </div>
              <div class="form-group">
                <label>清理间隔（小时）
                  <span class="tooltip" title="后台定时清理任务的执行频率">ℹ</span>
                </label>
                <input v-model.number="tenantForm.expiry.cleanup_interval_hours" type="number" min="1" max="168" />
              </div>
            </div>
          </fieldset>

          <!-- 注入 & GrepRAG -->
          <fieldset class="form-fieldset">
            <legend>注入 & 引擎
              <span class="tooltip" title="会话启动时的记忆注入预算，以及 GrepRAG 双通道控制">ℹ</span>
            </legend>
            <div class="form-row">
              <div class="form-group">
                <label>注入 Token 预算
                  <span class="tooltip" title="每次会话启动时，最多注入多少 Token 的历史记忆到 Agent 上下文">ℹ</span>
                </label>
                <input v-model.number="tenantForm.injection.budget_tokens" type="number" min="500" />
              </div>
              <div class="form-group">
                <label>人物画像 / 项目知识 / 近期摘要 权重
                  <span class="tooltip" title="控制注入记忆时三种类型的占比，总和建议为 1.0">ℹ</span>
                </label>
                <div class="form-row" style="gap:6px">
                  <input v-model.number="tenantForm.injection.priorities.persona" type="number" min="0" max="1" step="0.1" style="width:50px" placeholder="画像" title="人物画像" />
                  <input v-model.number="tenantForm.injection.priorities.knowledge" type="number" min="0" max="1" step="0.1" style="width:50px" placeholder="知识" title="项目知识" />
                  <input v-model.number="tenantForm.injection.priorities.recent_summary" type="number" min="0" max="1" step="0.1" style="width:50px" placeholder="摘要" title="近期摘要" />
                </div>
              </div>
            </div>
            <div class="form-group" style="margin-top:4px">
              <label class="checkbox-label">
                <input type="checkbox" v-model="tenantForm.greprag.enable_llm_channel" />
                GrepRAG LLM 通道
                <span class="tooltip" title="开启后写入和查询均额外调用 LLM 提取/展开关键词，提升中文口语化搜索召回率。关闭则仅用 jieba 分词">ℹ</span>
              </label>
            </div>
          </fieldset>

          <div class="form-actions">
            <span v-if="formError" class="form-error">{{ formError }}</span>
            <button class="btn-ghost" @click="closeTenantForm">取消</button>
            <button class="btn-primary" :disabled="submittingTenant || loadingTenantDetail" @click="handleSaveTenant">
              <span v-if="submittingTenant || loadingTenantDetail" class="spinner spinner--sm" />
              {{ submittingTenant ? (isEditingTenant ? '保存中…' : '创建中…') : (isEditingTenant ? '保存' : '创建') }}
            </button>
          </div>
          </template>
        </div>
      </div>
    </Teleport>

    <!-- 删除确认 -->
    <Teleport to="body">
      <div v-if="showDeleteConfirm" class="modal-overlay" data-lenis-prevent @click.self="showDeleteConfirm = false">
        <div class="modal" style="max-width:360px">
          <h3>确认删除</h3>
          <p style="color:var(--text-secondary);margin-bottom:16px">确定删除租户「{{ deletingTenant?.tenantId }}」？数据保留，仅标记删除。</p>
          <div class="form-actions">
            <button class="btn-ghost" @click="showDeleteConfirm = false">取消</button>
            <button class="btn-danger" @click="handleDeleteTenant">删除</button>
          </div>
        </div>
      </div>
    </Teleport>
  </div>
</template>

<script setup lang="ts">
import { ref, reactive, computed, nextTick, onMounted } from 'vue';
import client from '../api/client';
import type { ApiResponse } from '../types';
import { useModal } from '../composables/useModal';

// ---- L3 聚光灯指针跟随（rAF 节流，适配 v-for 卡片列表） ----
let spotlightRaf = 0;
function onSpotlight(e: MouseEvent) {
  const card = e.currentTarget as HTMLElement;
  cancelAnimationFrame(spotlightRaf);
  spotlightRaf = requestAnimationFrame(() => {
    const rect = card.getBoundingClientRect();
    card.style.setProperty('--mx', `${((e.clientX - rect.left) / rect.width) * 100}%`);
    card.style.setProperty('--my', `${((e.clientY - rect.top) / rect.height) * 100}%`);
  });
}
function onSpotlightLeave(e: MouseEvent) {
  const card = e.currentTarget as HTMLElement;
  card.style.setProperty('--mx', '50%');
  card.style.setProperty('--my', '50%');
}

// ---- 卡片 stagger 入场（与其他视图一致的模式） ----
function applyStagger() {
  nextTick(() => {
    requestAnimationFrame(() => {
      document
        .querySelectorAll('.memory-page .card-stagger:not(.visible)')
        .forEach((el, i) => setTimeout(() => el.classList.add('visible'), i * 50));
    });
  });
}

// ---- 模型配置列表（用于下拉框） ----
interface ModelItem { id: number; name: string; model: string; modelType: string; provider: string; }
const allModels = ref<ModelItem[]>([]);
const textModels = ref<ModelItem[]>([]);
const embeddingModels = ref<ModelItem[]>([]);

async function loadModels() {
  try {
    const { data } = await client.get<ApiResponse<any[]>>('/model-configs');
    const raw = (data.data || []).map((c: any) => ({
      id: c.id, name: c.name, model: c.model,
      modelType: c.modelType || c.model_type || 'text',
      provider: c.provider || '',
    })) as ModelItem[];
    allModels.value = raw;
    textModels.value = raw.filter(m => m.modelType === 'text');
    embeddingModels.value = raw.filter(m => m.modelType === 'embedding');
  } catch (e) { console.error('[Memory] 加载模型配置失败', e); }
}

// ---- 租户管理 ----
interface TenantItem { tenantId: string; tenantName: string; status: string; }
const tenants = ref<TenantItem[]>([]);
const loadingTenants = ref(true);
const selectedTenant = ref('');
const showTenantForm = ref(false);
const editingTenantId = ref<string | null>(null);
const loadingTenantDetail = ref(false);
const isEditingTenant = computed(() => !!editingTenantId.value);
const submittingTenant = ref(false);
const showDeleteConfirm = ref(false);
const deletingTenant = ref<TenantItem | null>(null);
const tenantIdError = ref(false);
const formError = ref('');

const tenantForm = reactive({
  tenant_id: '', tenant_name: '',
  tasks: {
    summarize: null as number | null,
    merge_judge: null as number | null,
    rerank: null as number | null,
    inject_select: null as number | null,
    expiry_review: null as number | null,
    embedding: null as number | null,
  },
  storage: {
    neo4j_uri: 'bolt://localhost:7687', neo4j_user: 'neo4j', neo4j_password: '',
    milvus_host: 'localhost', milvus_port: '19530',
  },
  ingest: {
    max_tokens: 64000, max_rounds: 15, overlap: 2,
    auto_ingest: true, merge_mode: 'default', merge_candidate_limit: 20,
  },
  search: { recall_count: 20 },
  rerank: {
    top_k: 5, score_threshold: 3.0,
    weights: { relevance: 0.6, freshness: 0.2, authority: 0.2 },
  },
  expiry: {
    default_ttl_days: 90, min_importance_to_keep: 0.5,
    citation_decay_days: 30, cleanup_interval_hours: 24,
  },
  injection: {
    budget_tokens: 2000,
    priorities: { persona: 0.4, knowledge: 0.4, recent_summary: 0.2 },
  },
  greprag: { enable_llm_channel: true },
});

// ---- Ingest ----
const ingestContent = ref('');
const ingestSessionId = ref('web-test');
const ingesting = ref(false);
const ingestResult = ref<any>(null);

// ---- Search ----
const searchQuery = ref('');
const searchTopK = ref(5);
const searchThreshold = ref(3.0);
const searching = ref(false);
const searchResults = ref<any>(null);

// ---- Ingest 结果归一化（结构化展示 + 兜底） ----
const STATUS_LABELS: Record<string, string> = {
  completed: '入库完成', skipped: '已跳过', duplicate: '重复跳过', error: '失败',
};
const ingestView = computed(() => {
  const r: any = ingestResult.value;
  if (!r) return { structured: false, error: '' };
  if (typeof r === 'object' && r.error) return { structured: false, error: r.error };
  // 仅当对象且含可识别字段时走结构化
  if (r && typeof r === 'object' && (r.summary !== undefined || r.status !== undefined || r.ingest_id !== undefined)) {
    const status = r.status || 'completed';
    const len = (v: any) => (Array.isArray(v) ? v.length : 0);
    return {
      structured: true,
      error: '',
      status,
      statusLabel: STATUS_LABELS[status] || status,
      ingestId: r.ingest_id || '',
      summary: r.summary || '',
      anchors: Array.isArray(r.anchors) ? r.anchors : [],
      created: len(r.memory_ids_created),
      updated: len(r.memory_ids_updated),
      expired: len(r.memory_ids_expired),
    };
  }
  return { structured: false, error: '' };
});

// ============ 租户 API ============
async function loadTenants() {
  loadingTenants.value = true;
  try {
    const { data } = await client.get<ApiResponse<TenantItem[]>>('/memory/tenants');
    tenants.value = (data.data || []).map((t: any) => ({
      tenantId: t.tenantId || t.tenant_id || '',
      tenantName: t.tenantName || t.tenant_name || '',
      status: t.status || 'active',
    }));
    applyStagger();
  } catch (e) { console.error('[Memory] 加载租户失败', e); }
  finally { loadingTenants.value = false; }
}

function selectTenant(id: string) { selectedTenant.value = id; }

function resetTenantForm() {
  Object.assign(tenantForm, {
    tenant_id: '', tenant_name: '',
    tasks: {
      summarize: null, merge_judge: null, rerank: null,
      inject_select: null, expiry_review: null, embedding: null,
    },
    storage: {
      neo4j_uri: 'bolt://localhost:7687', neo4j_user: 'neo4j', neo4j_password: '',
      milvus_host: 'localhost', milvus_port: '19530',
    },
    ingest: {
      max_tokens: 64000, max_rounds: 15, overlap: 2,
      auto_ingest: true, merge_mode: 'default', merge_candidate_limit: 20,
    },
    search: { recall_count: 20 },
    rerank: {
      top_k: 5, score_threshold: 3.0,
      weights: { relevance: 0.6, freshness: 0.2, authority: 0.2 },
    },
    expiry: {
      default_ttl_days: 90, min_importance_to_keep: 0.5,
      citation_decay_days: 30, cleanup_interval_hours: 24,
    },
    injection: {
      budget_tokens: 2000,
      priorities: { persona: 0.4, knowledge: 0.4, recent_summary: 0.2 },
    },
    greprag: { enable_llm_channel: true },
  });
}

function parseTaskId(task: unknown): number | null {
  if (!task) return null;
  if (typeof task === 'number') return task;
  if (typeof task === 'object' && task !== null && 'id' in task) {
    const id = (task as { id?: unknown }).id;
    return id != null ? Number(id) : null;
  }
  return null;
}

function populateTenantForm(tenantId: string, tenantName: string, config: Record<string, any>) {
  tenantForm.tenant_id = tenantId;
  tenantForm.tenant_name = tenantName || '';
  const tasks = config.tasks || config.llm?.tasks || {};
  tenantForm.tasks.summarize = parseTaskId(tasks.summarize);
  tenantForm.tasks.merge_judge = parseTaskId(tasks.merge_judge);
  tenantForm.tasks.rerank = parseTaskId(tasks.rerank);
  tenantForm.tasks.inject_select = parseTaskId(tasks.inject_select);
  tenantForm.tasks.expiry_review = parseTaskId(tasks.expiry_review);
  tenantForm.tasks.embedding = parseTaskId(tasks.embedding);

  const storage = config.storage || {};
  tenantForm.storage.neo4j_uri = storage.neo4j_uri ?? 'bolt://localhost:7687';
  tenantForm.storage.neo4j_user = storage.neo4j_user ?? 'neo4j';
  tenantForm.storage.neo4j_password = storage.neo4j_password ?? '';
  tenantForm.storage.milvus_host = storage.milvus_host ?? 'localhost';
  tenantForm.storage.milvus_port = String(storage.milvus_port ?? '19530');

  const ingest = config.ingest || {};
  tenantForm.ingest.max_tokens = ingest.max_tokens ?? 64000;
  tenantForm.ingest.max_rounds = ingest.max_rounds ?? 15;
  tenantForm.ingest.overlap = ingest.overlap ?? 2;
  tenantForm.ingest.auto_ingest = ingest.auto_ingest ?? true;
  tenantForm.ingest.merge_mode = ingest.merge_mode ?? 'default';
  tenantForm.ingest.merge_candidate_limit = ingest.merge_candidate_limit ?? 20;

  const search = config.search || {};
  tenantForm.search.recall_count = search.recall_count ?? 20;

  const rerank = config.rerank || {};
  tenantForm.rerank.top_k = rerank.top_k ?? 5;
  tenantForm.rerank.score_threshold = rerank.score_threshold ?? 3.0;
  const weights = rerank.weights || {};
  tenantForm.rerank.weights.relevance = weights.relevance ?? 0.6;
  tenantForm.rerank.weights.freshness = weights.freshness ?? 0.2;
  tenantForm.rerank.weights.authority = weights.authority ?? 0.2;

  const expiry = config.expiry || {};
  tenantForm.expiry.default_ttl_days = expiry.default_ttl_days ?? 90;
  tenantForm.expiry.min_importance_to_keep = expiry.min_importance_to_keep ?? 0.5;
  tenantForm.expiry.citation_decay_days = expiry.citation_decay_days ?? 30;
  tenantForm.expiry.cleanup_interval_hours = expiry.cleanup_interval_hours ?? 24;

  const injection = config.injection || {};
  tenantForm.injection.budget_tokens = injection.budget_tokens ?? 2000;
  const priorities = injection.priorities || {};
  tenantForm.injection.priorities.persona = priorities.persona ?? 0.4;
  tenantForm.injection.priorities.knowledge = priorities.knowledge ?? 0.4;
  tenantForm.injection.priorities.recent_summary = priorities.recent_summary ?? 0.2;

  const greprag = config.greprag || {};
  tenantForm.greprag.enable_llm_channel = greprag.enable_llm_channel ?? true;
}

function parseConfigJson(raw: unknown): Record<string, any> {
  if (!raw) return {};
  if (typeof raw === 'object') return raw as Record<string, any>;
  if (typeof raw === 'string' && raw.trim()) {
    try { return JSON.parse(raw); } catch { return {}; }
  }
  return {};
}

function buildConfigPayload() {
  const resolveModel = (id: number | null) => {
    if (!id) return null;
    const m = allModels.value.find(x => x.id === id);
    return m ? { id: m.id, name: m.name, provider: m.provider, model: m.model } : null;
  };
  return {
    tasks: {
      summarize: resolveModel(tenantForm.tasks.summarize),
      merge_judge: resolveModel(tenantForm.tasks.merge_judge),
      rerank: resolveModel(tenantForm.tasks.rerank),
      inject_select: resolveModel(tenantForm.tasks.inject_select),
      expiry_review: resolveModel(tenantForm.tasks.expiry_review),
      embedding: resolveModel(tenantForm.tasks.embedding),
    },
    storage: tenantForm.storage,
    ingest: tenantForm.ingest,
    search: tenantForm.search,
    rerank: tenantForm.rerank,
    expiry: tenantForm.expiry,
    injection: tenantForm.injection,
    greprag: tenantForm.greprag,
  };
}

function openCreateTenant() {
  formError.value = '';
  tenantIdError.value = false;
  editingTenantId.value = null;
  resetTenantForm();
  showTenantForm.value = true;
}

async function openEditTenant(t: TenantItem) {
  formError.value = '';
  tenantIdError.value = false;
  editingTenantId.value = t.tenantId;
  loadingTenantDetail.value = true;
  showTenantForm.value = true;
  try {
    const { data } = await client.get<ApiResponse<any>>(`/memory/tenants/${t.tenantId}`);
    const row = data.data || {};
    const config = parseConfigJson(row.configJson ?? row.config_json);
    populateTenantForm(
      row.tenantId || row.tenant_id || t.tenantId,
      row.tenantName || row.tenant_name || t.tenantName,
      config,
    );
  } catch (e: any) {
    console.error('[Memory] 加载租户配置失败', e);
    formError.value = e?.response?.data?.message || '加载配置失败';
    closeTenantForm();
  } finally {
    loadingTenantDetail.value = false;
  }
}

function closeTenantForm() {
  showTenantForm.value = false;
  editingTenantId.value = null;
  loadingTenantDetail.value = false;
}

async function handleSaveTenant() {
  formError.value = '';
  if (!isEditingTenant.value && !tenantForm.tenant_id.trim()) {
    tenantIdError.value = false;
    nextTick(() => { tenantIdError.value = true; });
    return;
  }
  submittingTenant.value = true;
  const payload = {
    tenant_name: tenantForm.tenant_name.trim(),
    config_json: JSON.stringify(buildConfigPayload()),
  };
  try {
    if (isEditingTenant.value && editingTenantId.value) {
      await client.put(`/memory/tenants/${editingTenantId.value}`, payload);
    } else {
      await client.post('/memory/tenants', {
        tenant_id: tenantForm.tenant_id.trim(),
        ...payload,
      });
    }
    closeTenantForm();
    await loadTenants();
  } catch (e: any) {
    console.error('[Memory] 保存租户失败', e);
    formError.value = e?.response?.data?.message || (isEditingTenant.value ? '保存失败，请检查配置后重试' : '创建失败，请检查配置后重试');
  } finally {
    submittingTenant.value = false;
  }
}

function confirmDeleteTenant(t: TenantItem) { deletingTenant.value = t; showDeleteConfirm.value = true; }

async function handleDeleteTenant() {
  if (!deletingTenant.value) return;
  try {
    await client.delete(`/memory/tenants/${deletingTenant.value.tenantId}`);
    showDeleteConfirm.value = false;
    if (selectedTenant.value === deletingTenant.value.tenantId) selectedTenant.value = '';
    await loadTenants();
  } catch (e) { console.error('[Memory] 删除失败', e); }
}

// ============ Ingest / Search ============
async function handleIngest() {
  if (!ingestContent.value.trim() || !selectedTenant.value) return;
  ingesting.value = true; ingestResult.value = null;
  try {
    const { data } = await client.post<ApiResponse<any>>('/memory-agent/ingest', {
      tenant_id: selectedTenant.value, content: ingestContent.value,
      session_id: ingestSessionId.value || 'web-test', force: false,
    });
    ingestResult.value = data.data || data.message;
  } catch (e: any) { ingestResult.value = { error: e?.response?.data?.message || '入库请求失败' }; }
  finally { ingesting.value = false; }
}

async function handleSearch() {
  if (!searchQuery.value.trim() || !selectedTenant.value) return;
  searching.value = true; searchResults.value = null;
  try {
    const { data } = await client.post<ApiResponse<any>>('/memory-agent/search', {
      tenant_id: selectedTenant.value, query: searchQuery.value,
      top_k: searchTopK.value, score_threshold: searchThreshold.value,
    });
    searchResults.value = data.data || data;
  } catch (e: any) { searchResults.value = { results: [], error: e?.response?.data?.message || '检索请求失败' }; }
  finally { searching.value = false; }
}

useModal(showTenantForm, closeTenantForm);
useModal(showDeleteConfirm, () => { showDeleteConfirm.value = false; });

onMounted(() => { loadTenants(); loadModels(); });
</script>

<style scoped>
/* ==================== Layout ==================== */
.memory-page {
  width: 100%;
  box-sizing: border-box;
}

.section { margin-bottom: 32px; }
.section-title { font-size: 14px; font-weight: 600; color: var(--text-primary); margin-bottom: 14px; padding-bottom: 10px; border-bottom: 1px solid var(--border-light); display: flex; align-items: center; gap: 6px; }

/* ==================== Tooltip ==================== */
.tooltip {
  display: inline-flex; align-items: center; justify-content: center;
  width: 15px; height: 15px; border-radius: 50%;
  background: var(--border); color: var(--text-muted);
  font-size: 9px; font-weight: 700; cursor: help; line-height: 1;
  vertical-align: middle; margin-left: 4px; flex-shrink: 0;
  transition: all 0.2s;
}
.tooltip:hover { background: var(--accent); color: #fff; transform: scale(1.1); }

/* ==================== Fieldset ==================== */
.form-fieldset {
  border: 1px solid var(--border-light); border-radius: var(--radius-lg);
  padding: 20px 20px 12px; margin-bottom: 16px;
  background: var(--bg-surface);
  transition: border-color 0.2s;
}
.form-fieldset:hover { border-color: var(--border); }
.form-fieldset legend {
  font-size: 13px; font-weight: 600; color: var(--accent);
  padding: 0 8px; letter-spacing: 0.02em;
}
.form-hint {
  font-size: 12px; color: var(--text-muted); margin: -6px 0 14px; line-height: 1.5;
}
.form-section-label {
  font-size: 11px; font-weight: 600; color: var(--text-muted);
  text-transform: uppercase; letter-spacing: 0.06em;
  margin: 12px 0 8px; padding-bottom: 6px;
  border-bottom: 1px dashed var(--border-light);
}

/* ==================== Checkbox ==================== */
.checkbox-label {
  display: inline-flex !important; align-items: center; gap: 6px;
  font-size: 13px; color: var(--text-secondary); cursor: pointer; font-weight: 500 !important;
}
.checkbox-label input[type="checkbox"] {
  width: 16px !important; height: 16px; cursor: pointer; accent-color: var(--accent);
}

/* ==================== Form Controls ==================== */
.form-group { margin-bottom: 14px; }
.form-group label {
  display: flex; align-items: center;
  font-size: 12.5px; color: var(--text-secondary); margin-bottom: 5px; font-weight: 500;
}
.req { color: var(--error); margin-left: 2px; }
.form-group input, .form-group select {
  width: 100%; padding: 9px 13px; border: 1px solid var(--border-light);
  border-radius: var(--radius-sm); background: var(--bg-elevated);
  color: var(--text-primary); font-size: 13.5px; outline: none; box-sizing: border-box;
  transition: border-color 0.2s, box-shadow 0.2s;
  font-family: inherit;
}
.form-group input:focus, .form-group select:focus {
  border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft);
}
.form-group input::placeholder { color: var(--text-muted); opacity: 0.6; }
.form-group select {
  cursor: pointer; appearance: none;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' viewBox='0 0 24 24' fill='none' stroke='%23999' stroke-width='2'%3E%3Cpath d='M6 9l6 6 6-6'/%3E%3C/svg%3E");
  background-repeat: no-repeat; background-position: right 12px center; padding-right: 36px;
}
.form-row { display: flex; gap: 14px; }
.form-row .form-group { flex: 1; }

/* ==================== Tenant List ==================== */
.tenant-list { display: flex; flex-direction: column; gap: 8px; }
.tenant-card {
  display: flex; justify-content: space-between; align-items: center;
  padding: 14px 18px; border-radius: var(--radius-md);
  background: var(--bg-surface); border: 1px solid var(--border-light);
  cursor: pointer; transition: all 0.2s;
}
.tenant-card:hover { border-color: var(--accent); box-shadow: 0 2px 8px rgba(0,0,0,0.06); }
.tenant-card--selected { border-color: var(--accent); background: var(--accent-soft); box-shadow: 0 0 0 1px var(--accent); }
.tenant-card__main { display: flex; align-items: center; gap: 12px; }
.tenant-card__name { font-weight: 600; font-size: 14px; color: var(--text-primary); }
.tenant-card__id { font-size: 12px; color: var(--text-muted); font-family: var(--font-mono); }
.tenant-card__status { font-size: 10px; font-weight: 600; padding: 3px 10px; border-radius: var(--radius-full); }
.status--active { background: rgba(var(--success-rgb), 0.15); color: var(--success); }
.status--deleted { background: rgba(var(--error-rgb), 0.12); color: var(--error); }

/* ==================== Ingest ==================== */
.ingest-panel { display: flex; flex-direction: column; gap: 12px; }
.ingest-input {
  width: 100%; padding: 14px; border: 1px solid var(--border-light); border-radius: var(--radius-md);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 13px; resize: vertical;
  box-sizing: border-box; font-family: var(--font-mono); line-height: 1.7;
  transition: border-color 0.2s;
}
.ingest-input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); outline: none; }
.ingest-actions { display: flex; justify-content: space-between; align-items: center; }
.ingest-session { font-size: 12px; color: var(--text-muted); display: flex; align-items: center; gap: 8px; }
.ingest-session input {
  padding: 5px 10px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 12px;
  transition: border-color 0.2s;
}
.ingest-session input:focus { border-color: var(--accent); outline: none; }

/* ==================== Search ==================== */
.search-panel { display: flex; flex-direction: column; gap: 12px; }
.search-bar { display: flex; gap: 10px; }
.search-input {
  flex: 1; padding: 11px 16px; border: 1px solid var(--border-light); border-radius: var(--radius-md);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 14px;
  transition: border-color 0.2s;
}
.search-input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px var(--accent-soft); outline: none; }
.search-params { display: flex; gap: 20px; font-size: 12px; color: var(--text-muted); align-items: center; }
.search-params label { display: flex; align-items: center; gap: 6px; }
.search-params input {
  padding: 3px 8px; border: 1px solid var(--border-light); border-radius: var(--radius-sm);
  background: var(--bg-elevated); color: var(--text-primary); font-size: 12px; text-align: center;
}
.search-params input:focus { border-color: var(--accent); outline: none; }

/* ==================== Results ==================== */
.result-box {
  margin-top: 8px; padding: 12px 16px; border-radius: var(--radius-md); font-size: 12px;
  overflow-x: auto; max-height: 320px; overflow-y: auto;
}
.result-box pre { margin: 0; white-space: pre-wrap; font-family: var(--font-mono); word-break: break-all; }
.result-ok { background: rgba(var(--success-rgb), 0.1); border: 1px solid rgba(var(--success-rgb), 0.25); color: var(--success); }
.result-error { background: rgba(var(--error-rgb), 0.08); border: 1px solid rgba(var(--error-rgb), 0.25); color: var(--error); }

.search-results { display: flex; flex-direction: column; gap: 10px; margin-top: 10px; }
.result-meta { font-size: 12px; color: var(--text-muted); padding: 0 2px; }
.degradation-badge {
  margin-left: 10px; font-size: 10px; font-weight: 600; padding: 2px 8px; border-radius: var(--radius-sm);
  background: rgba(var(--warning-rgb), 0.18); color: var(--warning);
}
.search-result-card {
  padding: 14px 18px; border-radius: var(--radius-md);
  background: var(--bg-surface); border: 1px solid var(--border-light);
  transition: border-color 0.2s;
}
.search-result-card:hover { border-color: var(--accent); }
.result-head { display: flex; align-items: center; gap: 10px; margin-bottom: 8px; flex-wrap: wrap; }
.result-type {
  font-size: 10px; font-weight: 700; padding: 2px 8px; border-radius: var(--radius-xs);
  background: var(--accent-soft); color: var(--accent); letter-spacing: 0.03em;
}
.mem-type--persona { background: var(--accent-soft); color: var(--accent); }
.mem-type--project_knowledge { background: var(--teal-soft); color: var(--teal); }
.mem-type--fact { background: rgba(var(--success-rgb), 0.15); color: var(--success); }
.result-title { font-weight: 600; font-size: 14px; color: var(--text-primary); flex: 1; }
.result-source { font-size: 10px; color: var(--text-muted); background: var(--bg-elevated); padding: 2px 6px; border-radius: 4px; }
.result-score {
  font-size: 12px; color: var(--accent); font-weight: 700; margin-left: auto;
  background: var(--accent-soft); padding: 3px 10px; border-radius: var(--radius-xs);
}
.result-summary { font-size: 13px; color: var(--text-secondary); line-height: 1.65; margin: 0 0 6px; }
.result-meta-row { font-size: 11px; color: var(--text-muted); display: flex; gap: 20px; }

/* ==================== State & Spinner ==================== */
.state-box { text-align: center; padding: 40px 20px; color: var(--text-muted); }
.state-box--empty { padding: 36px 20px; }
.state-box__desc { font-size: 14px; }
.spinner { display: inline-block; width: 16px; height: 16px; border: 2px solid var(--border); border-top-color: var(--accent); border-radius: 50%; animation: spin 0.6s linear infinite; vertical-align: middle; }
.spinner--sm { width: 14px; height: 14px; }
@keyframes spin { to { transform: rotate(360deg); } }

/* ==================== Buttons ==================== */
.btn-primary {
  padding: 9px 22px; border: none; border-radius: var(--radius-sm);
  background: var(--accent); color: #fff; font-size: 13.5px; font-weight: 600;
  cursor: pointer; transition: all 0.2s; letter-spacing: 0.01em;
  display: inline-flex; align-items: center; gap: 6px;
}
.btn-primary:hover:not(:disabled) { background: var(--accent-hover); box-shadow: var(--shadow-glow); }
.btn-primary:disabled { opacity: 0.5; cursor: not-allowed; }
.btn-ghost {
  padding: 7px 16px; border: 1px solid var(--border); border-radius: var(--radius-sm);
  background: transparent; color: var(--text-secondary); font-size: 13px; font-weight: 500;
  cursor: pointer; transition: all 0.2s; display: inline-flex; align-items: center; gap: 4px;
}
.btn-ghost:hover:not(:disabled) { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }
.btn-sm { padding: 5px 12px; font-size: 12px; }
.btn-ghost--danger:hover { border-color: var(--error); color: var(--error); background: rgba(var(--error-rgb), 0.08); }
.btn-danger {
  padding: 9px 22px; border: none; border-radius: var(--radius-sm);
  background: var(--error); color: #fff; font-size: 13.5px; font-weight: 600; cursor: pointer; transition: all 0.2s;
}
.btn-danger:hover { filter: brightness(1.1); }

/* ==================== Modal ==================== */
.modal-overlay {
  position: fixed; inset: 0; background: rgba(0,0,0,0.45); backdrop-filter: blur(8px);
  z-index: 1000; overflow-y: auto; -webkit-overflow-scrolling: touch;
  text-align: center;
}
.modal-overlay::before {
  content: ''; display: inline-block; height: 48px; vertical-align: middle;
}
.modal {
  display: inline-block; text-align: left; vertical-align: top;
  background: var(--bg-surface); border: 1px solid var(--border);
  border-radius: var(--radius-xl); padding: 28px 32px; margin: 0 auto 48px;
  box-shadow: 0 20px 60px rgba(0,0,0,0.2); animation: modalIn 0.3s cubic-bezier(0.16, 1, 0.3, 1);
}
@keyframes modalIn { from { opacity: 0; transform: scale(0.96) translateY(20px); } to { opacity: 1; transform: scale(1) translateY(0); } }
.form-modal { width: 560px; max-width: 92vw; }
.form-modal--wide { width: 700px; }
.modal h2 { font-size: 18px; font-weight: 700; color: var(--text-primary); margin: 0 0 20px; letter-spacing: -0.01em; }

/* ==================== Sticky Footer ==================== */
.form-actions {
  display: flex; justify-content: flex-end; align-items: center; gap: 10px;
  margin-top: 24px; padding-top: 18px;
  border-top: 1px solid var(--border-light);
  position: sticky; bottom: 0; background: var(--bg-surface); z-index: 10;
}
.form-error { margin-right: auto; font-size: 12.5px; color: var(--error); font-weight: 500; }
.form-loading {
  display: flex; align-items: center; justify-content: center; gap: 10px;
  padding: 48px 20px; color: var(--text-muted); font-size: 14px;
}

/* ==================== M6 标题渐变 ==================== */
.page-title {
  font-size: 22px; font-weight: 700; margin: 0 0 4px; letter-spacing: -0.01em;
  background: linear-gradient(120deg, var(--text-primary) 30%, var(--accent));
  -webkit-background-clip: text; background-clip: text;
  -webkit-text-fill-color: transparent; color: transparent;
}

/* ==================== M4 骨架屏 ==================== */
.tenant-skeleton {
  display: flex; align-items: center; gap: 12px;
  padding: 14px 18px; border-radius: var(--radius-md);
  background: var(--bg-surface); border: 1px solid var(--border-light);
}
.skeleton--avatar { width: 30px; height: 30px; border-radius: var(--radius-full); flex-shrink: 0; }
.skeleton--line { height: 14px; flex: 1; max-width: 240px; }

/* ==================== M5 引导态 / 校验 ==================== */
.state-box__icon { color: var(--text-muted); opacity: 0.7; display: block; margin-bottom: 10px; }
.state-box .btn-ghost { margin-top: 14px; }
.select-hint {
  display: flex; align-items: center; gap: 8px;
  margin: -16px 0 32px; padding: 12px 16px;
  font-size: 13px; color: var(--text-secondary);
  background: var(--accent-soft); border: 1px dashed var(--accent);
  border-radius: var(--radius-md);
}
.select-hint svg { color: var(--accent); flex-shrink: 0; }
.tenant-card__selected-tag {
  font-size: 10px; font-weight: 600; color: var(--accent);
  background: var(--bg-elevated); padding: 3px 10px; border-radius: var(--radius-full);
  margin-left: auto; margin-right: 10px;
}
.tenant-card__actions { display: flex; gap: 6px; flex-shrink: 0; }
.form-group input:disabled {
  opacity: 0.65; cursor: not-allowed; background: var(--bg-primary);
}
.input-error { border-color: var(--error) !important; }
.field-error { display: block; margin-top: 5px; font-size: 11.5px; color: var(--error); }

/* ==================== M1 结构化 Ingest 结果 ==================== */
.ingest-result {
  margin-top: 8px; padding: 16px 18px; border-radius: var(--radius-md);
  background: var(--bg-surface); border: 1px solid rgba(var(--success-rgb), 0.3);
  display: flex; flex-direction: column; gap: 12px;
}
.ingest-result__head { display: flex; align-items: center; gap: 10px; }
.status-chip {
  font-size: 11px; font-weight: 700; padding: 3px 11px; border-radius: var(--radius-full);
  letter-spacing: 0.02em;
}
.status-chip--completed { background: rgba(var(--success-rgb), 0.15); color: var(--success); }
.status-chip--skipped,
.status-chip--duplicate { background: rgba(var(--warning-rgb), 0.15); color: var(--warning); }
.status-chip--error { background: rgba(var(--error-rgb), 0.15); color: var(--error); }
.ingest-result__id {
  font-size: 11px; color: var(--text-muted); font-family: var(--font-mono);
}
.ingest-result__summary {
  margin: 0; font-size: 13.5px; line-height: 1.7; color: var(--text-secondary);
}
.anchor-chips { display: flex; flex-wrap: wrap; gap: 6px; }
.anchor-chip {
  font-size: 11px; font-weight: 500; color: var(--accent);
  background: var(--accent-soft); padding: 3px 10px; border-radius: var(--radius-full);
  border: 1px solid rgba(var(--accent-rgb), 0.2);
}
.count-badges { display: flex; gap: 8px; flex-wrap: wrap; }
.count-badge {
  font-size: 11.5px; font-weight: 600; padding: 4px 12px; border-radius: var(--radius-sm);
}
.count-badge--new { background: rgba(var(--success-rgb), 0.12); color: var(--success); }
.count-badge--upd { background: var(--accent-soft); color: var(--accent); }
.count-badge--exp { background: rgba(var(--warning-rgb), 0.12); color: var(--warning); }
.raw-json { margin-top: 2px; }
.raw-json summary {
  font-size: 12px; color: var(--text-muted); cursor: pointer; user-select: none;
  padding: 4px 0; transition: color 0.15s;
}
.raw-json summary:hover { color: var(--accent); }
.raw-json pre {
  margin: 8px 0 0; padding: 12px 14px; border-radius: var(--radius-sm);
  background: var(--bg-elevated); color: var(--text-secondary);
  font-family: var(--font-mono); font-size: 11.5px; line-height: 1.6;
  white-space: pre-wrap; word-break: break-all; max-height: 280px; overflow-y: auto;
}
</style>
