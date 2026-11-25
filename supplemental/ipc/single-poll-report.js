(async()=>{
'use strict';
const d=await (await fetch('./summary.json')).json();
const single=await (await fetch('./single-poll-summary.json')).json();
d.rows.push(...single.rows.map(r=>({...r,engine:r.engine+'-1w'})));
const engines=['boost-poll','boost-block','iox-poll','iox-block','boost-poll-1w','iox-poll-1w'];
const names={'boost-poll':'Boost · 4T轮询','boost-block':'Boost · 4T阻塞','iox-poll':'iox2 · 4T轮询','iox-block':'iox2 · 4T阻塞'};
names['boost-poll-1w']='Boost · 1T轮询';names['iox-poll-1w']='iox2 · 1T轮询';
const colors=['#b7a310','#96710c','#568b3b','#287cb5','#d65b34','#8756a3'];
const fmt=n=>n===null?'—':Number(n).toLocaleString('en-US',{maximumFractionDigits:3});
const charts=[],updates=[];
const get=(e,p,n,c)=>d.rows.find(r=>r.engine===e&&r.profile===p&&r.payload===n&&r.concurrency===c);
const select=document.getElementById('payload-select');
function chart(id,title,metric,kind){
 const plot=echarts.init(document.getElementById(id),null,{renderer:'svg'});charts.push(plot);
 const scenes=[['idle',128,'空闲\nC128'],['paced',1,'1000/s\nC1'],['paced',128,'1000/s\nC128'],['burst',128,'突发\nC128']];
 function draw(){
  const xs=kind==='loads'?scenes.filter(s=>metric==='cores'||s[0]!=='idle'):null;
  const groups=engines.map(e=>kind==='loads'?xs.map(([p,c])=>get(e,p,64,c)):d.rows.filter(r=>r.engine===e&&r.profile==='full'&&(kind==='payload'?r.concurrency===1:r.payload===+select.value)).sort((a,b)=>a[kind==='payload'?'payload':'concurrency']-b[kind==='payload'?'payload':'concurrency']));
  plot.setOption({animation:false,color:colors,textStyle:{fontFamily:'Microsoft YaHei, sans-serif'},title:{text:title,left:'center',top:6,textStyle:{fontSize:14}},legend:{top:36,type:'plain',textStyle:{fontSize:11}},toolbox:{top:5,right:4,feature:{saveAsImage:{type:'svg',title:'导出 SVG'}}},grid:{left:80,right:25,top:145,bottom:75},xAxis:kind==='loads'?{type:'category',data:xs.map(s=>s[2]),axisLabel:{fontSize:11,interval:0,rotate:0}}:{type:'log',logBase:kind==='payload'?4:2,name:kind==='payload'?'Payload per direction (KiB)':'Concurrency (lanes)',nameLocation:'middle',nameGap:40},yAxis:{type:'log',name:metric==='cores'?'Server + client CPU cores':metric==='rps'?'Echo / s':metric==='cpu_us_per_request'?'CPU µs / Echo':metric==='pss_mib'?'PSS (MiB)':metric==='p999_us'?'P99.9 RTT (µs)':'P99 RTT (µs)',nameLocation:'middle',nameRotate:90,nameGap:60,splitLine:{lineStyle:{type:'dashed',color:'#e3e7eb'}}},tooltip:{trigger:'item',confine:true,formatter:p=>{const r=p.data.record,m=r.metrics[metric];return `${names[r.engine]}<br>${r.profile} · ${r.payload} B · C${r.concurrency}<br>中位数 ${fmt(m.median)}<br>三轮 ${fmt(m.min)}–${fmt(m.max)}<br>单轮最少样本 ${fmt(r.min_samples)}${r.tail_warning?'<br>P999 尾部每轮不足约 10 个样本':''}`;}},series:engines.map((e,i)=>({name:names[e],type:kind==='loads'?(metric==='cores'?'scatter':'bar'):'line',symbolOffset:kind==='loads'&&metric==='cores'?[(i-2.5)*10,0]:[0,0],symbol:['circle','rect','diamond','triangle','pin','roundRect'][i],symbolSize:7,lineStyle:{type:e.endsWith('poll')?'dashed':'solid'},data:groups[i].map((r,j)=>({value:kind==='loads'?r.metrics[metric].median:[kind==='payload'?r.payload/1024:r.concurrency,r.metrics[metric].median],record:r}))}))},true);
 }
 draw();if(kind==='concurrency')updates.push(draw);
}
chart('load-cpu','空闲 / 低负载 / 突发：CPU','cores','loads');
chart('load-p99','低负载 / 突发：P99','p99_us','loads');
chart('load-p999','低负载 / 突发：P99.9','p999_us','loads');
chart('payload-p99','持续负载 · C1：P99 随消息大小','p99_us','payload');
chart('concurrency-rps','持续负载：吞吐随并发','rps','concurrency');
chart('concurrency-p99','持续负载：P99 随并发','p99_us','concurrency');
chart('concurrency-p999','持续负载：P99.9 随并发','p999_us','concurrency');
chart('concurrency-cpu','持续负载：CPU / Echo','cpu_us_per_request','concurrency');
chart('concurrency-pss','持续负载：PSS','pss_mib','concurrency');
function table(){
 const loadRows=d.rows.filter(r=>r.profile!=='full').sort((a,b)=>['idle','paced','burst'].indexOf(a.profile)-['idle','paced','burst'].indexOf(b.profile)||a.concurrency-b.concurrency||engines.indexOf(a.engine)-engines.indexOf(b.engine));
 document.getElementById('load-rows').innerHTML=loadRows.map(r=>{const v=k=>fmt(r.metrics[k].median);return `<tr><td>${{idle:'空闲',paced:'1000/s 节拍',burst:'10% 突发'}[r.profile]}</td><td>${r.concurrency}</td><td>${names[r.engine]}</td><td>${v('rps')}</td><td>${v('cores')}</td><td>${r.profile==='idle'?'—':v('p99_us')}</td><td>${r.profile==='idle'?'—':v('p999_us')+(r.tail_warning?' †':'')}</td><td>${fmt(r.min_samples)}</td></tr>`}).join('');
 const rows=d.rows.filter(r=>r.profile==='full'&&r.payload===+select.value).sort((a,b)=>a.concurrency-b.concurrency||engines.indexOf(a.engine)-engines.indexOf(b.engine));
 document.getElementById('cost-rows').innerHTML=rows.map(r=>{const m=r.metrics,v=k=>fmt(m[k].median);return `<tr><td>${names[r.engine]}</td><td>${r.concurrency}</td><td>${v('rps')}</td><td>${v('p50_us')}</td><td>${v('p99_us')}</td><td>${v('p999_us')}${r.tail_warning?' †':''}</td><td>${v('cores')}</td><td>${v('cpu_us_per_request')}</td><td>${v('pss_mib')}</td><td>${v('server_rss_kib')} / ${v('client_rss_kib')}</td><td>${v('server_threads')} / ${v('client_threads')}</td><td>${v('server_fds')} / ${v('client_fds')}</td><td>${fmt(r.min_samples)}</td><td>${v('teardown_window_s')}</td></tr>`}).join('');
}
select.addEventListener('change',()=>{updates.forEach(f=>f());table();});table();
const resize=()=>charts.forEach(c=>c.resize());const observer=new ResizeObserver(resize);document.querySelectorAll('.plot').forEach(e=>observer.observe(e));window.addEventListener('resize',resize);
window.blockingReport={data:d,charts,ready:true};
})().catch(e=>{document.getElementById('load-error').textContent='图表加载失败：'+e.message;console.error(e);});
