import html,json,statistics
from pathlib import Path
from .engine import write
from .compare import snapshot

REPORTS=[('五库 IPC / RPC 对比','https://yche.me/perf/ipc-rpc-comparison-20261111/index.html'),('阻塞、轮询和退让实验','https://yche.me/perf/ipc-rpc-blocking-20261111/index.html'),('RPC framework lab','https://yche.me/perf/rpc-framework-lab-20261107/index.html')]

def summarize(dataset):
 groups={}
 for row in dataset['records']:
  key=json.dumps([row['experiment'],row['runner'],row['dimensions']],sort_keys=True)
  groups.setdefault(key,[]).append(row)
 out=[]
 for rs in groups.values():
  metrics={}
  for k in sorted(set().union(*(r['metrics'] for r in rs))):
   values=[r['metrics'].get(k) for r in rs]
   # Missing metrics stay absent; never turn unmeasured CPU into zero.
   metrics[k]=None if any(v is None for v in values) else {'median':statistics.median(values),'min':min(values),'max':max(values)}
  first=rs[0];out.append({'experiment':first['experiment'],'runner':first['runner'],'dimensions':first['dimensions'],'runs':len(rs),'metrics':metrics,'samples':sum(r['success'] for r in rs),'tail_warning':min(r['success'] for r in rs)<10000,'raw_files':[r['raw_file'] for r in rs]})
 return {'schema_version':1,'name':dataset['name'],'status':dataset['status'],'case_count':len(dataset['records']),'groups':out,'aggregation':'Median of per-run quantiles, not pooled quantiles. Grouped by experiment and complete measurement dimensions.'}


def report(out):
 out=Path(out);dataset=json.loads((out/'dataset.json').read_text());s=summarize(dataset);write(out/'summary.json',s)
 manifest=json.loads((out/'manifest.json').read_text())
 leaderboard=snapshot(out,dataset,manifest)
 write(out/'leaderboard.json',leaderboard)
 s['leaderboard']=leaderboard
 payload=json.dumps(s,ensure_ascii=False,allow_nan=False).replace('<','\\u003c')
 title=html.escape(s['name']);status=html.escape(s['status']);links=' · '.join(f'<a href="{url}">{html.escape(label)}</a>' for label,url in REPORTS)
 text=PAGE.replace('__TITLE__',title).replace('__STATUS__',status).replace('__CASES__',str(s['case_count'])).replace('__HOST__',html.escape(manifest.get('host','unknown'))).replace('__LINKS__',links).replace('__DATA__',payload)
 (out/'index.html').write_text(text)
 return out/'index.html'

PAGE=r'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>__TITLE__</title><style>
*{box-sizing:border-box}body{font:14px/1.8 "Microsoft YaHei",sans-serif;color:#25333d;margin:0;background:#fff}header{position:sticky;top:0;background:#f5f8f3;border-bottom:1px solid #dce3d7;padding:10px 20px;z-index:2}header a{margin-right:14px}main{max-width:1200px;margin:auto;padding:22px}h1{font-size:28px}h2{font-size:22px;scroll-margin-top:70px;border-bottom:1px solid #ddd}a{color:#287cb5;overflow-wrap:anywhere}.note{background:#faf9ef;padding:12px;border-left:3px solid #b7a310}.controls{display:flex;flex-wrap:wrap;gap:12px;padding:12px;background:#f4f6f7}select{font:inherit;max-width:220px;padding:4px}svg{width:100%;height:380px}figure{margin:15px 0}figcaption{text-align:center;color:#64727d}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;min-width:950px}th,td{border-bottom:1px solid #ddd;padding:8px;text-align:left}pre{overflow:auto;background:#f5f5f5;padding:12px}.legend{display:flex;flex-wrap:wrap;gap:14px}.badge{font-weight:bold;color:#42662b}.failed{color:#b33424}@media(max-width:600px){main{padding:14px}header{position:static}svg{height:330px}h1{font-size:23px}}
</style></head><body><header><a href="#overview">概览</a><a href="#config">配置</a><a href="#charts">图表</a><a href="#results">结果</a><a href="#evidence">证据</a><a href="#limits">边界</a></header><main>
<h1>__TITLE__</h1><h2 id="overview">1 运行概览</h2><p>状态：<span id="status" class="badge">__STATUS__</span> · 主机：__HOST__ · 已校验轮次：__CASES__</p><p>历史报告：__LINKS__</p><p class="note">失败运行仅展示已完成的部分结果；不能据此声称整个实验通过。历史网页为背景材料，不自动混入本次数字。</p>
<h2 id="config">2 配置与执行计划</h2><p><a href="config.resolved.json">解析后的配置</a> · <a href="plan.json">完整 argv / 计划轮次</a> · <a href="manifest.json">状态、主机、Git 与文件哈希</a></p>
<h2 id="charts">3 性能随并发变化</h2><div class="controls"><label>实验 <select id="experiment"></select></label><label>负载 <select id="profile"></select></label><label>Payload <select id="payload"></select></label><label>指标 <select id="metric"><option value="p99_us">P99 µs</option><option value="p999_us">P999 µs</option><option value="rps">Echo/s</option><option value="cores">两端 CPU 核</option><option value="scheduled_p99_us">计划至完成 P99 µs</option><option value="scheduled_p999_us">计划至完成 P999 µs</option></select></label><label>纵轴 <select id="scale"><option value="linear">线性</option><option value="log">对数</option></select></label></div><figure><svg id="chart" viewBox="0 0 1000 380" role="img" aria-label="benchmark chart"></svg><figcaption id="caption">重复实验显示逐轮指标的中位数；点提示显示范围。</figcaption></figure><div class="legend" id="legend"></div>
<h2 id="results">4 全部结果</h2><div class="scroll"><table><thead><tr><th>实验</th><th>实现/策略</th><th>负载</th><th>Payload</th><th>C</th><th>轮次</th><th>RPS</th><th>P99 µs</th><th>P999 µs</th><th>CPU 核</th><th>样本</th></tr></thead><tbody id="rows"></tbody></table></div>
<h3 id="leaderboard">同输入排行榜</h3><p id="ranking-status"></p>
<div class="controls" id="ranking-controls">
<label>输入与资源 <select id="ranking-cohort"></select></label>
<label>指标 <select id="ranking-metric"></select></label>
<label>版本或实现 <input id="ranking-version" type="search" placeholder="名称、版本或 SHA"></label>
</div><p id="ranking-context"></p>
<div class="scroll"><table><thead><tr><th>排名</th><th>实现</th><th>版本 / 二进制</th><th>UTC</th><th>中位数</th><th>逐轮范围</th><th>有效轮次</th><th>资格</th><th>原始证据</th></tr></thead><tbody id="ranking-rows"></tbody></table></div>
<p id="ranking-pareto"></p><p id="matrix-note"></p>
<div class="scroll"><table><thead><tr><th>实现 / 版本</th><th>有效 / 计划输入</th><th>胜 / 平 / 负 / 重叠</th><th>相对基线倍率</th></tr></thead><tbody id="matrix-rows"></tbody></table></div>
<h2 id="evidence">5 原始证据</h2><p><a href="dataset.json">逐轮标准化数据</a> · <a href="summary.json">分组统计</a> · <a href="leaderboard.json">排名快照</a>。每条记录保留 raw_file、SHA256 与测量口径；源日志在各实验目录的 runner.log，原生 runner 输出在 raw/ 下。</p>
<h2 id="limits">6 可比性与验证边界</h2><ul><li>按实验、实现、负载、并发、worker、直方图版本和 CPU 窗口分组。不会跨窗口/版本池化分位数。</li><li>CPU 核数按两端 cgroup CPU 时间除以对应采样时长。缺少采样时长的历史结果显示“—”。</li><li>† 表示至少一轮少于 10000 样本；P999 尚不足约10个尾部观察值。多个短轮不等于长期可靠性验证。</li><li>本工具复用既有 Linux runner，不包含自动部署、编译、服务端网页执行、故障恢复或全机独占保证。host/user 锁只防止本工具自身重叠。</li><li>run 不自动发布到现网。确认结果后，按已有 wb-html-publish 流程发布报告和证据。</li></ul>
</main><script id="data" type="application/json">__DATA__</script><script>
const data=JSON.parse(document.getElementById('data').textContent),groups=data.groups;
const el=id=>document.getElementById(id),fmt=n=>n==null?'—':Number(n).toLocaleString('en-US',{maximumFractionDigits:3});
if(data.status!=='complete')el('status').className='failed';
function label(g){const d=g.dimensions;return [d.engine||d.framework,d.variant,d.caller,d.workers!=null?'w'+d.workers:'',d.depth!=null?'depth'+d.depth:'',d.pipeline_depth!=null?'depth'+d.pipeline_depth:'',d.handler_us?'handler'+d.handler_us:'',d.histogram_schema,d.cpu_window].filter(x=>x!==undefined&&x!=='').join(' / ');}
function options(id,values){const s=el(id);s.replaceChildren();for(const x of [...new Set(values)]){const o=document.createElement('option');o.value=String(x);o.textContent=String(x);s.append(o);}}
options('experiment',groups.map(g=>g.experiment));
function selected(){return groups.filter(g=>g.experiment===el('experiment').value&&String(g.dimensions.profile)===el('profile').value&&String(g.dimensions.payload)===el('payload').value);}
function updateProfiles(){const gs=groups.filter(g=>g.experiment===el('experiment').value);options('profile',gs.map(g=>g.dimensions.profile));updatePayloads();}
function updatePayloads(){options('payload',groups.filter(g=>g.experiment===el('experiment').value&&String(g.dimensions.profile)===el('profile').value).map(g=>g.dimensions.payload));draw();}
const ns='http://www.w3.org/2000/svg';function node(tag,attrs,text){const e=document.createElementNS(ns,tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,String(v));if(text!=null)e.textContent=text;return e;}
function draw(){const svg=el('chart'),width=Math.max(340,svg.clientWidth),right=width-25;svg.setAttribute('viewBox',`0 0 ${width} 380`);svg.replaceChildren();el('legend').replaceChildren();const key=el('metric').value,log=el('scale').value==='log';const gs=selected().filter(g=>g.metrics[key]&&(!log||g.metrics[key].median>0));if(!gs.length){svg.append(node('text',{x:40,y:50},'该口径没有可绘制数据；缺失值不按0处理。'));return;}const xs=[...new Set(gs.map(g=>g.dimensions.concurrency??g.dimensions.logical_concurrency))].sort((a,b)=>a-b);const ys=gs.map(g=>g.metrics[key].median);let lo=log?Math.log10(Math.min(...ys)):0,hi=log?Math.log10(Math.max(...ys)):Math.max(...ys)*1.1;if(hi<=lo)hi=lo+1;const px=x=>85+(xs.length===1?.5:xs.indexOf(x)/(xs.length-1))*(right-85),py=y=>320-((log?Math.log10(y):y)-lo)/(hi-lo)*270;svg.append(node('path',{d:`M85 35V320H${right}`,fill:'none',stroke:'#65727b'}));for(let i=0;i<5;i++){const v=lo+(hi-lo)*i/4,y=320-i*67.5;svg.append(node('line',{x1:85,x2:right,y1:y,y2:y,stroke:'#e5e8eb'}));svg.append(node('text',{x:75,y:y+4,'text-anchor':'end','font-size':12},fmt(log?10**v:v)));}for(const x of xs)svg.append(node('text',{x:px(x),y:345,'text-anchor':'middle'},'C'+x));const series=new Map();for(const g of gs){const k=label(g);if(!series.has(k))series.set(k,[]);series.get(k).push(g);}const colors=['#568b3b','#287cb5','#d65b34','#8756a3','#96710c','#248b8a'];let i=0;for(const[name,items]of series){const color=colors[i++%colors.length];items.sort((a,b)=>(a.dimensions.concurrency??a.dimensions.logical_concurrency)-(b.dimensions.concurrency??b.dimensions.logical_concurrency));const points=items.map(g=>[px(g.dimensions.concurrency??g.dimensions.logical_concurrency),py(g.metrics[key].median)]);svg.append(node('polyline',{points:points.map(p=>p.join(',')).join(' '),fill:'none',stroke:color,'stroke-width':2}));items.forEach((g,j)=>{const circle=node('circle',{cx:points[j][0],cy:points[j][1],r:5,fill:color});circle.append(node('title',{},name+'\nmedian '+fmt(g.metrics[key].median)+'; min–max '+fmt(g.metrics[key].min)+'–'+fmt(g.metrics[key].max)+'; runs '+g.runs));svg.append(circle);});const item=document.createElement('span');item.style.color=color;item.textContent=name;el('legend').append(item);}}
for(const g of groups){const tr=document.createElement('tr'),m=k=>g.metrics[k]?.median;for(const value of [g.experiment,label(g),g.dimensions.profile,g.dimensions.payload,g.dimensions.concurrency??g.dimensions.logical_concurrency,g.runs,fmt(m('rps')),fmt(m('p99_us')),fmt(m('p999_us'))+(g.tail_warning?' †':''),fmt(m('cores')),fmt(g.samples)]){const td=document.createElement('td');td.textContent=String(value??'—');tr.append(td);}el('rows').append(tr);}
el('experiment').addEventListener('change',updateProfiles);el('profile').addEventListener('change',updatePayloads);el('payload').addEventListener('change',draw);el('metric').addEventListener('change',draw);el('scale').addEventListener('change',draw);window.addEventListener('resize',draw);updateProfiles();window.benchmarkReport={data,ready:true};
const ranking=data.leaderboard,cohorts=ranking.cohorts;
const metricNames={p99_us:'P99 µs',p999_us:'P999 µs',rps:'Echo/s',cores:'两端 CPU 核',
 cpu_us_per_request:'CPU µs / 成功请求',pss_mib:'两端 PSS MiB',rss_mib:'两端 RSS MiB',cores_at_p99_slo:'达到 P99 门槛时的 CPU 核'};
const reasons={run_incomplete:'运行未完成',comparison_contract_unavailable:'历史结果缺少可比性契约',
 repeats_insufficient:'轮次不足',tail_samples_insufficient:'尾部样本不足',metric_unavailable:'未测',
 p99_slo_exceeded:'至少一轮超出 P99 门槛',idle_no_requests:'空闲场景无请求',
 round_sets_differ:'轮次集合不同',duplicate_or_conflicting_candidate_round:'重复轮次或构建身份冲突'};
function cells(tbody, values) {
 const tr=document.createElement('tr');
 for(const value of values){const td=document.createElement('td');
  if(value instanceof Node)td.append(value);else td.textContent=String(value??'—');tr.append(td);}
 tbody.append(tr);
}
function linksFor(candidate){
 const container=document.createElement('span');
 for(const run of candidate.runs){
  if(run.raw_file.startsWith('/')||run.raw_file.split('/').includes('..'))continue;
  const link=document.createElement('a');
  link.href='./'+run.raw_file.split('/').map(encodeURIComponent).join('/');
  link.textContent='r'+run.repeat;link.title=run.raw_sha256;
  container.append(link,' ');
 }return container;
}
function buildLabel(build){return [build.revision,build.binary_sha256.slice(0,12)].filter(Boolean).join(' · ');}
function updateRanking(){
 const cohort=cohorts.find(group=>group.cohort_id===el('ranking-cohort').value);
 if(!cohort)return;
 const metric=el('ranking-metric').value,query=el('ranking-version').value.trim().toLowerCase();
 const common=cohort.key.common;
 el('ranking-context').textContent=[
  common.runner,common.profile,common.payload+' B', 'C'+common.concurrency,common.workers+' worker',
  'CPU '+common.server_cpus.join(',')+' / '+common.client_cpus.join(','),
  '预热 '+common.warmup_s+'s · 测量 '+common.measurement_s+'s',
  cohort.paired_order?'同实验内轮次':'同批次的不同实验顺序执行',
  metric==='cores_at_p99_slo'?'各轮 P99 ≤ '+ranking.policy.p99_slo_us+'µs':''
 ].filter(Boolean).join(' · ');
 const tbody=el('ranking-rows');tbody.replaceChildren();
 for(const candidate of [...cohort.candidates].sort((a,b)=>(a.metrics[metric].rank??Infinity)-(b.metrics[metric].rank??Infinity))){
  const build=candidate.build,value=candidate.metrics[metric],stats=value.stats;
  if(query&&!([candidate.label,build.revision,build.binary_sha256].join(' ').toLowerCase().includes(query)))continue;
  const qualification=value.reasons.length?value.reasons.map(x=>reasons[x]??x).join(' / '):
   (value.rank!==1&&value.overlaps_best_range?'与领跑范围重叠':'有效');
  const time=candidate.runs[0].started_utc;
  cells(tbody,[value.rank,candidate.label,buildLabel(build),time,fmt(stats?.median),
   stats?fmt(stats.min)+'–'+fmt(stats.max):'—',String(stats?.runs.length??0)+' / '+candidate.runs.length,
   qualification,linksFor(candidate)]);
 }
 el('ranking-pareto').textContent='Pareto 前沿 · '+(cohort.candidates
  .filter(c=>cohort.pareto.includes(c.id)).map(c=>c.label+' '+buildLabel(c.build)).join(' / ')||'指标未齐');
 const matrix=ranking.matrices.find(item=>item.comparison_set===cohort.key.comparison_set);
 const matrixRows=el('matrix-rows');matrixRows.replaceChildren();
 el('matrix-note').textContent='输入集汇总 · '+(cohort.baseline?'各 case 相对预声明基线的等权几何均值':'基线未声明、缺失或有多个版本');
 for(const row of (matrix?.metrics[metric]??[])){
  const candidate=cohorts.flatMap(c=>c.candidates).find(c=>c.id===row.candidate_id);
  if(query&&!([candidate.label,candidate.build.revision,candidate.build.binary_sha256].join(' ').toLowerCase().includes(query)))continue;
  cells(matrixRows,[candidate.label+' '+buildLabel(candidate.build),row.valid_cases+' / '+row.planned_cases,
   [row.wins,row.ties,row.losses,row.overlapping].join(' / '),fmt(row.geometric_mean_factor)]);
 }
}
el('ranking-status').textContent=cohorts.length?
 '按同输入、环境、测量契约与资源预算分组。数值接近或逐轮范围重叠时请结合波动判断。':
 ranking.exclusions.map(item=>reasons[item.reason]??item.reason).join(' · ');
el('ranking-controls').hidden=!cohorts.length;
for(const cohort of [...cohorts].sort((a,b)=>a.input_id.localeCompare(b.input_id,undefined,{numeric:true}))){
 const common=cohort.key.common,option=document.createElement('option');
 option.value=cohort.cohort_id;
 option.textContent=cohort.key.comparison_set+' · '+common.profile+' · '+common.payload+' B · C'+common.concurrency+' · w'+common.workers;
 el('ranking-cohort').append(option);
}
for(const [key,title] of Object.entries(metricNames)){
 const option=document.createElement('option');option.value=key;option.textContent=title;
 el('ranking-metric').append(option);
}
for(const key of ['ranking-cohort','ranking-metric','ranking-version'])el(key).addEventListener('input',updateRanking);
updateRanking();
</script></body></html>'''
