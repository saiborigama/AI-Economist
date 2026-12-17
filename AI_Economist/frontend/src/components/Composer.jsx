import { useEffect, useRef, useState } from "react";
import { Icon } from "./Icons.jsx";
export default function Composer({onSend,onStop,disabled,busy=false,stopping=false,autoFocusKey,activeFile,onClearFile,shareAttachment=false,onShareAttachment,placeholder="Ask AI Economist anything"}){
 const [value,setValue]=useState("");const [fileShare,setFileShare]=useState(false);const [file,setFile]=useState(null);const [error,setError]=useState("");const ref=useRef(null),input=useRef(null);
 useEffect(()=>{const el=ref.current;if(el){el.style.height="auto";el.style.height=Math.min(el.scrollHeight,200)+"px";}},[value]);
 useEffect(()=>{ref.current?.focus();setFile(null);setFileShare(false);setError("");},[autoFocusKey]);
 const choose=f=>{if(!f)return;if(!/\.(xlsx|csv|txt|md|docx|pdf)$/i.test(f.name)||f.size>20*1024*1024){setError("Attach Excel, CSV, Word, text or PDF (up to 20 MB).");return;}setError("");setFileShare(false);setFile(f);};
 const canSend=!!(value.trim()||file)&&!disabled;
 const submit=()=>{if(!canSend)return;onSend(value.trim()||"Analyse this attachment",file,file?fileShare:shareAttachment);setValue("");setFile(null);setFileShare(false);};
 return <div className="composer-wrap"><form className="composer-shell" onSubmit={e=>{e.preventDefault();submit();}} onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!disabled)choose(e.dataTransfer.files[0]);}}>
 {(file||activeFile)&&<div className="attachment-chip"><span className="file-chip-icon">{(file?.name||activeFile?.name||"FILE").split(".").pop().toUpperCase()}</span><span>{file?.name||activeFile?.name}</span><button type="button" disabled={disabled} aria-label="Remove attachment" onClick={()=>file?setFile(null):onClearFile?.()}>×</button></div>}
 {(file||activeFile)&&<label className="attachment-consent"><input type="checkbox" checked={file?fileShare:shareAttachment} disabled={disabled} onChange={e=>file?setFileShare(e.target.checked):onShareAttachment?.(e.target.checked)}/> Allow AI analysis of this attachment through the configured external service. Unchecked: local analysis only.</label>}
 {error&&<p className="attachment-error" role="alert">{error}</p>}
 <div className="composer"><input ref={input} type="file" accept=".xlsx,.csv,.txt,.md,.docx,.pdf" hidden onChange={e=>{choose(e.target.files?.[0]);e.target.value="";}}/><button type="button" className="composer-plus" aria-label="Attach file" title="Attach file" disabled={disabled} onClick={()=>input.current?.click()}><Icon name="plus" size={20}/></button>
 <textarea ref={ref} rows={1} value={value} placeholder={placeholder} onChange={e=>setValue(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();submit();}}}/>
 {busy?<button type="button" className="send" aria-label="Stop generating" title="Stop generating" disabled={stopping} onClick={onStop}><span className="stop-square"/></button>:<button type="submit" className="send" disabled={!canSend} aria-label="Send message"><Icon name="send" size={18} strokeWidth={2.5}/></button>}</div></form>
 <p className="disclaimer">AI Economist provides model-based estimates. Actual sales may differ.</p></div>;
}
