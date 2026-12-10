<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';

const props = defineProps<{id: string; name: string}>();
const emit = defineEmits<{close: []; expired: []}>();
type Source = {transport: string; ip: string; last_seen: number};
type Activity = {transport: string; status: 'recent' | 'idle' | 'never' | 'unknown';
  last_seen: number; upload_rate: number; download_rate: number};
type Snapshot = {scope: 'local'; sampled_at: number;
  online: {status: 'available' | 'disabled' | 'unavailable'; sources: Source[]; unobserved_transports: string[]};
  activity: Record<string, Activity>};
const section = ref<HTMLElement | null>(null);
const snapshot = ref<Snapshot | null>(null);
const loading = ref(false);
const message = ref('');
let request: AbortController | null = null;
let timer: ReturnType<typeof setInterval>;
let disposed = false;
const names: Record<string, string> = {
  reality: 'REALITY', websocket: 'WebSocket / TLS', hysteria2: 'Hysteria 2',
  'hysteria2-brutal': 'Hysteria 2 Brutal', vmess: 'VMess',
};
const activityLabels = {recent:'近期活跃', idle:'暂无近期流量', never:'尚无流量', unknown:'采样未知'};
const summary = computed(() => {
  if (!snapshot.value) return '';
  const {online} = snapshot.value;
  if (online.status === 'disabled') return 'Xray 尚未开启在线 IP 统计';
  if (online.status === 'unavailable') return '在线 IP 暂不可用';
  return online.sources.length ? '已观察到连接' : '当前未观察到连接';
});
function transport(tag: string) { return names[tag] ?? tag; }
function stamp(value: number) { return value > 0 ? new Date(value * 1000).toLocaleString() : '—'; }
function rate(value: number) {
  for (const [factor, unit] of [[1e9,'GB/s'],[1e6,'MB/s'],[1e3,'KB/s']] as const) {
    if (value >= factor) return `${(value / factor).toFixed(1)} ${unit}`;
  }
  return `${value.toFixed(1)} B/s`;
}
function parse(value: unknown): Snapshot {
  if (!value || typeof value !== 'object') throw new Error('invalid response');
  const data = value as Snapshot;
  if (data.scope !== 'local' || !Number.isSafeInteger(data.sampled_at) || data.sampled_at <= 0
      || !data.online || !['available','disabled','unavailable'].includes(data.online.status)
      || !Array.isArray(data.online.sources) || !Array.isArray(data.online.unobserved_transports)
      || !data.online.unobserved_transports.every(tag => typeof tag === 'string')
      || !data.online.sources.every(row => row && typeof row.transport === 'string'
        && typeof row.ip === 'string' && row.ip.length <= 45 && Number.isSafeInteger(row.last_seen))
      || !data.activity || typeof data.activity !== 'object' || Array.isArray(data.activity)
      || !Object.values(data.activity).every(row => row && typeof row.transport === 'string'
        && Object.hasOwn(activityLabels,row.status) && Number.isSafeInteger(row.last_seen)
        && Number.isFinite(row.upload_rate) && Number.isFinite(row.download_rate))) {
    throw new Error('invalid response');
  }
  return data;
}
async function refresh() {
  if (loading.value || disposed) return;
  const controller = new AbortController();
  request = controller;
  const timeout = setTimeout(() => controller.abort(), 10000);
  loading.value = true;
  try {
    const response = await fetch('/api/users/'+encodeURIComponent(props.id)+'/connections', {
      cache:'no-store',credentials:'same-origin',signal:controller.signal
    });
    if (disposed) return;
    if (response.status === 401) { emit('expired'); return; }
    if (response.status === 404) { emit('close'); return; }
    if (!response.ok) throw new Error('status unavailable');
    const current = parse(await response.json());
    if (!disposed) { snapshot.value = current; message.value = ''; }
  } catch {
    if (!disposed) { snapshot.value = null; message.value = '暂时无法读取连接状态。'; }
  } finally { clearTimeout(timeout); loading.value = false; request = null; }
}
onMounted(() => {
  section.value?.scrollIntoView?.({block: 'nearest'});
  void refresh();
  timer = setInterval(() => { void refresh(); }, 10000);
});
onUnmounted(() => { disposed = true; clearInterval(timer); request?.abort(); });
</script>

<template>
  <section ref="section" class="user-editor" aria-labelledby="user-connections-heading">
    <div class="users-heading">
      <div><h3 id="user-connections-heading">{{ name }} · 连接详情</h3><p>显示本机入口，每 10 秒刷新。</p></div>
      <div class="editor-actions"><button type="button" :disabled="loading" @click="refresh">刷新</button><button type="button" @click="emit('close')">关闭</button></div>
    </div>
    <p v-if="message" role="alert">{{ message }}</p>
    <p v-else-if="loading && !snapshot" role="status">正在读取连接状态…</p>
    <template v-if="snapshot">
      <p><strong>{{ summary }}</strong> · 采样时间 {{ stamp(snapshot.sampled_at) }}</p>
      <p v-if="snapshot.online.unobserved_transports.length">以下入口的来源 IP 未纳入统计：{{ snapshot.online.unobserved_transports.map(transport).join('、') }}。</p>
      <div v-if="snapshot.online.sources.length" class="table-wrap">
        <table><thead><tr><th>入口</th><th>来源 IP</th><th>最近建立连接</th></tr></thead>
          <tbody><tr v-for="row in snapshot.online.sources" :key="row.transport + '/' + row.ip">
            <td>{{ transport(row.transport) }}</td><td><code>{{ row.ip }}</code></td><td>{{ stamp(row.last_seen) }}</td>
          </tr></tbody>
        </table>
      </div>
      <h4>近期流量</h4>
      <div v-if="Object.keys(snapshot.activity).length" class="table-wrap">
        <table><thead><tr><th>入口</th><th>活动状态</th><th>最近流量</th><th>采样速率</th></tr></thead>
          <tbody><tr v-for="row in Object.values(snapshot.activity)" :key="row.transport">
            <td>{{ transport(row.transport) }}</td><td>{{ activityLabels[row.status] }}</td><td>{{ stamp(row.last_seen) }}</td>
            <td>{{ row.status === 'unknown' ? '未知' : '↑ '+rate(row.upload_rate)+' / ↓ '+rate(row.download_rate) }}</td>
          </tr></tbody>
        </table>
      </div>
      <p v-else>暂无本机流量采样。</p>
    </template>
  </section>
</template>
