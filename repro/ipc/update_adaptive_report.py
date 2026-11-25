from pathlib import Path
import json,hashlib,gzip
r=Path('/var/www/html/perf/ipc-rpc-blocking-20261111');d=json.loads((r/'adaptive-summary.json').read_text());screen=json.loads((r/'adaptive-screen-summary.json').read_text());assert d['cases']==66 and d['errors']==0 and screen['cases']==28
p=r/'index.html';s=p.read_text();assert 'id="adaptive"' not in s
def m(f,c,k,v='spin20-sleep1'):return next(row['metrics'][k]['median'] for row in d['rows'] if row['profile']=='paced' and row['family']==f and row['concurrency']==c and row['variant']==v)
block=f'''<h3 id="adaptive">新增：让出时间片，能否保持约 20 µs？</h3>
<p>先筛选 7 种策略、28 轮，再以相同新增二进制做纯轮询与候选方案的 <strong>66 轮正式对照，{d['success']:,} 次正确完整回显、0 错误</strong>。候选方案为：没有收发进展超过 20 µs 后，每次空扫描请求休眠 1 µs；timer slack 设置为 1 ns。有进展就继续处理，长期空闲时连续短休眠。没有修改全局内核参数或使用实时调度。</p>
<p>64 B、实际 1000 Echo/s，C1 时 Boost / iceoryx2 的两端 CPU 为 <strong>{m('boost',1,'cores'):.3f} / {m('iox',1,'cores'):.3f} 核</strong>，P99 为 <strong>{m('boost',1,'p99_us'):g} / {m('iox',1,'p99_us'):g} µs</strong>。C128 时为 <strong>{m('boost',128,'cores'):.3f} / {m('iox',128,'cores'):.3f} 核</strong>，P99 为 <strong>{m('boost',128,'p99_us'):g} / {m('iox',128,'p99_us'):g} µs</strong>，P999 为 <strong>{m('boost',128,'p999_us'):g} / {m('iox',128,'p999_us'):g} µs</strong>。</p>
<p>把客户端发送迟到也算进去，C128 计划发送至完成的 P99 为 <strong>{m('boost',128,'scheduled_p99_us'):g} / {m('iox',128,'scheduled_p99_us'):g} µs</strong>，P999 为 <strong>{m('boost',128,'scheduled_p999_us'):g} / {m('iox',128,'scheduled_p999_us'):g} µs</strong>。因此不能把“发送后的 RTT 接近 20 µs”解释成所有请求从计划到达起都稳定在 20 µs 内；iceoryx2 的高并发扫描成本也不能单靠退让解决。</p>
<p>进一步只让服务端退让、客户端保持轮询（额外 C128 限速三轮）：Boost / iceoryx2 两端 CPU 为 <strong>{m('boost',128,'cores','server-spin20-sleep1'):.3f} / {m('iox',128,'cores','server-spin20-sleep1'):.3f} 核</strong>，RTT P99/P999 分别为 <strong>{m('boost',128,'p99_us','server-spin20-sleep1'):g}/{m('boost',128,'p999_us','server-spin20-sleep1'):g}</strong> 与 <strong>{m('iox',128,'p99_us','server-spin20-sleep1'):g}/{m('iox',128,'p999_us','server-spin20-sleep1'):g} µs</strong>。计划发送至完成 P99/P999 分别为 <strong>{m('boost',128,'scheduled_p99_us','server-spin20-sleep1'):g}/{m('boost',128,'scheduled_p999_us','server-spin20-sleep1'):g}</strong> 与 <strong>{m('iox',128,'scheduled_p99_us','server-spin20-sleep1'):g}/{m('iox',128,'scheduled_p999_us','server-spin20-sleep1'):g} µs</strong>。该配置只补测了 C128 的 1000/s，不代表其他负载也有相同收益。Boost 仅服务端退让的计划至完成 P999 三轮范围为 25–125 µs，双端退让为 21–71 µs，纯轮询为 15–17 µs；不能把中位数当作稳定上限。</p>
<p><strong>判断：若目标是 Boost 的 P99 约 20 µs，可将短休眠作为可选折中；若要求 P999 也基本不变，本轮没有验证出满足条件的配置。原默认行为不改。</strong></p>
<p class="note">初筛中 yield 两端仍接近 2 核；默认 timer slack 下 1 µs sleep 的 P99 明显变差。Linux 的 <a href="https://man7.org/linux/man-pages/man2/sched_yield.2.html">sched_yield</a> 不保证普通调度下有效降低占用，<a href="https://man7.org/linux/man-pages/man2/PR_SET_TIMERSLACK.2const.html">timer slack</a> 会影响定时器合并。收紧 slack 只减少允许的合并延迟，不保证内核准时唤醒；这里验证的是 CPU 时间，未测电功耗或同核竞争任务下的时延保证。</p>
<div class="plots"><figure><div class="plot" id="adaptive-rtt"></div><figcaption>图 1-1 低负载：CPU 与实际发送后 P99</figcaption></figure><figure><div class="plot" id="adaptive-scheduled"></div><figcaption>图 1-2 低负载：CPU 与包含发送迟到的 P99</figcaption></figure></div><p id="adaptive-error"></p>
<p>以下三轮中位数；悬停图点可看范围。paced 每轮 10 s（含服务端单独退让的 6 轮），其余负载每轮 2 s，预热 1 s。每端 1 worker、64 B；闭环每 lane 最多 1 个在途，未模拟开放到达队列。† 表示每轮不足 10000 样本，P999 未充分收敛。两批旧图仍保留，新增统计开销以本批纯轮询作为匹配对照。</p>
<div class="table-scroll"><table><thead><tr><th>负载</th><th>实现</th><th>实际 Echo/s</th><th>CPU 核合计</th><th>RTT P99 µs</th><th>RTT P999 µs</th><th>发送迟到 P99 µs</th><th>计划至完成 P99 µs</th><th>计划至完成 P999 µs</th><th>最少样本/轮</th></tr></thead><tbody id="adaptive-rows"></tbody></table></div>
<pre>IPC_WAIT_MODE=poll IPC_BACKOFF=sleep IPC_SPIN_US=20 IPC_SLEEP_NS=1000 IPC_TIMER_SLACK_NS=1
# 使用 ipc-boost-adaptive 或 ipc-iox-adaptive，两端均 --workers 1。
# 策略可配：poll / yield / sleep / park / hybrid；默认旧实现不变。</pre>
<p><a href="./adaptive-summary.json">正式数据与逐轮哈希</a> · <a href="./adaptive-screen-summary.json">28 轮初筛（每配置仅 1 次）</a> · <a href="./adaptive-checks.json">退出/超时功能检查</a> · <a href="./adaptive-comparison.png" download>退让对比 PNG</a> · <a href="./adaptive-comparison.svg" download>SVG</a>。原始证据：tiantiyun 的 <code>/opt/rpc-ipc-validation-20261111/adaptive-*-v1/</code>。</p>
'''
s=s.replace('<h2 id="design">',block+'<h2 id="design">',1).replace('<strong>360</strong>','<strong>426</strong>').replace('400,599,520</strong>',f"{400599520+d['success']:,}</strong>")
s=s.replace('</body>','<script src="./adaptive-report.js?v=20261111-2"></script></body>');p.write_text(s)
if Path(str(p)+'.gz').exists():Path(str(p)+'.gz').write_bytes(gzip.compress(p.read_bytes(),mtime=0))
(r/'SHA256SUMS').write_text(''.join(hashlib.sha256(f.read_bytes()).hexdigest()+'  '+f.name+'\n' for f in sorted(r.iterdir()) if f.is_file() and f.name!='SHA256SUMS' and not f.name.endswith('.gz')))
