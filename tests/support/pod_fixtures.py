"""Synthetic input rows and independent POD wire encoding."""
import struct
from rpcbench.analysis.selection import selected_seed17_mod64 as selected

FMT=struct.Struct('<5Q3I2iH3B7x')
ID=next(i for i in range(1000)if selected(1,i))
def api(id=ID,tid=11,phase=1,start=100,end=200,state='timely_success'):
 return dict(phase_id=phase,id=id,linux_tid=tid,scheduled_ns=90,api_start_ns=start,api_end_ns=end,validation_end_ns=end+2,state=state,status_code=0,required_methods=1<<1)
def event(tid=11,send=110,recv=120,observed=125,method=1):
 return dict(observed_ns=observed,send_ns=send,recv_ns=recv,server_processing_ns=3,server_execution_ns=2,tgid=101,tid=tid,cpu=3,controller_error=0,ds_error=0,method=method,failed=0,processing_state=1,execution_state=1)
def payload(e):return FMT.pack(*[e[k]for k in ('observed_ns','send_ns','recv_ns','server_processing_ns','server_execution_ns','tgid','tid','cpu','controller_error','ds_error','method','failed','processing_state','execution_state')])
