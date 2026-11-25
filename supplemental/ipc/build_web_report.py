#!/usr/bin/env python3
"""Run on xqyun: generate the canonical report from verified aggregate data."""
import argparse
import html
import json
from pathlib import Path
import shutil

parser = argparse.ArgumentParser()
parser.add_argument("summary", type=Path)
parser.add_argument("assets", type=Path)
parser.add_argument("output", type=Path)
args = parser.parse_args()
data = json.loads(args.summary.read_text())
assert data["schema"] == "ipc-rpc-matrix-v3"
assert data["cases"] == 300 and data["errors"] == 0
assert len(data["summary"]) == 100
args.output.mkdir(parents=True, exist_ok=False)
for name in ("report.js", "report.css", "comparison-p99.svg", "comparison-p99.png", "plot_matrix.py"):
    shutil.copy2(args.assets / name, args.output / name)
shutil.copy2(args.summary, args.output / "summary.json")
shutil.copy2('/var/www/html/perf/echarts.min.js', args.output / 'echarts.min.js')
title = '本机 IPC × RPC：消息大小、并发与运行开销'
def row(engine, payload, concurrency):
    return next(r for r in data['summary'] if (r['engine'],r['payload'],r['concurrency']) == (engine,payload,concurrency))
def median(engine,payload,concurrency,key):
    return row(engine,payload,concurrency)['metrics'][key]['median']
def fig(id,caption):
    return f'<figure><div class="plot" id="{id}" role="img" aria-label="{caption}"></div><figcaption>{caption}</figcaption></figure>'
payload_figures = ''.join(fig('payload-'+key, f'图 3-{i} 并发 1：{label} 随消息大小变化') for i,(key,label) in enumerate([
 ('p50_us','P50 往返时延'),('p99_us','P99 往返时延'),('p999_us','P99.9 往返时延'),('rps','成功回显吞吐')],1))
concurrency_figures = ''.join(fig('concurrency-'+key,f'图 4-{i} 固定消息大小：{label} 随并发变化') for i,(key,label) in enumerate([
 ('rps','成功回显吞吐'),('p50_us','P50 往返时延'),('p99_us','P99 往返时延'),('p999_us','P99.9 往返时延')],1))
peak_iox = max((r for r in data['summary'] if r['engine']=='iox' and r['payload']==1048576), key=lambda r:r['metrics']['rps']['median'])
content = f'''
<main class="content-area ipc-report">
<header><p class="eyebrow">PERFORMANCE STUDY · LOCAL IPC / RPC · 2026-11-11</p>
<h1>{title}</h1><p class="lead">在同一台 tiantiyun-80c128g 上，比较 bRPC、coro_rpc、Boost.Interprocess、cpp-ipc 与 iceoryx2 C++ 的完整字节 Echo。所有曲线来自本次独立双进程实测。</p>
<div class="facts"><div class="fact"><strong id="case-count">300</strong><span>有效测量轮次 · 每个配置重复 3 次</span></div><div class="fact"><strong id="success-count">{data['total_success']:,}</strong><span>成功回显 · 客户端全量验证</span></div><div class="fact"><strong id="error-count">0</strong><span>测量阶段请求错误 / 数据不一致</span></div></div></header>
<p id="load-error" hidden></p>
<h2 id="findings">1 结论与测量边界</h2>
<p>本次同时观察消息大小和并发两个维度。64 B、并发 1 时，iceoryx2 的 P50 / P99 / P99.9 中位数为 <strong>{median('iox',64,1,'p50_us'):g} / {median('iox',64,1,'p99_us'):g} / {median('iox',64,1,'p999_us'):g} µs</strong>，coro_rpc 为 <strong>{median('coro',64,1,'p50_us'):g} / {median('coro',64,1,'p99_us'):g} / {median('coro',64,1,'p999_us'):g} µs</strong>。比较范围是下面明确列出的适配器与负载。</p>
<ul><li><strong>并发会改变相对表现。</strong>64 B / C128 的吞吐中位数：Boost MQ {median('boost',64,128,'rps'):,.0f}、iceoryx2 {median('iox',64,128,'rps'):,.0f}、coro_rpc {median('coro',64,128,'rps'):,.0f} Echo/s。不能用 C1 排名代替高并发曲线。</li>
<li><strong>并发增大不保证吞吐增长。</strong>1 MiB 消息下，iceoryx2 在已测并发点中以 C{peak_iox['concurrency']} 的 {peak_iox['metrics']['rps']['median']:,.0f} Echo/s 最高，C128 为 {median('iox',1048576,128,'rps'):,.0f} Echo/s。本轮没有采硬件性能计数器，不能仅由曲线把变化归因到缓存、内存带宽或某一条内部锁。</li>
<li><strong>零拷贝传输不意味着完整 Echo 与消息大小无关。</strong>本次 iceoryx2 每次把应用请求复制进 loan，再把请求字节复制成响应；客户端读取全部响应校验。1 MiB / C1 的平均 RTT 中位数为 {median('iox',1048576,1,'mean_us'):,.2f} µs。</li>
<li><strong>看延迟也要看 CPU 和内存。</strong>IPC 使用固定 worker 的主动轮询；RPC 使用原生 bthread / Asio 调度。iceoryx2 每 lane 每端独立 Node 和 service，cpp-ipc 每 lane 独立共享池；PSS、RSS、线程与 FD 包含框架及本测试驱动（含统计直方图、校验与接收缓冲区），不能解释成库本身的最小固定开销。</li></ul>
<p class="note">两端各有相同的 4 个物理核预算，IPC 活跃 worker 数为 min(4, 并发)。这是一组“原生 RPC 实现 vs 固定 worker 轮询 IPC 适配器”的端到端比较；没有把事件等待、忙轮询或只传引用的测试混为同一种机制。没有复用上游宣传图中的性能数字。</p>

<h2 id="mechanisms">2 实现、数据路径与配置成本</h2>
<div class="table-scroll"><table><thead><tr><th>库 / 固定版本</th><th>数据路径</th><th>本轮处理和等待</th><th>需要计入的开销</th></tr></thead><tbody>
<tr><td>bRPC 1.15.0</td><td>TCP loopback + baidu_std + protobuf</td><td>每条独立 Channel 一个在途 RPC，4-worker bthread 配置</td><td>编解码、内核收发、调度、对象/缓冲区管理；关闭重试</td></tr>
<tr><td>coro_rpc · YLT 45c6463</td><td>TCP loopback + struct_pack</td><td>每条独立连接一个在途协程，4 个 I/O worker</td><td>编解码、内核收发、协程与 Asio 调度；handler 内联</td></tr>
<tr><td>Boost.Interprocess 1.87.0</td><td>每 lane 两个共享内存 message_queue</td><td>非阻塞接收轮询；队列容量各 1</td><td>跨进程 mutex/condition 路径；发送/接收各复制；每端每 lane 预分配 1 MiB 接收缓冲区，队列最大消息也是 1 MiB</td></tr>
<tr><td>cpp-ipc · 2e28547</td><td>每 lane 两个 channel，独立 prefix / 大消息池</td><td>非阻塞接收；try_send 有界背压，禁止 force-push</td><td>小包环形槽；大于 64 B 的消息写入共享 chunk、接收端借用；每 prefix 的池上限 32 chunk，预留容量与实际驻留内存分开看</td></tr>
<tr><td>iceoryx2 C++ · 6d03340</td><td>原生 request-response；每 lane 每端独立 Node、独立 service、1 client / 1 server</td><td>receive 轮询；动态 Slice loan，按 2 倍策略扩容；禁用 safe overflow</td><td>C++ / C FFI / Rust 调用链、loan 生命周期、共享区管理；应用请求和响应各一次完整写入，接收侧借用，客户端全量读校验</td></tr>
</tbody></table></div>
<h3>2.1 接口语义与适配器</h3><p>每条 lane 都只有一个在途请求。IPC 在应用 payload 的前 16 B 放入 lane ID 与请求序号，每次回显逐字节校验，检测串线和旧响应；总 payload 长度不变。RPC 复用原仓二进制内容校验。IPC 没有补齐完整 RPC 的 IDL、鉴权、跨机连接或自动恢复，因此这不是功能等价的产品替换测试。</p>
<h3>2.2 实际遇到的容量边界</h3><p>cpp-ipc 的不同通道名默认仍共享大消息池。共同前缀下，1 MiB / C32 冒烟出现发送失败；源码的共享 chunk 池为 32 槽，耗尽后会尝试分片路径。正式配置改为每 lane 独立 prefix 后，C32 与 C128 冒烟通过。此处是已验证配置与失败配置的区分，不声称已证明默认模式在所有多并发场景失效。资源隔离增加的 PSS/FD 成本在第 5 章保留。</p>
<p>本次用 C++ 调用接口，Rust 1.89 仅用于构建上游核心；最终 iceoryx2 测试程序静态链接该依赖，运行时不需要 Cargo 或 Rust 编译器。机制细节参见<a href="/research/iceoryx2-cxx-internals-20261111.html">iceoryx2 C++ 源码分析</a>；该页的静态机制说明与本页的运行证据用途不同。</p>

<h2 id="payload">3 消息大小：延迟与吞吐</h2>
<p>并发固定为 1，请求和响应各自为横轴标示的字节数。横纵轴使用对数刻度；每条线是 3 次重复的指标中位数，不是拟合曲线。悬停可查看三轮 min–max 和样本数，工具栏可导出 SVG。</p>
<div class="plots">{payload_figures}</div>

<h2 id="concurrency">4 并发：吞吐、P99 与 P99.9</h2>
<div class="controls"><label for="concurrency-payload">消息大小</label><select id="concurrency-payload"><option value="64">64 B</option><option value="4096">4 KiB</option><option value="65536">64 KiB</option><option value="1048576">1 MiB</option></select><span class="small">同时更新本章、第 5 章图表和明细表</span></div>
<p>当前：<strong class="selected-payload">64 B</strong>。并发表示活跃 lane 数，每 lane 最多一个在途请求，不保证每个瞬间都有 N 个请求在途；它不是客户端进程数；每轮仍为一个 server 进程和一个 client 进程。轮询 IPC 在 worker 内按 lane 轮转，多连接 RPC 由各自框架调度。RTT 不包含一次响应完成后、下一次请求发起前的扫描间隙；吞吐包含这些驱动间隙。</p>
<div class="plots">{concurrency_figures}</div>
<p class="note">闭环负载随完成速率发起下一次请求，不能代表固定到达率下的过载排队延迟。部分大消息 case 单轮不足 10,000 个样本，P99.9 对应不足约 10 个尾部样本；图中显示这些点并标注，不能据此宣称尾延迟已稳定收敛。</p>

<h2 id="cost">5 运行开销与逐配置明细</h2>
<p>当前：<strong class="selected-payload">64 B</strong>。CPU 来自两端各自的 cgroup v2；采样窗口从 WARMUP_DONE 到客户端 flush 测量结果，包含约 30 ms lead-in、排空与结果输出，排除之后的端点析构。CPU 核数按这一实际采样窗口的墙钟时长计算。CPU µs/Echo = 两端 CPU 时间 / 成功回显数。PSS 为预热后时点采样，按共享比例计入；两端 RSS 不能相加当成唯一物理内存。内存不是峰值。表中另列结果输出至 client 退出的耗时及两端 CPU；此时 server 仍在轮询，退出 CPU 不是纯析构函数成本，也不混入主 CPU/Echo 曲线。</p>
<div class="plots">{fig('cost-cpu_us_per_request','图 5-1 两端 CPU 时间 / 成功 Echo 随并发变化')}{fig('cost-pss_mib','图 5-2 两端 PSS 时点合计随并发变化')}</div>
<p class="small">表中均为三轮指标中位数；S / C 表示 server / client。Boost 的固定 1 MiB/lane 缓冲区会显著影响小消息内存结果，不能归因为 Boost 固有开销。† 表示每轮 P999 尾部样本不足约 10 个。</p>
<div class="table-scroll"><table class="results-table"><thead><tr><th>库</th><th>并发</th><th>Echo/s</th><th>P50 µs</th><th>P99 µs</th><th>P99.9 µs</th><th>CPU µs/Echo</th><th>CPU 核 S / C</th><th>PSS 合计 MiB</th><th>RSS KiB S / C</th><th>线程 S / C</th><th>FD S / C</th><th>最少单轮样本</th><th>退出阶段 s</th><th>退出 CPU s（两端）</th></tr></thead><tbody id="results-rows"></tbody></table></div>

<h2 id="reproduce">6 复现、证据与适用范围</h2>
<h3>6.1 固定环境</h3><p>2026-11-11，tiantiyun-80c128g；双路 Intel Xeon Gold 6138，Linux 5.14 x86_64。server CPU 16/18/20/22，client CPU 24/26/28/30，均在 NUMA node 0，双方未共用 SMT sibling。亲和性预算不代表系统独占核。C++ 为 GCC 11.5 Release；iceoryx2 核心为 Rust 1.89 Release，C++ 集成仍使用 GCC 11.5。</p>
<p>每配置预热 1 s、测量 2 s、重复 3 次；引擎顺序轮换。20 种 payload / concurrency 组合 × 5 库 × 3 次 = 300 轮。历史阻塞 C1 探针和所有失败/配置探索轮次均不混入本页曲线。首轮 300 组的 CPU 采样包含退出阶段，复核后修正截点，完整重跑得到本页结果；旧轮保留供审计。</p>
<h3>6.2 计时与分位数</h3><p>RTT 从发起请求到响应全量校验结束，包含 IPC 应用复制、RPC 编解码与收发。所有新二进制统一使用 <code>us1_then_log64_v2</code>：1024 µs 内桶宽 1 µs，之后每个翻倍区间细分 64 桶（相对桶宽不超过约 1.6%），分位数报告桶上界，并受实测最大值向上取整限制。P99/P99.9 为各轮分位数的中位数，不是池化分位数；平均值来自实测总耗时。源码中的直方图边界和尾部排序检查已通过。</p>
<h3>6.3 已做与未做</h3><p>已验证真实双进程启动、完整 Echo、lane/序号校验、预热与排空、固定 CPU 预算，以及 128 并发小包和 1 MiB 大包冒烟。早期 Boost / cpp-ipc 的空闲服务端 SIGKILL 与显式清理重建检查有独立记录；它不等价于本页新驱动的任意时刻崩溃恢复测试，也不覆盖 iceoryx2 崩溃恢复。</p>
<p>尚未测：多 client 进程竞争同一 service、跨 NUMA、事件驱动 IPC、纯 UDS、只传描述符、固定到达率过载、长时运行和更充分的大消息 P999 收敛。完整 Echo 不应重现“仅传共享引用”图里的 payload 无关常数延迟。</p>
<h3>6.4 版本与材料</h3><ul>
<li><a href="https://github.com/apache/brpc/tree/50a9075de62f1d2b825b902acbfecfddb3d9f314">Apache bRPC 1.15.0</a>；<a href="https://github.com/alibaba/yalantinglibs/tree/45c6463c0afbcc46262e373effa30635be3846a0">yaLanTingLibs 45c6463</a>。</li>
<li><a href="https://github.com/boostorg/interprocess/blob/boost-1.87.0/include/boost/interprocess/ipc/message_queue.hpp">Boost 1.87 message_queue</a>；<a href="https://github.com/mutouyun/cpp-ipc/tree/2e28547cd32b22c2e1f2c85d22d0882810838503">cpp-ipc 2e28547</a>。</li>
<li><a href="https://github.com/eclipse-iceoryx/iceoryx2/tree/6d0334061cd2f1494fee9c1661b1dc13f3caea55">iceoryx2 6d03340</a>，main 快照、版本标记 0.10.999；本页没有把它称为稳定发布版。</li>
<li><a href="./summary.json" download>图表数据、环境与逐轮 SHA256</a>；<a href="./comparison-p99.svg" download>独立 P99 对比图 SVG</a>；<a href="./comparison-p99.png" download>PNG</a>。</li>
<li>源码与复现脚本位于 RPCBenchmark 的 <code>supplemental/ipc/</code>；原始运行证据保留在实验主机 <code>/opt/rpc-ipc-validation-20261111/concurrent-matrix-v3/</code>。原始 dump 未直接堆入网页正文。</li></ul>
</main>'''
template = Path('/var/www/html/assets/template.html').read_text()
head = template.split('<body>')[0].replace('PAGE_TITLE', html.escape(title))
head = head.replace('</head>', '<link rel="stylesheet" href="./report.css">\n</head>')
page = head + '<body>\n' + content + '\n<script src="./echarts.min.js"></script>\n<script src="./report.js"></script>\n<script src="/assets/js/site.js"></script>\n</body></html>\n'
(args.output / 'index.html').write_text(page)
print(args.output / 'index.html')
