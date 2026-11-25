#!/usr/bin/env python3
"""Run on canonical xqyun checkout after the separate 120-case sweep passes."""
from pathlib import Path
import json,hashlib,gzip
root=Path('/var/www/html/perf/ipc-rpc-blocking-20261111')
s=json.loads((root/'single-poll-summary.json').read_text());old=json.loads((root/'summary.json').read_text())
assert s['cases']==120 and s['errors']==0 and old['cases']==240
assert len(s['rows'])==40 and all(r['workers']==1 for r in s['rows'])
def v(e,k):return next(r['metrics'][k]['median'] for r in s['rows'] if r['engine']==e and r['profile']=='paced' and r['concurrency']==128)
p=root/'index.html';t=p.read_text();assert 'id="single-worker"' not in t
block=f'''<h3 id="single-worker">新增：每端 1 个线程直接轮询</h3>
<p>新增 120 轮、{s['success']:,} 次完整回显、0 错误。通过 <code>--workers 1</code> 配置两端各一个 worker，由该线程直接扫描全部 lane、收发和全量校验；没有转交给另一个阻塞 worker。主线程仍负责控制，进程实际各 2 个线程。两端合计约 2 核预算，不是整个链路共用 1 核。</p>
<p>64 B、C128、实际 1000 Echo/s，Boost / iceoryx2 单线程轮询 CPU 为 <strong>{v('boost-poll','cores'):.3f} / {v('iox-poll','cores'):.3f} 核</strong>，P99 为 <strong>{v('boost-poll','p99_us'):g} / {v('iox-poll','p99_us'):g} µs</strong>，P999 为 <strong>{v('boost-poll','p999_us'):g} / {v('iox-poll','p999_us'):g} µs</strong>。这验证了用常驻轮询 CPU 换取低尾延迟的方案；满载下单线程会串行扫描更多通道，需结合下方并发曲线判断吞吐及排队代价。</p>
<p>单线程不保证所有负载下 P99 更低：本次 C128、10% 突发负载，Boost / iceoryx2 单线程轮询 P99 为 <strong>62 / 286 µs</strong>，4T 阻塞为 <strong>53 / 222 µs</strong>；实际吞吐分别为 185,457 / 46,568 与 209,219 / 56,275 Echo/s。降低 worker 数会减少处理能力，必须结合实际吞吐、CPU 和尾延迟判断。</p>
<p class="note">图中 1T/4T 为每端配置的 worker 上限，实际为 min(workers, lanes)，所以 C1 两组均只有 1 个 worker。1T 是后续独立三轮测试，4T 对照沿用原 240 轮，二进制相同、CPU 亲和范围相同，非交错重跑；差异可能包含运行时环境波动。主线程与资源采样开销计入 CPU。固定 NUMA 内允许的 4 个 CPU 不等于单线程同时占 4 核。</p>
<p><a href="./single-poll-summary.json" download>新增 120 轮数据与 SHA256</a> · <a href="./single-poll-comparison.png" download>单线程对比 PNG</a> · <a href="./single-poll-comparison.svg" download>SVG</a></p>
<pre>IPC_WAIT_MODE=poll ./ipc-boost-blocking NAME LANES server --workers 1
IPC_WAIT_MODE=poll ./ipc-boost-blocking NAME LANES client --workers 1 --concurrency LANES
# iceoryx2 同样使用 ipc-iox-blocking；两端 worker 数必须一致。
# Python 驱动：run_blocking.py --workers 1 --engines boost-poll,iox-poll ...</pre>
'''
t=t.replace('<h2 id="design">',block+'<h2 id="design">',1)
t=t.replace('<strong>240</strong>','<strong>360</strong>').replace(f"{old['success']:,}</strong>",f"{old['success']+s['success']:,}</strong>")
t=t.replace('<strong>4 / 4</strong>','<strong>1 / 4</strong>').replace('两端各最多 4 个 worker · 无每 lane 一线程','每端 worker 数可配 · 无每 lane 一线程')
t=t.replace('Boost MQ 与 iceoryx2 C++ 新增阻塞通知实现，和同一驱动的轮询模式对照。','Boost MQ 与 iceoryx2 C++：可配置单线程轮询、4 线程轮询和阻塞通知对照。')
t=t.replace('./blocking-report.js?v=20261111-2','./single-poll-report.js?v=20261111-single1')
t=t.replace('./report.css"','./report.css?v=20261111-single1"')
t=t.replace('<h2 id="validation">','<p>新增单线程原始证据：<code>tiantiyun-80c128g:/opt/rpc-ipc-validation-20261111/single-poll-v1/</code>。相同 payload、并发、预热和观察时长，新增 full 96 轮、idle 6 轮、paced 12 轮、burst 6 轮；配置与实际线程数逐轮校验。</p><h2 id="validation">')
p.write_text(t)
if Path(str(p)+'.gz').exists():Path(str(p)+'.gz').write_bytes(gzip.compress(p.read_bytes(),mtime=0))
css=root/'report.css';css.write_text(css.read_text()+'\n/* Six-series comparison needs room for legends on narrow screens. */\n.ipc-report .plot { height: 430px; }\n')
files=[f for f in sorted(root.iterdir()) if f.is_file() and f.name!='SHA256SUMS' and not f.name.endswith('.gz')]
(root/'SHA256SUMS').write_text(''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.name+'\n' for f in files))
