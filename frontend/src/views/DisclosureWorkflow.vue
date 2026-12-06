<template>
  <div class="dw-page">
    <section class="dw-hero">
      <div>
        <h2>事实核准联 · 信息公开答复交接台</h2>
        <p>
          反馈号 <code>{{ FB }}</code>：检查负责人核准具体地块与证据片段；协办人仅能核查授权地块；
          公众入口决定旧投递送达或未送达撤销；同一反馈号只允许一份已接收首次答复，新事实走乙稿首次送达或同号补正。
        </p>
      </div>
      <div class="dw-actions">
        <button class="btn secondary" :disabled="busy" @click="resetScenario">重置标准场景</button>
        <button class="btn primary" :disabled="busy" @click="runBranch('revoke')">演练：先撤销甲稿</button>
        <button class="btn primary" :disabled="busy" @click="runBranch('deliver')">演练：先送达甲稿+补正</button>
        <button class="btn" :disabled="busy" @click="refreshAll">刷新</button>
      </div>
    </section>

    <div v-if="error" class="dw-error">{{ error }}</div>
    <div v-if="busy" class="dw-busy">正在处理：{{ busyAction }}…</div>

    <section class="dw-grid">
      <article class="dw-card">
        <h3>案件与可继续办理结果</h3>
        <div v-if="view" class="dw-kv">
          <div><span>反馈号</span><strong>{{ view.case.feedback_number }}</strong></div>
          <div><span>案件状态</span><strong>{{ view.case.status }}</strong></div>
          <div><span>当前归属</span><strong>{{ view.case.current_region }} / {{ actorName(view.case.current_handler_id) }}</strong></div>
          <div><span>授权地块</span><strong>{{ view.case.assigned_plot_numbers.join('、') }}</strong></div>
          <div><span>已接收首次答复</span><strong>{{ view.case.delivered_first_reply_id || '尚无' }}</strong></div>
          <div><span>公众收件统计</span><strong>首次 {{ view.continuation.public_first_reply_count }} · 补正 {{ view.continuation.public_correction_count }}</strong></div>
        </div>
        <div v-if="view" class="dw-next">
          <h4>系统返回的下一步</h4>
          <ul>
            <li v-for="action in view.continuation.next_actions" :key="action.path + action.action">
              <code>{{ action.method }} {{ action.path }}</code>
              <p>{{ action.summary }}</p>
              <small v-if="action.condition">条件：{{ action.condition }}</small>
            </li>
            <li v-if="!view.continuation.next_actions.length" class="muted">当前没有待执行动作，可核对公众收件与不变量。</li>
          </ul>
        </div>
      </article>

      <article class="dw-card">
        <h3>角色证据核查边界</h3>
        <div class="dw-inline">
          <label>办理主体
            <select v-model="evidenceActor">
              <option v-for="actor in actors" :key="actor.id" :value="actor.id">
                {{ actor.name }}（{{ actor.role_label }}）{{ actor.assigned_plot_numbers.length ? `· ${actor.assigned_plot_numbers.join(',')}` : '' }}
              </option>
            </select>
          </label>
          <label>地块过滤
            <input v-model="evidencePlot" placeholder="留空看授权范围，如 PLOT-004" />
          </label>
          <button class="btn" @click="loadEvidence">核查证据字段</button>
        </div>
        <div v-if="evidenceError" class="dw-error small">{{ evidenceError }}</div>
        <div v-if="evidence" class="dw-scope">访问范围：{{ evidence.access_scope }} · 共 {{ evidence.total }} 条</div>
        <div class="dw-table-wrap">
          <table>
            <thead><tr><th>证据</th><th>地块/字段</th><th>片段或限制</th></tr></thead>
            <tbody>
              <tr v-for="item in evidence?.items ?? []" :key="item.id" :class="{ restricted: !item.public_eligible }">
                <td><code>{{ item.id }}</code><br /><small>{{ item.source_type }} / {{ item.source_module }}#{{ item.source_record_id }}</small></td>
                <td>{{ item.plot_number }}<br />{{ item.field_name }}</td>
                <td>{{ item.public_excerpt || item.evidence_text }}<br /><small v-if="!item.public_eligible" class="danger">禁止公开：{{ item.restriction_reason }}</small></td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>
    </section>

    <section class="dw-card">
      <h3>事实核准联</h3>
      <div class="dw-table-wrap">
        <table>
          <thead><tr><th>核准联</th><th>状态/核准人</th><th>地块</th><th>核准片段</th><th>核销去向</th></tr></thead>
          <tbody>
            <tr v-for="slip in view?.approval_slips ?? []" :key="slip.id">
              <td><code>{{ slip.slip_number }}</code><br /><small>{{ slip.id }}</small></td>
              <td><span class="badge" :class="slip.status === '已核销' ? 'done' : 'active'">{{ slip.status }}</span><br />{{ slip.approver_name }} · {{ slip.approved_at }}</td>
              <td>{{ slip.selected_plot_numbers.join('、') }}</td>
              <td><div v-for="item in slip.items" :key="item.evidence_id" class="quote">“{{ item.excerpt }}”<br /><small>{{ item.evidence_id }}</small></div></td>
              <td>{{ slip.consumed_by_reply_id || '未核销' }}</td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>

    <section class="dw-grid two">
      <article class="dw-card">
        <h3>答复稿件与投递</h3>
        <div class="dw-manual">
          <button class="btn small" @click="manualContinue">乙提交继续办理</button>
          <button class="btn small danger-btn" @click="manualRevokeA">撤销甲旧投递</button>
          <button class="btn small" @click="manualDeliverA">送达甲原稿</button>
          <button class="btn small" @click="manualSubmitB">提交乙新稿</button>
          <button class="btn small primary" @click="manualDeliverB">送达乙稿</button>
          <button class="btn small primary" @click="manualCorrection">登记并送达补正</button>
        </div>
        <div class="dw-table-wrap">
          <table>
            <thead><tr><th>答复</th><th>类型/状态</th><th>作者</th><th>正文摘要</th></tr></thead>
            <tbody>
              <tr v-for="reply in view?.replies ?? []" :key="reply.id">
                <td><code>{{ reply.id }}</code><br /><small>{{ reply.title }}</small><br /><small v-if="reply.parent_reply_id">补正父件：{{ reply.parent_reply_id }}</small></td>
                <td><span class="badge" :class="stateClass(reply.state)">{{ reply.kind }} / {{ reply.state }}</span><br /><small>投递：{{ reply.delivery_id || '无' }}</small></td>
                <td>{{ reply.author_name }}<br /><small>{{ reply.region_at_creation }}</small></td>
                <td class="body-cell">{{ reply.body }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </article>

      <article class="dw-card">
        <h3>公众实际收件与不变量</h3>
        <div class="dw-table-wrap">
          <table>
            <thead><tr><th>公众消息</th><th>类型</th><th>接收时间</th><th>内容/核准人</th></tr></thead>
            <tbody>
              <tr v-for="message in view?.public_messages ?? []" :key="message.id">
                <td><code>{{ message.id }}</code><br /><small>{{ message.reply_id }}</small></td>
                <td><span class="badge" :class="message.kind === 'first' ? 'active' : 'done'">{{ message.kind }}</span></td>
                <td>{{ message.received_at }}</td>
                <td class="body-cell">{{ message.body }}<br /><small>核准人：{{ message.approver_names.join('、') }}</small></td>
              </tr>
              <tr v-if="!view?.public_messages?.length"><td colspan="4" class="muted">公众尚未接收任何答复。</td></tr>
            </tbody>
          </table>
        </div>
        <div v-if="invariants" class="dw-invariants" :class="{ ok: invariants.ok, bad: !invariants.ok }">
          <strong>不变量核对：{{ invariants.ok ? '全部通过' : '存在失败' }}</strong>
          <span>{{ invariants.summary.checks }} 项检查，失败 {{ invariants.summary.failed }} 项</span>
          <ul v-if="!invariants.ok">
            <li v-for="check in invariants.checks.filter((c: any) => !c.ok)" :key="check.check + (check.message_id || '')">
              {{ check.check }}：{{ JSON.stringify(check) }}
            </li>
          </ul>
        </div>
      </article>
    </section>

    <section class="dw-card">
      <h3>办理时间线 / 演练日志</h3>
      <pre class="dw-log">{{ logText }}</pre>
      <div v-if="view" class="dw-timeline">
        <div v-for="event in [...view.timeline].reverse()" :key="event.id" class="dw-event">
          <time>{{ event.created_at }}</time>
          <strong>{{ event.action }}</strong>
          <span>{{ event.message }}</span>
        </div>
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { request } from '@/api/client'

const FB = 'FB-2026-1206-001'
const JIA_DELIVERY = 'D-FB20261206-01-JIA'
const YI_REPLY = 'R-FB20261206-02-YI'
const SLIP_NEW = 'AP-20261205-02'

interface ApiResult {
  ok?: boolean
  message?: string
  code?: string
  [key: string]: any
}

const actors = ref<any[]>([])
const evidenceActor = ref('coorganizer-zhou')
const evidencePlot = ref('')
const evidence = ref<ApiResult | null>(null)
const evidenceError = ref('')
const view = ref<ApiResult | null>(null)
const invariants = ref<ApiResult | null>(null)
const busy = ref(false)
const busyAction = ref('')
const error = ref('')
const logs = ref<string[]>([])

const logText = computed(() => logs.value.join('\n'))

function log(message: string) {
  const time = new Date().toLocaleTimeString('zh-CN', { hour12: false })
  logs.value.push(`[${time}] ${message}`)
}

function actorName(id: string): string {
  return actors.value.find((actor) => actor.id === id)?.name || id || '未指定'
}

function stateClass(state: string): string {
  if (state === 'delivered') return 'done'
  if (state === 'revoked') return 'revoked'
  if (state === 'queued') return 'active'
  return 'draft'
}

async function api<T = ApiResult>(path: string, init: RequestInit = {}, actorId?: string): Promise<T> {
  const headers = new Headers(init.headers || {})
  headers.set('Content-Type', 'application/json')
  if (actorId) headers.set('X-Actor-Id', actorId)
  const response = await request(path, { ...init, headers })
  const data = (await response.json().catch(() => ({}))) as ApiResult
  if (!response.ok || data.ok === false) {
    const detail = data.details ? ` ${JSON.stringify(data.details)}` : ''
    throw new Error(`${data.code || `HTTP_${response.status}`}：${data.message || response.statusText}${detail}`)
  }
  return data as T
}

async function refreshAll() {
  error.value = ''
  try {
    const [actorResult, caseView, invariantResult] = await Promise.all([
      api<ApiResult>('/api/disclosure/actors'),
      api<ApiResult>(`/api/disclosure/feedback-cases/${FB}`),
      api<ApiResult>('/api/disclosure/invariants'),
    ])
    actors.value = actorResult.items
    view.value = caseView
    invariants.value = invariantResult
    await loadEvidence()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  }
}

async function loadEvidence() {
  evidenceError.value = ''
  const query = new URLSearchParams({ actor_id: evidenceActor.value })
  if (evidencePlot.value.trim()) query.set('plot_number', evidencePlot.value.trim())
  try {
    evidence.value = await api<ApiResult>(`/api/disclosure/evidence?${query.toString()}`)
  } catch (exc) {
    evidence.value = null
    evidenceError.value = exc instanceof Error ? exc.message : String(exc)
  }
}

async function resetScenario() {
  busy.value = true
  busyAction.value = '重置场景'
  error.value = ''
  try {
    await api('/api/disclosure/scenario/reset', { method: 'POST', body: JSON.stringify({}) })
    logs.value = []
    log('场景已重置为：甲稿在队列、乙新稿待继续、两份核准联有效')
    await refreshAll()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
  } finally {
    busy.value = false
    busyAction.value = ''
  }
}

async function withAction(action: string, fn: () => Promise<void>) {
  busy.value = true
  busyAction.value = action
  error.value = ''
  try {
    await fn()
    await refreshAll()
  } catch (exc) {
    error.value = exc instanceof Error ? exc.message : String(exc)
    log(`失败：${error.value}`)
  } finally {
    busy.value = false
    busyAction.value = ''
  }
}

async function manualContinue() {
  await withAction('乙提交继续办理', async () => {
    const result = await api<ApiResult>(
      `/api/disclosure/feedback-cases/${FB}/continue`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi', reason: '乙区接手原反馈' }) },
      'handler-yi',
    )
    log(`继续办理成功：当前归属 ${result.case.current_region}`)
  })
}

async function manualRevokeA() {
  await withAction('撤销甲旧投递', async () => {
    const result = await api<ApiResult>(
      `/api/disclosure/deliveries/${JIA_DELIVERY}/revoke`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway', reason: '人工演练：公众入口拒收未送达旧稿' }) },
      'public-gateway',
    )
    log(`撤销成功：${result.revocation.revocation_number}`)
  })
}

async function manualDeliverA() {
  await withAction('送达甲原稿', async () => {
    const result = await api<ApiResult>(
      `/api/disclosure/deliveries/${JIA_DELIVERY}/deliver`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway' }) },
      'public-gateway',
    )
    log(`甲稿已送达：${result.public_message.id}`)
  })
}

async function manualSubmitB() {
  await withAction('提交乙新稿', async () => {
    const result = await api<ApiResult>(
      `/api/disclosure/replies/${YI_REPLY}/submit`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi' }) },
      'handler-yi',
    )
    log(`乙稿进入队列：${result.delivery.id}`)
  })
}

async function deliverReplyByReplyId(replyId: string, label: string) {
  const current = await api<ApiResult>(`/api/disclosure/replies/${replyId}`)
  const deliveryId = current.reply.delivery_id
  if (!deliveryId) throw new Error(`${label}尚无投递记录`)
  const result = await api<ApiResult>(
    `/api/disclosure/deliveries/${deliveryId}/deliver`,
    { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway' }) },
    'public-gateway',
  )
  log(`${label}已送达：${result.public_message.id}`)
}

async function manualDeliverB() {
  await withAction('送达乙稿', () => deliverReplyByReplyId(YI_REPLY, '乙稿'))
}

async function manualCorrection() {
  await withAction('登记并送达补正', async () => {
    const created = await api<ApiResult>(
      `/api/disclosure/feedback-cases/${FB}/corrections`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi', approval_slip_ids: [SLIP_NEW] }) },
      'handler-yi',
    )
    const correctionId = created.reply.id
    log(`补正已登记：${correctionId}`)
    const submitted = await api<ApiResult>(
      `/api/disclosure/replies/${correctionId}/submit`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi' }) },
      'handler-yi',
    )
    const delivered = await api<ApiResult>(
      `/api/disclosure/deliveries/${submitted.delivery.id}/deliver`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway' }) },
      'public-gateway',
    )
    log(`补正已按原反馈号送达：${delivered.public_message.id}`)
  })
}

async function runBranch(branch: 'revoke' | 'deliver') {
  await withAction(branch === 'revoke' ? '撤销优先时序' : '送达优先补正时序', async () => {
    log(`开始演练分支：${branch === 'revoke' ? '先撤销旧稿，乙稿成为唯一首次答复' : '甲稿先送达，乙新事实走同号补正'}`)
    await api('/api/disclosure/scenario/reset', { method: 'POST', body: JSON.stringify({}) })
    log('场景已重置')

    await api(
      `/api/disclosure/feedback-cases/${FB}/continue`,
      { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi', reason: '乙区接手后提交继续办理' }) },
      'handler-yi',
    )
    log('乙已按原反馈号提交继续办理')

    if (branch === 'revoke') {
      const revoked = await api<ApiResult>(
        `/api/disclosure/deliveries/${JIA_DELIVERY}/revoke`,
        { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway', reason: '公众入口先处理有效撤销' }) },
        'public-gateway',
      )
      log(`有效撤销完成：${revoked.revocation.revocation_number}`)
      const submitted = await api<ApiResult>(
        `/api/disclosure/replies/${YI_REPLY}/submit`,
        { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi' }) },
        'handler-yi',
      )
      const delivered = await api<ApiResult>(
        `/api/disclosure/deliveries/${submitted.delivery.id}/deliver`,
        { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway' }) },
        'public-gateway',
      )
      log(`乙稿随新旧核准事实送出：${delivered.public_message.id}`)
    } else {
      const deliveredA = await api<ApiResult>(
        `/api/disclosure/deliveries/${JIA_DELIVERY}/deliver`,
        { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway' }) },
        'public-gateway',
      )
      log(`甲原稿先被公众接收：${deliveredA.public_message.id}，旧答复不可撤销`)
      const correction = await api<ApiResult>(
        `/api/disclosure/feedback-cases/${FB}/corrections`,
        { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi', approval_slip_ids: [SLIP_NEW] }) },
        'handler-yi',
      )
      const submitted = await api<ApiResult>(
        `/api/disclosure/replies/${correction.reply.id}/submit`,
        { method: 'POST', body: JSON.stringify({ actor_id: 'handler-yi' }) },
        'handler-yi',
      )
      const deliveredC = await api<ApiResult>(
        `/api/disclosure/deliveries/${submitted.delivery.id}/deliver`,
        { method: 'POST', body: JSON.stringify({ actor_id: 'public-gateway' }) },
        'public-gateway',
      )
      log(`新增事实已作为同号补正送出：${deliveredC.public_message.id}`)
    }

    const invariants = await api<ApiResult>('/api/disclosure/invariants')
    log(invariants.ok ? `不变量通过：${invariants.summary.checks} 项检查` : '不变量失败，请查看页面')
  })
}

onMounted(refreshAll)
</script>

<style scoped>
.dw-page { display: flex; flex-direction: column; gap: 16px; }
.dw-hero { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; background: linear-gradient(135deg,#eef6ff,#f7fbff); border:1px solid #d7e6f5; border-radius: 14px; padding: 20px; }
.dw-hero h2 { margin: 0 0 8px; font-size: 22px; color: #17324d; }
.dw-hero p { margin: 0; max-width: 860px; line-height: 1.7; color: #425466; }
.dw-hero code, .dw-card code { background: #eef2f7; padding: 1px 5px; border-radius: 4px; font-size: 12px; }
.dw-actions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; min-width: 300px; }
.btn { border: 1px solid #c8d3df; background: #fff; color: #243b53; border-radius: 8px; padding: 8px 12px; cursor: pointer; font-size: 13px; white-space: nowrap; }
.btn:hover:not(:disabled) { border-color: #2f80ed; color: #1c6dd0; }
.btn:disabled { opacity: .55; cursor: not-allowed; }
.btn.primary { background: #2563eb; border-color: #2563eb; color: #fff; }
.btn.primary:hover:not(:disabled) { background: #1d4ed8; color: #fff; }
.btn.secondary { background: #f1f5f9; }
.btn.small { padding: 5px 9px; font-size: 12px; }
.danger-btn { border-color: #f0a3a3; color: #b42318; }
.dw-error { background: #fef3f2; border: 1px solid #fecdca; color: #b42318; padding: 10px 14px; border-radius: 8px; white-space: pre-wrap; }
.dw-error.small { margin-top: 8px; font-size: 12px; }
.dw-busy { background: #eff6ff; border: 1px solid #bfdbfe; color: #1d4ed8; padding: 8px 12px; border-radius: 8px; }
.dw-grid { display: grid; grid-template-columns: 1fr 1.2fr; gap: 16px; }
.dw-grid.two { grid-template-columns: 1.1fr .9fr; }
.dw-card { background: #fff; border: 1px solid #e2e8f0; border-radius: 14px; padding: 16px; box-shadow: 0 1px 2px rgba(15,23,42,.04); }
.dw-card h3 { margin: 0 0 12px; font-size: 16px; color: #17324d; }
.dw-kv { display: grid; grid-template-columns: 1fr 1fr; gap: 8px 14px; }
.dw-kv div { display: flex; flex-direction: column; gap: 2px; background: #f8fafc; border-radius: 8px; padding: 8px 10px; }
.dw-kv span { font-size: 12px; color: #64748b; }
.dw-kv strong { font-size: 13px; color: #1e293b; word-break: break-all; }
.dw-next { margin-top: 12px; }
.dw-next h4 { margin: 0 0 8px; font-size: 13px; color: #334155; }
.dw-next ul { margin: 0; padding-left: 18px; }
.dw-next li { margin-bottom: 10px; }
.dw-next p { margin: 3px 0; font-size: 13px; color: #334155; }
.dw-next small { color: #64748b; }
.dw-inline { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; margin-bottom: 10px; }
.dw-inline label { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: #475569; }
.dw-inline select, .dw-inline input { border: 1px solid #cbd5e1; border-radius: 7px; padding: 7px 9px; min-width: 180px; font-size: 13px; }
.dw-scope { font-size: 12px; color: #64748b; margin-bottom: 8px; }
.dw-table-wrap { overflow-x: auto; max-height: 420px; overflow-y: auto; }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th, td { border-bottom: 1px solid #e5e7eb; padding: 8px; text-align: left; vertical-align: top; }
th { position: sticky; top: 0; background: #f8fafc; color: #475569; z-index: 1; }
td small { color: #64748b; line-height: 1.4; }
tr.restricted { background: #fff7f7; }
.danger { color: #b42318 !important; }
.muted { color: #94a3b8; }
.badge { display: inline-block; border-radius: 999px; padding: 2px 8px; font-size: 11px; font-weight: 600; background: #e2e8f0; color: #334155; white-space: nowrap; }
.badge.active { background: #dbeafe; color: #1d4ed8; }
.badge.done { background: #dcfce7; color: #166534; }
.badge.revoked { background: #fee2e2; color: #991b1b; }
.quote { line-height: 1.5; margin-bottom: 6px; }
.body-cell { min-width: 260px; white-space: pre-wrap; line-height: 1.6; max-width: 520px; }
.dw-manual { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.dw-invariants { margin-top: 12px; border-radius: 10px; padding: 10px 12px; display: flex; flex-direction: column; gap: 4px; font-size: 13px; }
.dw-invariants.ok { background: #f0fdf4; color: #166534; border: 1px solid #bbf7d0; }
.dw-invariants.bad { background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }
.dw-invariants ul { margin: 6px 0 0; padding-left: 18px; }
.dw-log { background: #0f172a; color: #d1fae5; border-radius: 10px; padding: 12px; max-height: 220px; overflow: auto; font-size: 12px; line-height: 1.6; white-space: pre-wrap; margin: 0 0 12px; }
.dw-timeline { display: flex; flex-direction: column; gap: 8px; }
.dw-event { display: grid; grid-template-columns: 170px 180px 1fr; gap: 10px; padding: 8px 0; border-bottom: 1px dashed #e2e8f0; font-size: 12px; line-height: 1.5; }
.dw-event time { color: #64748b; }
.dw-event strong { color: #1d4ed8; }
@media (max-width: 1100px) { .dw-grid, .dw-grid.two { grid-template-columns: 1fr; } .dw-hero { flex-direction: column; } .dw-actions { justify-content: flex-start; } .dw-event { grid-template-columns: 1fr; gap: 2px; } }
</style>
