"""MCP App relay controller. No credentials or receiver capabilities enter Next."""

RELAY_SCRIPT = r'''
 const homeButton=document.createElement('button');homeButton.textContent='打开项目主页';document.querySelector('.handoff').append(homeButton);
 let receiverToken=null,relayTimer=null,relayBusy=false,relayCount=0;
 async function relayTick(){
  if(!receiverToken||relayBusy)return;relayBusy=true;
  try{
   const response=await rpc('tools/call',{name:'poll_research_home',arguments:{receiver_token:receiverToken}});
   if(response.value?.isError)throw new Error('relay_unavailable');
   const data=result(response.value);if(!data||data.connected!==true)throw new Error('relay_unavailable');
   const item=data.request;
   if(item){
    if(!/^[a-f0-9]{32}$/.test(item.request_id||'')||typeof item.message!=='string')throw new Error('invalid_request');
    let outcome='unknown';
    try{
     const answer=await rpc('ui/message',{role:'user',content:[{type:'text',text:item.message}]});
     outcome=answer.value&&typeof answer.value==='object'&&!answer.value.isError?'received':'failed';
    }catch(error){outcome=error.message==='timeout'?'unknown':'failed';}
    // A claimed request is never retried, even if this acknowledgement is lost.
    const receipt=await rpc('tools/call',{name:'ack_research_home',arguments:{receiver_token:receiverToken,request_id:item.request_id,outcome}});
    if(receipt.value?.isError)throw new Error('ack_unknown');
    const ack=result(receipt.value);relayCount++;
    homeButton.textContent=ack?.status==='received'?'主页已连接 · 已接收 '+relayCount+' 次':'主页已连接 · 请查看发送结果';
   }
  }catch{
   clearInterval(relayTimer);receiverToken=null;homeButton.textContent='重新连接项目主页';
  }finally{relayBusy=false;}
 }
 homeButton.addEventListener('click',async()=>{
  if(!hostReady||!canSend||homeButton.disabled)return;
  homeButton.disabled=true;
  try{
   clearInterval(relayTimer);receiverToken=null;
   const response=await rpc('tools/call',{name:'create_research_home_pair',arguments:{}});
   if(response.value?.isError)throw new Error('pair_failed');const pair=result(response.value);
   if(!/^[a-f0-9]{64}$/.test(pair?.receiver_token||'')||!/^[a-f0-9]{64}$/.test(pair?.code||''))throw new Error('invalid_pair');
   receiverToken=pair.receiver_token;await relayTick();if(!receiverToken)throw new Error('relay_unavailable');
   relayTimer=setInterval(()=>void relayTick(),3000);
   const url=new URL('/native/projects',ORIGIN);url.hash='research_pair='+pair.code;
   const opened=await rpc('ui/open-link',{url:url.href});
   if(!opened.value||typeof opened.value!=='object'||opened.value.isError)throw new Error('open_failed');
   homeButton.textContent='重新连接项目主页';
  }catch{
   clearInterval(relayTimer);receiverToken=null;homeButton.textContent='连接失败，重试打开主页';
  }finally{homeButton.disabled=false;}
 });
 function showHome(){homeMode=true;frame.hidden=true;frame.style.display='none';card.hidden=true;label.textContent='打开主页后，可将方案发送到当前会话。';}
'''
