/* Chart data contains measured medians and run ranges, never fitted points. */
(async function () {
  'use strict';
  const data = await (await fetch('./summary.json')).json();
  const rows = data.summary;
  const engines = ['brpc', 'coro', 'boost', 'cpp', 'iox'];
  const names = {brpc: 'bRPC', coro: 'coro_rpc', boost: 'Boost MQ', cpp: 'cpp-ipc', iox: 'iceoryx2 C++'};
  const colors = ['#7950a3', '#287cb5', '#b7a310', '#cb6b24', '#4b8c23'];
  const charts = [];
  const bytes = n => n < 1024 ? `${n} B` : n < 1048576 ? `${n / 1024} KiB` : `${n / 1048576} MiB`;
  const number = n => Number(n).toLocaleString('en-US', {maximumFractionDigits: 2});
  const metricLabels = {p50_us: 'P50 RTT (µs)', p99_us: 'P99 RTT (µs)', p999_us: 'P99.9 RTT (µs)', rps: 'Successful Echo / s', cpu_us_per_request: 'CPU µs / Echo', pss_mib: 'Server + client PSS (MiB)'};
  document.getElementById('case-count').textContent = number(data.cases);
  document.getElementById('success-count').textContent = number(data.total_success);
  document.getElementById('error-count').textContent = number(data.errors);
  function line(id, title, metric, filter, dimension, logY = true) {
    const chart = echarts.init(document.getElementById(id), null, {renderer: 'svg'});
    charts.push(chart);
    function draw() {
      chart.setOption({
        animation: false, color: colors,
        textStyle: {fontFamily: 'Microsoft YaHei, sans-serif', fontSize: 12},
        title: {text: title, left: 'center', top: 7, textStyle: {fontSize: 14, fontWeight: 500}},
        legend: {type: 'plain', top: 37, left: 'center', itemGap: 10, textStyle: {fontSize: 11}},
        toolbox: {right: 8, top: 5, feature: {saveAsImage: {type: 'svg', title: '导出 SVG', name: id}, dataView: {readOnly: true, title: '查看绘图数据'}}},
        grid: {left: 75, right: 25, top: 105, bottom: 75},
        xAxis: {type: 'log', logBase: dimension === 'payload' ? 4 : 2, name: dimension === 'payload' ? 'Payload per direction (KiB)' : 'Concurrency · in-flight lanes', nameLocation: 'middle', nameGap: 40, splitLine: {show: true, lineStyle: {type: 'dashed', color: '#e2e5e8'}}},
        yAxis: {type: logY ? 'log' : 'value', name: metricLabels[metric], nameLocation: 'middle', nameRotate: 90, nameGap: 55, splitLine: {lineStyle: {type: 'dashed', color: '#e2e5e8'}}},
        tooltip: {trigger: 'item', confine: true, formatter: param => {
          const r = param.data.record, m = r.metrics[metric];
          return `${names[r.engine]}<br>${bytes(r.payload)} · C${r.concurrency}<br>${metricLabels[metric]}: <b>${number(m.median)}</b><br>三轮范围: ${number(m.min)}–${number(m.max)}<br>样本合计: ${number(r.samples)}<br>最少单轮样本: ${number(r.min_samples_per_run)}${r.tail_note ? '<br><b>P999 尾部每轮不足 10 个样本</b>' : ''}`;
        }},
        series: engines.map((engine, index) => ({name: names[engine], type: 'line', smooth: false, symbol: ['circle', 'diamond', 'rect', 'triangle', 'roundRect'][index], symbolSize: 7, lineStyle: {width: 2},
          data: rows.filter(r => r.engine === engine && filter(r)).sort((a,b) => a[dimension] - b[dimension]).map(r => ({value: [dimension === 'payload' ? r.payload / 1024 : r.concurrency, r.metrics[metric].median], record: r}))
        }))
      }, true);
    }
    draw();
    return draw;
  }
  for (const metric of ['p50_us', 'p99_us', 'p999_us']) {
    line(`payload-${metric}`, `${metricLabels[metric]} · C1`, metric, r => r.concurrency === 1, 'payload');
  }
  line('payload-rps', 'Throughput · C1', 'rps', r => r.concurrency === 1, 'payload');
  const payloadSelect = document.getElementById('concurrency-payload');
  const refresh = [];
  for (const metric of ['rps', 'p50_us', 'p99_us', 'p999_us']) {
    refresh.push(line(`concurrency-${metric}`, metricLabels[metric].replace('Successful Echo / s', 'Echo/s') + ' · concurrency', metric, r => r.payload === +payloadSelect.value, 'concurrency'));
  }
  for (const metric of ['cpu_us_per_request', 'pss_mib']) {
    refresh.push(line(`cost-${metric}`, (metric === 'pss_mib' ? 'PSS' : 'CPU / Echo') + ' · concurrency', metric, r => r.payload === +payloadSelect.value, 'concurrency'));
  }
  function table() {
    const payload = +payloadSelect.value;
    document.querySelectorAll('.selected-payload').forEach(el => { el.textContent = bytes(payload); });
    const selected = rows.filter(r => r.payload === payload).sort((a,b) => a.concurrency - b.concurrency || engines.indexOf(a.engine) - engines.indexOf(b.engine));
    document.getElementById('results-rows').innerHTML = selected.map(r => {
      const m=r.metrics, value=k=>m[k] ? number(m[k].median) : "—";
      return `<tr><td>${names[r.engine]}</td><td>${r.concurrency}</td><td>${value('rps')}</td><td>${value('p50_us')}</td><td>${value('p99_us')}</td><td>${value('p999_us')}${r.tail_note ? ' †' : ''}</td><td>${value('cpu_us_per_request')}</td><td>${value('server_cores')} / ${value('client_cores')}</td><td>${value('pss_mib')}</td><td>${value('server_rss_kib')} / ${value('client_rss_kib')}</td><td>${value('server_threads')} / ${value('client_threads')}</td><td>${value('server_fds')} / ${value('client_fds')}</td><td>${number(r.min_samples_per_run)}</td><td>${value('teardown_window_s')}</td><td>${value('teardown_cpu_s')}</td></tr>`;
    }).join('');
  }
  payloadSelect.addEventListener('change', () => { refresh.forEach(fn => fn()); table(); });
  table();
  const resize = () => charts.forEach(chart => chart.resize());
  const observer = new ResizeObserver(resize);
  document.querySelectorAll('.plot').forEach(el => observer.observe(el));
  window.addEventListener('resize', resize);
  window.ipcReport = {data, charts, refresh, ready: true};
})().catch(error => {
  document.getElementById('load-error').hidden = false;
  document.getElementById('load-error').textContent = '图表数据加载失败：' + error.message;
  console.error(error);
});
