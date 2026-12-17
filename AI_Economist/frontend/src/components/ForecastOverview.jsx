import { useState } from "react";
import ForecastChart from "./ForecastChart.jsx";

const units=v=>v==null?"—":Number(v).toLocaleString("en-IN",{maximumFractionDigits:0});
const plus=v=>v==null?"—":(Number(v)>0?"+":"")+Number(v).toFixed(2)+"%";

function MonthlyBars({summary}){
 const months=summary.months||[],alts=summary.approaches||[];
 const series=[{label:"Primary estimate",css:"baseline",values:months.map(m=>m.baseline)}];
 for(const [kind,label,css] of [["Y_ONLY","Sales-only comparison","sales"],["ECONOMIC_X","Economic X + Y","economic"]]){
  const a=alts.find(x=>kind==="ECONOMIC_X"?x.kind===kind:x.kind==="Y_ONLY");
  if(a?.forecast?.length)series.push({label,css,values:months.map(m=>a.forecast.find(f=>f.month===m.month)?.units)});
 }
 if(summary.industry_total!=null)series.push({label:"Industry scenario",css:"industry",values:months.map(m=>m.scenario)});
 const max=Math.max(1,...series.flatMap(s=>s.values.filter(v=>v!=null).map(Number)));
 return <div className="fo-section"><div className="fo-legend">{series.map(s=><span key={s.css}><i className={"fo-color "+s.css}/>{s.label}</span>)}</div><div className="fo-bars">{months.map((m,i)=><div className="fo-bar-group" key={m.month}><strong>{m.month}</strong>{series.map(s=>s.values[i]!=null&&<div className="fo-bar-row" key={s.css}><div className="fo-bar-track"><div title={s.label+": "+units(s.values[i])+" units"} className={"fo-fill "+s.css} style={{width:Math.max(0,100*Number(s.values[i])/max)+"%"}}/></div><span>{units(s.values[i])}</span></div>)}</div>)}</div><p className="fo-note">Common zero-based scale; all values in units. Only available comparisons are plotted.</p></div>;
}
function Sensitivity({summary}){
 const [change,setChange]=useState(0);
 const base=Number(summary.industry_total??summary.total);
 const estimate=Math.round(base*(1+change/100));
 return <div className="fo-section fo-sensitivity"><p className="fo-note">Explore a hypothetical change from the {summary.industry_total!=null?"industry scenario":"primary statistical estimate"}. Does not change the saved forecast or workbook.</p><label>Demand change <strong>{plus(change)}</strong><input type="range" min="-5" max="5" step="0.5" value={change} onChange={e=>setChange(Number(e.target.value))}/></label><div className="fo-sensitivity-result"><div><small>Planning illustration</small><strong>{units(estimate)} units</strong></div><div><small>Change in units</small><strong>{estimate-base>0?"+":""}{units(estimate-base)}</strong></div><button type="button" onClick={()=>setChange(0)}>Reset</button></div></div>;
}

function PlanningOutlook({summary}){
 const months=summary.months||[];
 const matched=new Map((summary.observations||[]).filter(o=>o.comparable&&o.units!=null).map(o=>[o.month,o.units]));
 if(!months.some(m=>matched.has(m.month)))return null;
 const rows=months.map(m=>({month:m.month,value:matched.get(m.month)??m.scenario??m.baseline,reported:matched.has(m.month)}));
 return <section className="chat-forecast-section" aria-label="Separate planning outlook">
   <h4 className="md-h md-h3">Planning outlook with reported volumes</h4>
   <p className="md-p">Where the reported volume is comparable with the dataset, I use it in this separate planning view. The statistical forecast and the original workbook remain unchanged.</p>
   <div className="result-table-wrap"><table className="result-table"><thead><tr><th>Month</th><th>Planning units</th><th>Basis</th></tr></thead><tbody>
     {rows.map(m=><tr key={m.month}><td>{m.month}</td><td>{units(m.value)}</td><td>{m.reported?"Reported volume":"Forecast"}</td></tr>)}
     <tr><th>Total</th><td><strong>{units(rows.reduce((sum,m)=>sum+Number(m.value),0))}</strong></td><td>Separate estimate</td></tr>
   </tbody></table></div>
 </section>;
}

/* The answer itself is the Markdown chat response. Graphs are supporting
   material, not a dashboard that replaces the response. */
export default function ForecastOverview({summary,chart,fullForecast=true}){
 if(!summary||!chart)return null;
 return <div className="forecast-chat-extras">
   {fullForecast&&<PlanningOutlook summary={summary}/>}
   <ForecastChart chart={chart}/>
   {fullForecast&&!!summary.months?.length&&<details className="chat-forecast-details">
     <summary>Compare monthly forecast paths</summary>
     <MonthlyBars summary={summary}/>
   </details>}
   {fullForecast&&summary.total!=null&&<details className="chat-forecast-details">
     <summary>Explore demand sensitivity</summary>
     <Sensitivity summary={summary}/>
   </details>}
 </div>;
}
