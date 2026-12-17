import { useState } from "react";

/* Interactive forecast line chart (from the newer frontend). Rendered when the final reply carries `chart`. */
export default function ForecastChart({ chart }) {
  const [hover,setHover]=useState(null);
  const [showModels,setShowModels]=useState(false);
  if (!chart?.series?.length || !chart?.months?.length) return null;
  const active=chart.series.filter(s=>s.selected||s.kind||showModels);
  const width=760,height=340,left=72,right=18,top=24,bottom=58,all=active.flatMap(s=>s.values).filter(Number.isFinite);
  const min=Math.min(...all),max=Math.max(...all),span=max-min||1,n=chart.months.length;
  const x=i=>left+(width-left-right)*(n<2?0:i/(n-1)),y=v=>top+(height-top-bottom)*(max-v)/span;
  // Place the divider between the last observed month and the first forecast month.
  const boundaryX=chart.actual_months>0&&chart.actual_months<n
    ? x(chart.actual_months-1)+(x(chart.actual_months)-x(chart.actual_months-1))/2
    : x(Math.max(0,Math.min(n-1,chart.actual_months-1)));
  const label=i=>chart.months[i]||'';
  const ticks=[0,Math.round((n-1)/2),n-1].filter((v,i,a)=>a.indexOf(v)===i);
  const selectMonth=e=>{const rect=e.currentTarget.getBoundingClientRect();const svgX=(e.clientX-rect.left)*width/rect.width;const idx=Math.max(0,Math.min(n-1,Math.round((svgX-left)/(width-left-right)*(n-1))));setHover(idx);};
  const hoverValue=hover===null?null:chart.series[0].values[hover];
  return <div className="forecast-chart-wrap" role="group" aria-label={chart.title}>
    <h3>{chart.title}</h3>
    <label className="fo-chart-toggle"><input type="checkbox" checked={showModels} onChange={e=>setShowModels(e.target.checked)}/> Show top model paths</label>
    <div className="forecast-chart-area">
    <svg className="forecast-chart" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-label="Monthly sales chart; horizontal axis is month and vertical axis is units" onMouseMove={selectMonth} onMouseLeave={()=>setHover(null)}>
      {[0,.25,.5,.75,1].map((p,i)=>{const yy=top+(height-top-bottom)*p;const value=max-span*p;return <g key={i}><line x1={left} x2={width-right} y1={yy} y2={yy} className="forecast-grid"/><text x={left-7} y={yy+4} textAnchor="end" className="forecast-axis">{Math.round(value).toLocaleString()}</text></g>;})}
      {ticks.map(i=><text key={i} x={x(i)} y={height-26} textAnchor={i===0?"start":i===n-1?"end":"middle"} className="forecast-axis">{label(i)}</text>)}
      <text x={(left+width-right)/2} y={height-5} textAnchor="middle" className="forecast-axis-title">Month</text>
      <text x={16} y={(top+height-bottom)/2} textAnchor="middle" className="forecast-axis-title" transform={`rotate(-90 16 ${(top+height-bottom)/2})`}>Sales (units)</text>
      {active.filter(s=>!s.selected).map((s,i)=><polyline key={s.label} points={s.values.map((v,j)=>`${x(j)},${y(v)}`).join(' ')} className="forecast-model-line" style={s.kind?{stroke:s.kind==="industry"?"#d09b4f":s.kind==="economic"?"#159985":"#8391aa",strokeWidth:3,opacity:1,strokeDasharray:s.kind==="industry"?"7 4":"none"}:{opacity:Math.max(.16,.42-i*.008)}}/>)}
      {chart.series.filter(s=>s.selected).map(s=><polyline key={s.label} points={s.values.map((v,j)=>`${x(j)},${y(v)}`).join(' ')} className="forecast-final-line"/>)}
      {hover!==null&&<><line x1={x(hover)} x2={x(hover)} y1={top} y2={height-bottom} className="forecast-hover-line"/><circle cx={x(hover)} cy={y(hoverValue)} r="5" className="forecast-hover-point"/></>}
      <line x1={boundaryX} x2={boundaryX} y1={top} y2={height-bottom} className="forecast-cutoff"/>
    </svg>
    {hover!==null&&Number.isFinite(hoverValue)&&<div className="forecast-tooltip" aria-live="polite"><strong>{hover<chart.actual_months?'Actual sales':(chart.series[0].label||'Selected final baseline')}</strong><span>{label(hover)}</span><b>{Number(hoverValue).toLocaleString(undefined,{maximumFractionDigits:0})} units</b>{hover>=chart.actual_months&&active.filter(s=>s.kind).map(s=><span key={s.label}>{s.label}: {Number(s.values[hover]).toLocaleString(undefined,{maximumFractionDigits:0})}</span>)}</div>}
    </div>
    <div className="forecast-chart-legend"><span className="legend-final">Selected final baseline (holdout WAPE {chart.series[0].wape==null?'not evaluated':`${Number(chart.series[0].wape).toFixed(2)}%`})</span>{showModels&&<span className="legend-models">Top model paths (tuning WAPE)</span>}{active.filter(s=>s.kind).map(s=><span key={s.label} style={{color:s.kind==="industry"?"#d09b4f":s.kind==="economic"?"#159985":"#8391aa"}}>● {s.label}</span>)}<span className="legend-cutoff">Actual / forecast boundary</span><span className="legend-hover">Hover to inspect month values</span></div>
  </div>;
}
