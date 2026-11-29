#!/usr/bin/env python3
"""Generate new canonical page on xqyun after all blocking runs pass."""
import argparse,json,shutil,html
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('summary',type=Path);p.add_argument('assets',type=Path);p.add_argument('output',type=Path);a=p.parse_args()
d=json.loads(a.summary.read_text());assert d['schema']=='ipc-blocking-v1' and d['cases']==240 and d['errors']==0 and len(d['rows'])==80
checks=json.loads((a.assets/'checks.json').read_text());assert len(checks)==6
race=json.loads((a.assets/'race.json').read_text());assert race['cases']==4 and race['errors']==0
def value(e,p,n,c,k):return next(r['metrics'][k]['median'] for r in d['rows'] if (r['engine'],r['profile'],r['payload'],r['concurrency'])==(e,p,n,c))
def f(id,label):return f'<figure><div class="plot" id="{id}"></div><figcaption>{label}</figcaption></figure>'
title='阻塞 IPC 实测：省下空闲 CPU，尾延迟付出多少'
body=f'''<main class="content-area ipc-report">
<header><p class="eyebrow">ADDITIONAL IMPLEMENTATION · BLOCKING IPC · 2026-11-11</p><h1>{title}</h1><p class="lead">Boost MQ 与 iceoryx2 C++ 新增阻塞通知实现，和同一驱动的轮询模式对照。原五库轮询实现、二进制和数据保留不变。</p>
<div class="facts"><div class="fact"><strong>240</strong><span>正式轮次 · 每配置 3 次</span></div><div class="fact"><strong>{d['success']:,}</strong><span>正确完整 Echo · 0 请求错误</span></div><div class="fact"><strong>4 / 4</strong><span>两端各最多 4 个 worker · 无每 lane 一线程</span></div></div></header>
<p><a href="../ipc-rpc-comparison-20261111/index.html">返回原五库 payload / 并发对比</a> · <a href="./summary.json" download>下载本页数据与逐轮 SHA256</a> · <a href="./blocking-comparison.png" download>对比图 PNG</a> · <a href="./blocking-comparison.svg" download>SVG</a></p><p id="load-error"></p>
<h2 id="findings">1 结论：空闲可以不占满核</h2>
<p>128 lane 空闲时，Boost 两端合计 CPU 从轮询的 <strong>{value('boost-poll','idle',64,128,'cores'):.3f} 核</strong>降至阻塞的 <strong>{value('boost-block','idle',64,128,'cores'):.6f} 核</strong>；iceoryx2 从 <strong>{value('iox-poll','idle',64,128,'cores'):.3f} 核</strong>降至 <strong>{value('iox-block','idle',64,128,'cores'):.6f} 核</strong>。1 核表示一个逻辑 CPU 的满负荷时间；这里双方未共用 SMT sibling。</p>
<p>目标 1000 Echo/s、64 B、C128 时，阻塞版 Boost / iceoryx2 的两端 CPU 中位数为 <strong>{value('boost-block','paced',64,128,'cores'):.3f} / {value('iox-block','paced',64,128,'cores'):.3f} 核</strong>，P99 为 <strong>{value('boost-block','paced',64,128,'p99_us'):g} / {value('iox-block','paced',64,128,'p99_us'):g} µs</strong>。低负载的节省不能直接推断成满载时仍几乎不耗 CPU。</p>
<p>持续负载、64 B、C1 时，Boost 轮询 / 阻塞 P99 为 <strong>{value('boost-poll','full',64,1,'p99_us'):g} / {value('boost-block','full',64,1,'p99_us'):g} µs</strong>，iceoryx2 为 <strong>{value('iox-poll','full',64,1,'p99_us'):g} / {value('iox-block','full',64,1,'p99_us'):g} µs</strong>。通知、等待与线程唤醒确实需要付出成本，不能把原忙轮询曲线当成阻塞模式的承诺。</p>
<p>大消息单独看：1 MiB、C8 时，iceoryx2 轮询 / 阻塞吞吐为 <strong>{value('iox-poll','full',1048576,8,'rps'):,.0f} / {value('iox-block','full',1048576,8,'rps'):,.0f} Echo/s</strong>，P99 为 <strong>{value('iox-poll','full',1048576,8,'p99_us'):g} / {value('iox-block','full',1048576,8,'p99_us'):g} µs</strong>。阻塞与轮询的差距随消息大小和并发变化。</p>
<p class="note">这是新增的、经过运行验证的等待/通知适配器。匹配轮询对照使用同一份新驱动和对象布局，但不发通知、不阻塞；没有把旧报告的数据混进本页。当前仍是一对 client/server 进程，不等于已完成生产 RPC 的鉴权、多客户端路由、崩溃恢复和长时可靠性验收。</p>
<h2 id="design">2 新增实现：数据通道与通知分开</h2>
<div class="table-scroll"><table><thead><tr><th>实现</th><th>数据通道</th><th>阻塞和通知</th><th>正确性要点</th></tr></thead><tbody>
<tr><td>ipc-boost-blocking</td><td>沿用每 lane 两个 message_queue，容量 1、最大 1 MiB</td><td>每 worker 每方向一个容量 1、消息 1 B 的通知队列；timed_receive 阻塞；满通知队列合并后续通知</td><td>先发布数据再发通知；通知不作为消息计数；先清通知、再扫该 worker 全部 lane，最后等待</td></tr>
<tr><td>ipc-iox-blocking</td><td>沿用 C++ request-response、动态 Slice、每 lane 独立 Node/service</td><td>每 worker 每方向一个 Event service，Listener::timed_wait 阻塞，Notifier 唤醒；本轮无需多 Listener 的 WaitSet</td><td>同样先清事件再扫数据；请求/响应分方向；独立 shutdown Notifier 唤醒本端 worker</td></tr></tbody></table></div>
<p>清通知发生在扫描之前：如果消息早已到达，扫描会找到它；如果消息在扫描期间或之后到达，随后的通知会留给等待调用。这避免“判空后清掉新通知再入睡”的丢唤醒窗口。唤醒后扫描该 worker 的全部 lane，不阻塞在其中一条空数据队列上。</p>
<p>固定 iceoryx2 版本的 Event 推荐实现是 <a href="https://github.com/eclipse-iceoryx/iceoryx2/blob/6d0334061cd2f1494fee9c1661b1dc13f3caea55/iceoryx2-cal/src/event/recommended.rs">UnixDatagramShmCountingBitSet</a>：Unix domain datagram 用于唤醒，事件状态和本测试的数据通道使用共享内存。阻塞版因此增加了通知与内核等待路径，不能视为纯用户态轮询的零成本替换。本轮没有单独量化各系统调用或调度阶段的耗时。</p>
<p>并发 128 时仍为每端 4 个 worker 加主线程。每 lane 最多一个在途请求，前 16 B 为 lane ID/序号，客户端全量比较。两端完整 Echo 的应用复制不变；Rust 仅是 iceoryx2 核心的构建依赖，新增驱动是 C++。</p>
<p>服务端等待上限 1 s，正常退出显式唤醒；客户端等待取下一次发送、阶段结束和最早请求超时的期限；没有在途响应时用 steady_clock 的 sleep_until 等待本地发送时刻，有在途响应时等待通知。初版将接收超时同时用于发送节拍，出现实际速率低于目标；修正本地定时后重新测量，探索轮不进入图表。Boost 绝对等待使用 system_clock，统计使用 steady_clock；系统时钟跳变与持有非 robust 锁时的进程故障仍不在已验证范围。</p>
<h2 id="load">3 空闲、低请求率和突发</h2>
<p>以下均为 64 B。空闲：C128、预热 1 s 后观察 3 s、不发请求；paced：C1/C128，目标合计 1000/s、观察 10 s，各 lane 错开发送，完成前不再发、按固定节拍推进、错过槽位则跳过；burst：C128，每 100 ms 中发 10 ms、休息 90 ms，观察 3 s。每种配置重复 3 次。paced 是限速闭环，RTT 从实际发起算起，不包含发起前的定时调度延误，不是开放到达率测试。</p>
<div class="plots">{f('load-cpu','图 3-1 两端 CPU 核数：空闲、低负载与突发')}{f('load-p99','图 3-2 低负载与突发的 P99 往返时延')}{f('load-p999','图 3-3 低负载与突发的 P99.9 往返时延')}</div>
<p class="note">图中是三轮指标中位数，悬停可看范围和最少单轮样本。空闲没有时延样本；部分限速或大消息 case 单轮不足 10000 样本，P999 尾部不足约 10 个观察值，不能宣称已经收敛。</p>
<p>突发是闭环负载，不同实现的实际吞吐不同；因此必须结合下表的完成数量解释 CPU，不能把少处理请求直接算成省 CPU 的效率收益。</p>
<div class="table-scroll"><table><thead><tr><th>负载</th><th>C</th><th>实现</th><th>实际 Echo/s</th><th>两端 CPU 核</th><th>P99 µs</th><th>P999 µs</th><th>最少样本/轮</th></tr></thead><tbody id="load-rows"></tbody></table></div>
<h2 id="full">4 持续负载：吞吐和尾延迟的变化</h2>
<div class="controls"><label for="payload-select">消息大小</label><select id="payload-select"><option value="64">64 B</option><option value="4096">4 KiB</option><option value="65536">64 KiB</option><option value="1048576">1 MiB</option></select><span class="small">更新并发曲线和第 5 章成本表；C1 消息大小曲线固定</span></div>
<p>持续闭环负载：4 种 payload × C1/8/32/128 × 4 个实现/模式 × 3 次；每轮预热 1 s、测量 2 s。横纵轴使用对数刻度。concurrency 是活跃 lane 数，不保证每个瞬间都满在途；RTT 不含响应完成到下一次发送间的扫描间隙。</p>
<div class="plots">{f('payload-p99','图 4-1 并发 1：P99 随消息大小变化')}{f('concurrency-rps','图 4-2 持续负载吞吐随并发变化')}{f('concurrency-p99','图 4-3 持续负载 P99 随并发变化')}{f('concurrency-p999','图 4-4 持续负载 P99.9 随并发变化')}</div>
<h2 id="cost">5 CPU、内存和线程成本</h2>
<p>CPU 为两端 cgroup v2 从 WARMUP_DONE 到客户端 flush 结果的累计时间，含约 30 ms lead-in、排空和输出，不含之后的端点析构；cores 分母用实际 CPU 窗口墙钟时间。PSS/RSS 为预热后时点采样，不是峰值。内存包括统计、校验缓冲区与通知对象；Boost 每端每 lane 初始化 1 MiB buffer，iceoryx2 每 lane 每端独立 Node。</p>
<div class="plots">{f('concurrency-cpu','图 5-1 两端 CPU 时间 / 成功 Echo')}{f('concurrency-pss','图 5-2 两端 PSS 时点合计')}</div>
<p class="small">三轮中位数；S / C 为 server / client；RSS 两端单列，不能当唯一物理内存相加。† 表示 P999 小样本；客户端退出耗时从结果 flush 到进程退出，单独显示，不混进请求时延或主 CPU 窗口。</p>
<div class="table-scroll"><table class="results-table"><thead><tr><th>实现</th><th>C</th><th>Echo/s</th><th>P50 µs</th><th>P99 µs</th><th>P999 µs</th><th>CPU 核合计</th><th>CPU µs/Echo</th><th>PSS MiB</th><th>RSS KiB S/C</th><th>线程 S/C</th><th>FD S/C</th><th>最少样本/轮</th><th>客户端退出 s</th></tr></thead><tbody id="cost-rows"></tbody></table></div>
<h2 id="validation">6 验证、复现和使用边界</h2>
<p>tiantiyun-80c128g，双路 Xeon Gold 6138、Linux 5.14、GCC 11.5 Release；server CPU 16/18/20/22，client 24/26/28/30，同 NUMA、不共用 SMT sibling。taskset 是预算而非系统独占。Boost 1.87，iceoryx2 6d0334061cd2f1494fee9c1661b1dc13f3caea55 main 快照；复用已构建的 Rust 1.89 核心。</p>
<ul><li>小消息和 1 MiB、最高 C128 的真实双进程冒烟通过；正式 240 轮无请求错误、无字节不一致，逐轮直方图样本数与成功数一致。</li>
<li>额外在数据发布与通知之间注入 200 µs 延迟，C1/C128 两库共 4 轮通过；这些刻意延迟的轮次不进入性能图。</li>
<li>两库空闲服务端均通过 SIGTERM 唤醒 worker、完成退出和同 namespace 重建。5 ms 采样粒度下 worker 停止标记约 6 ms 内观察到；端点析构另计，iceoryx2 的完整进程退出明显更长。</li>
<li>预热排空后 SIGSTOP 服务端，客户端使用 300 ms 请求超时，128 lane 错开后约 0.45 s 输出超时结果；iceoryx2 进程随后仍有约 3 s 析构。测试结束恢复服务端并正常清理。这不是持锁崩溃或自动恢复测试。</li>
<li>直方图仍为 us1_then_log64_v2：1024 µs 内 1 µs 桶，之后每翻倍区间 64 桶。P99/P999 是三轮分位数中位数，不是池化分位数。</li></ul>
<p>现行源码位于 <code>src/transports/ipc/blocking_main.cpp</code>。运行入口为 <code>tools/run_ipc_blocking.py</code>，生命周期用例为 <code>tests/integration/ipc/wait_lifecycle.py --strategy blocking</code>。通过 <code>IPC_WAIT_MODE=block|poll</code> 选择等待策略，通过 <code>IPC_PROFILE=full|idle|paced|burst</code> 选择负载。独立目标为 <code>ipc-boost-blocking</code> / <code>ipc-iox-blocking</code>。</p>
<p>原始结果保留在实验机 <code>/opt/rpc-ipc-validation-20261111/blocking-v2/</code>；<a href="./checks.json">退出/超时检查</a>、<a href="./race.json">通知延迟注入摘要</a>、<a href="./summary.json">指标与逐轮 SHA256</a>。未做多 client 进程竞争同一 service、动态扩缩容、长时负载、满队列慢消费者、任意时刻崩溃恢复或混合自旋策略验证。</p>
</main>'''
a.output.mkdir(parents=True,exist_ok=False)
for name in ('blocking-report.js','report.css','checks.json','race.json','blocking-comparison.png','blocking-comparison.svg','plot_blocking.py'):shutil.copy2(a.assets/name,a.output/name)
shutil.copy2(a.summary,a.output/'summary.json');shutil.copy2('/var/www/html/perf/echarts.min.js',a.output/'echarts.min.js')
head=Path('/var/www/html/assets/template.html').read_text().split('<body>')[0].replace('PAGE_TITLE',html.escape(title)).replace('</head>','<link rel="stylesheet" href="./report.css">\n</head>')
(a.output/'index.html').write_text(head+'<body>'+body+'<script src="./echarts.min.js"></script><script src="./blocking-report.js?v=20261111-2"></script><script src="/assets/js/site.js"></script></body></html>\n')
print(a.output/'index.html')
