from pathlib import Path
import json,hashlib,gzip
r=Path('/var/www/html/perf/ipc-rpc-blocking-20261111');d=json.loads((r/'adaptive-c32-summary.json').read_text());assert d['cases']==72 and d['errors']==0 and len(d['rows'])==24
p=r/'index.html';s=p.read_text();assert 'id="adaptive-c32"' not in s
variants=['poll','spin20-sleep1','server-spin20-sleep1'];labels={'poll':'纯轮询','spin20-sleep1':'双端短休眠','server-spin20-sleep1':'仅服务端短休眠'}
lines=[]
for family in ['boost','iox']:
 for variant in variants:
  row=next(x for x in d['rows'] if x['family']==family and x['variant']==variant and x['profile']=='paced');m=row['metrics']
  lines.append(f"<tr><td>{'Boost' if family=='boost' else 'iceoryx2'}</td><td>{labels[variant]}</td><td>{m['cores']['median']:.3f}</td><td>{m['p99_us']['median']:g}</td><td>{m['p999_us']['median']:g}</td><td>{m['scheduled_p99_us']['median']:g}</td><td>{m['scheduled_p999_us']['median']:g} ({m['scheduled_p999_us']['min']:g}–{m['scheduled_p999_us']['max']:g})</td></tr>")
def metric(f,v,k):return next(x['metrics'][k]['median'] for x in d['rows'] if x['family']==f and x['variant']==v and x['profile']=='paced')
block=f'''<h4 id="adaptive-c32">补测 C32：每端 1 个 worker、32 个并发通道</h4>
<p>新增 <strong>72 轮、{d['success']:,} 次正确完整回显、0 错误</strong>，退让实验累计 138 轮正式测试。两库 × 纯轮询/双端短休眠/仅服务端短休眠 × 空闲/1000 次每秒/满载/突发 × 三轮。消息 64 B；paced 每轮 10 s，其他负载每轮 2 s，预热 1 s；与 C1/C128 相同二进制、CPU 亲和范围和统计口径。C32 是并发通道数，收发 worker 仍为每端 1 个。</p>
<p>下表为 1000 Echo/s 场景的三轮中位数，括号为三轮范围。计划至完成包含发送迟到；完整四种负载见下方大表。C32 是后续独立批次，不把它与历史 C1/C128 当作同步交错测试。</p>
<div class="table-scroll"><table><thead><tr><th>库</th><th>策略</th><th>两端 CPU 核</th><th>RTT P99 µs</th><th>RTT P999 µs</th><th>计划至完成 P99 µs</th><th>计划至完成 P999 µs（范围）</th></tr></thead><tbody>{''.join(lines)}</tbody></table></div>
<p>在这个 C32 限速场景，双端短休眠相对纯轮询节省 Boost / iceoryx2 两端 CPU 约 <strong>{100*(1-metric('boost','spin20-sleep1','cores')/metric('boost','poll','cores')):.1f}% / {100*(1-metric('iox','spin20-sleep1','cores')/metric('iox','poll','cores')):.1f}%</strong>，RTT P99 为 <strong>{metric('boost','spin20-sleep1','p99_us'):g} / {metric('iox','spin20-sleep1','p99_us'):g} µs</strong>。计入发送迟到后，P99 为 <strong>{metric('boost','spin20-sleep1','scheduled_p99_us'):g} / {metric('iox','spin20-sleep1','scheduled_p99_us'):g} µs</strong>，P999 为 <strong>{metric('boost','spin20-sleep1','scheduled_p999_us'):g} / {metric('iox','spin20-sleep1','scheduled_p999_us'):g} µs</strong>。相比此前 C128，更接近 20 µs 目标；仍需区分 RTT 与计划至完成，也不把三轮短测当作长期尾延迟保证。</p>
<p>满载时三种策略两端 CPU 仍约 1.97–1.98 核，退让不会把持续工作成本消除；节省主要发生在空扫描阶段。突发负载下也并非一律更快：iceoryx2 双端短休眠 P99 为 89 µs，纯轮询为 67 µs，需结合完整负载表判断。</p>
<p><a href="./adaptive-c32-summary.json">C32 原始汇总与逐轮哈希</a> · <a href="./adaptive-c32-comparison.png" download>C32 对比 PNG</a> · <a href="./adaptive-c32-comparison.svg" download>SVG</a>。原始数据：<code>tiantiyun-80c128g:/opt/rpc-ipc-validation-20261111/adaptive-c32-*-v1/</code>。</p>
'''
s=s.replace('<h3 id="adaptive">新增：让出时间片，能否保持约 20 µs？</h3>','<h3 id="adaptive">新增：让出时间片，能否保持约 20 µs？</h3>'+block,1)
s=s.replace('该配置只补测了 C128 的 1000/s，不代表其他负载也有相同收益。','此前这一批仅补测 C128 的 1000/s；新增 C32 四种负载结果见本节上方，不外推其他未测场景。')
s=s.replace('原默认行为不改。</strong>','原默认行为不改；此判断对应原 C1/C128 批次，新增 C32 的分位数与范围单列如上。</strong>')
s=s.replace('<div class="plots"><figure><div class="plot" id="adaptive-rtt">','<div class="controls"><label for="adaptive-concurrency">退让图并发度</label><select id="adaptive-concurrency"><option value="32" selected>C32</option><option value="1">C1</option><option value="128">C128</option><option value="all">全部已测点</option></select><span>只筛选下方两张散点图，完整负载表保留所有结果。</span></div><div class="plots"><figure><div class="plot" id="adaptive-rtt">',1)
s=s.replace('paced 每轮 10 s（含服务端单独退让的 6 轮）','paced 每轮 10 s（原批次与新增 C32 分批执行）')
s=s.replace('./adaptive-report.js?v=20261111-2','./adaptive-c32-report.js?v=20261111-2').replace('<strong>426</strong>','<strong>498</strong>').replace('430,782,629</strong>',f"{430782629+d['success']:,}</strong>")
p.write_text(s)
if Path(str(p)+'.gz').exists():Path(str(p)+'.gz').write_bytes(gzip.compress(p.read_bytes(),mtime=0))
(r/'SHA256SUMS').write_text(''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.name+'\n' for f in sorted(r.iterdir()) if f.is_file() and f.name!='SHA256SUMS' and not f.name.endswith('.gz')))
