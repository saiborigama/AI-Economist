import { API_URL } from './config.js';
export async function uploadWorkbook(file,signal){
  const res=await fetch('/api/upload',{method:'POST',headers:{'Content-Type':'application/octet-stream','X-File-Name':encodeURIComponent(file.name)},body:file,signal});
  const data=await res.json();if(!res.ok)throw new Error(data.error||'File upload failed.');return data;
}
export async function stopJob(jobId){
  const res=await fetch('/api/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({job_id:jobId})});
  if(!res.ok)throw new Error('Could not request stop.');
}
export async function sendMessage(chatId,messages,mode,jobId,uploadId,clearUpload=false,onPartial=()=>{},onStep=()=>{},shareAttachment=false){
  const res=await fetch(API_URL,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({chat_id:chatId,messages,mode,job_id:jobId,upload_id:uploadId,clear_upload:clearUpload,share_attachment:shareAttachment})});
  if(!res.ok){const data=await res.json().catch(()=>({}));throw new Error(data.error||`Request failed (${res.status}).`);}
  if(!res.body)throw new Error('Connection unavailable.');
  const reader=res.body.getReader(),decoder=new TextDecoder();let pending='',final=null;
  const handle=line=>{if(!line.trim())return;const e=JSON.parse(line);if(e.type==='final'||e.type==='stopped')final={content:e.text,download:e.download,chart:e.chart,stopped:e.type==='stopped'};else if(e.type==='partial')onPartial(e.text);else if(e.type==='step'||e.type==='progress'||e.type==='status')onStep(e.text);else if(e.type==='error')throw new Error(e.text);};
  try{for(;;){const {value,done}=await reader.read();if(done)break;pending+=decoder.decode(value,{stream:true});let at;while((at=pending.indexOf('\n'))>=0){handle(pending.slice(0,at));pending=pending.slice(at+1);}}pending+=decoder.decode();if(pending.trim())handle(pending);if(!final)throw new Error('Connection ended before the response was completed.');return final;}finally{reader.releaseLock();}
}
