(async()=>{
const d=await(await fetch('./adaptive-summary.json')).json();
const extra=await(await fetch('./adaptive-c32-summary.json')).json();
d.rows.push(...extra.rows);d.cases+=extra.cases;d.success+=extra.success;
const select=document.getElementById('adaptive-concurrency');const updates=[];
const rows=d.rows,fmt=x=>Number(x).toLocaleString('en-US',{maximumFractionDigits:3});
const name=r=>`${r.family==='boost'?'Boost':'iox2'} · ${r.variant==='poll'?'纯轮询':r.variant==='server-spin20-sleep1'?'仅服务端退让':'双端退让'} · C${r.concurrency}`;
const charts=[];
for(const [id,key,label] of [['adaptive-rtt','p99_us','实际发送后 P99 RTT (µs)'],['adaptive-scheduled','scheduled_p99_us','计划发送至完成 P99 (µs)']]){
 const c=echarts.init(document.getElementById(id),null,{renderer:'svg'});charts.push(c);
 function draw(){c.setOption({animation:false,title:{text:label,left:'center',top:8,textStyle:{fontSize:14}},legend:{top:40,textStyle:{fontSize:11}},grid:{left:75,right:25,top:145,bottom:65},tooltip:{trigger:'item',confine:true,formatter:p=>{if(!p.data.record)return '';const r=p.data.record,m=r.metrics;return name(r)+`<br>CPU ${fmt(m.cores.median)} 核<br>P99 ${m.p99_us.median} / P999 ${m.p999_us.median} µs<br>计划至完成 P99 ${m.scheduled_p99_us.median} / P999 ${m.scheduled_p999_us.median} µs<br>图中三轮范围 ${m[key].min}–${m[key].max} µs<br>最少样本 ${r.min_samples}`;}},xAxis:{type:'value',min:0,max:2.1,interval:0.5,axisLabel:{showMaxLabel:false},name:'两端 CPU 核数',nameLocation:'middle',nameGap:35},yAxis:{type:'log',min:1,name:'µs',splitLine:{lineStyle:{type:'dashed'}}},series:['boost','iox'].flatMap((f,i)=>['poll','spin20-sleep1','server-spin20-sleep1'].map((v,j)=>({name:`${f==='boost'?'Boost':'iox2'} · ${['纯轮询','双端退让','仅服务端退让'][j]}`,type:'scatter',symbol:i?'triangle':'circle',symbolSize:12,itemStyle:{color:['#568b3b','#d65b34','#287cb5'][j]},label:{show:true,position:'top',formatter:p=>'C'+p.data.record.concurrency,fontSize:10},data:rows.filter(r=>r.profile==='paced'&&r.family===f&&r.variant===v&&(select.value==='all'||r.concurrency===+select.value)).map(r=>({value:[r.metrics.cores.median,r.metrics[key].median],record:r})),markLine:i===0&&j===0?{silent:true,symbol:'none',data:[{yAxis:20,label:{formatter:'20 µs',position:'insideStartTop'}}]}:undefined}))) });}
 draw();updates.push(draw);
 new ResizeObserver(()=>c.resize()).observe(c.getDom());
}
document.getElementById('adaptive-rows').innerHTML=rows.map(r=>{const m=r.metrics,v=k=>fmt(m[k].median),idle=r.profile==='idle',paced=r.profile==='paced';return `<tr><td>${r.profile}</td><td>${name(r)}</td><td>${v('rps')}</td><td>${v('cores')}</td><td>${idle?'—':v('p99_us')}</td><td>${idle?'—':v('p999_us')+(r.tail_warning?' †':'')}</td><td>${paced?v('late_p99_us'):'—'}</td><td>${paced?v('scheduled_p99_us'):'—'}</td><td>${paced?v('scheduled_p999_us'):'—'}</td><td>${r.min_samples}</td></tr>`;}).join('');
select.addEventListener('change',()=>updates.forEach(f=>f()));
window.adaptiveReport={data:d,charts,ready:true};
})().catch(e=>{console.error(e);document.getElementById('adaptive-error').textContent=e.message;});
