"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import api from "@/lib/api";

type Line = {field: string; label: string; cents: number | null; source: string};
type Section = {source: string; rows: number; days: number};
type Ranked = {name:string; cents:number|null; rows:number};
type Report = {restaurant: string; period: string; dates: string[]; days: number; last_import: string; last_completed_import:string|null;
  first_original: string; last_original: string; originals: string[]; operations: {field:string; label:string; unit:string; source:string; hundredths:number|null}[]; dishes:Ranked[]; expense_groups:Ranked[]; pos_bound: boolean; lines: Line[]; sections: Section[]};
type Detail = {rows: Record<string,string>[]; offset: number; total: number};
const endpoint = "/api/v1/eleven/home/history";
const money = (n: number | null) => n === null ? "Not recorded" : (n / 100).toLocaleString("en-KE", {minimumFractionDigits: 2, maximumFractionDigits: 2});
const sections: Record<string,[string,string[]]> = {
  till_lines: ["Till tickets", ["ticket_id","offering","paid_units","gross_till_kes","tender"]],
  expenses: ["Expenses & accrued payroll", ["expense_id","category","quantity","unit","expense_kes","document_id"]],
  receiving: ["Goods received", ["receipt_line","ingredient","accepted_qty","buy_unit","invoice_value_kes"]],
  supplier_invoices: ["Supplier invoices", ["invoice_id","supplier","invoice_face_kes","paid_kes","open_payable_kes"]],
  production_batches: ["Kitchen & bar batches", ["batch_id","offering","units_prepared","paid_units","ingredient_cost_kes"]],
  daily_store: ["Historical stock cards", ["ingredient","unit","opening_qty","accepted_qty","raw_to_prep_qty","spoiled_qty","closing_qty","stock_key"]],
  daily_items: ["Dish performance", ["sku","offering","paid_units","units_prepared","gross_till_kes","modeled_profit_kes"]],
  ingredient_handovers: ["Recorded station issues", ["batch_id","ingredient","raw_issued_qty","unit","received_by_station_qty"]],
  day_totals: ["Daily source totals", ["service_date","gross_till_kes","model_operating_result_kes","closing_store_value_kes"]],
};
const human = (s: string) => s.replaceAll("_", " ").replace(/kes\b/g,"KES");
const today = () => new Intl.DateTimeFormat("sv-SE",{timeZone:"Africa/Nairobi"}).format(new Date());
const button = "rounded-xl border border-white/15 px-3 py-2 text-sm disabled:opacity-40";

function Records({period, source}: {period:string; source:string}) {
  const [offset,setOffset]=useState(0);
  const [draft,setDraft]=useState("");
  const [search,setSearch]=useState("");
  const [data, setData] = useState<Detail|null>(null);
  const [error,setError] = useState(false);
  useEffect(() => {
    let active = true;
    api.get<Detail>(endpoint+"/records",{params:{period,source,offset,limit:10,search}}).then(r=>{
      if(active) setData(r.data);
    }).catch(()=>{if(active) setError(true);});
    return ()=>{active=false;};
  },[period,source,offset,search]);
  if(error) return <p role="alert">Could not load the source rows.</p>;
  if(!data) return <p>Loading source rows…</p>;
  const cols = sections[source][1];
  return <section className="space-y-2" aria-label="Source records">
    <h3 className="font-medium">{sections[source][0]} · {data.total.toLocaleString()} rows</h3>
    <p className="break-words text-xs text-zinc-400">{source}.csv · original values and units</p>
    <form className="flex flex-wrap gap-2" onSubmit={e=>{e.preventDefault();setOffset(0);setSearch(draft.trim());}}>
      <label className="min-w-0 flex-1"><span className="sr-only">Find a source record</span><input type="search" maxLength={100} value={draft} onChange={e=>setDraft(e.target.value)}
        placeholder="Ingredient, dish or document ID" className="w-full rounded-xl bg-black/30 p-2"/></label><button className={button}>Search records</button></form>
    {data.total === 0 && <p>{search?"No matching records.":"No rows in this imported file for the selection."}</p>}
    {data.rows.map((row,i)=><details key={offset+i} className="rounded-xl border border-white/10 px-3 py-2 text-sm">
      <summary className="cursor-pointer break-words">{row[cols[0]]} · {row[cols[1]] || "No value"} · {row.service_date || row.received_date || row.invoice_date}</summary>
      <dl className="mt-2">{[...new Set([...cols,...Object.keys(row)])].map(k=><div key={k} className="flex flex-wrap justify-between gap-x-3 border-t border-white/10 py-1">
        <dt className="text-zinc-400">{human(k)}</dt><dd className="break-all tabular-nums">{row[k] || "Not recorded"}</dd></div>)}</dl>
    </details>)}
    {data.total>10 && <div className="flex flex-wrap items-center gap-2"><button className={button} disabled={!offset} onClick={()=>setOffset(offset-10)}>Previous rows</button>
      <span>{offset+1}–{Math.min(offset+10,data.total)}</span><button className={button} disabled={offset+10>=data.total} onClick={()=>setOffset(offset+10)}>Next rows</button></div>}
  </section>;
}

function exportReport(r: Report) {
  const rows = [["Restaurant","Period","Imported days","Last material import UTC","Source","Field","Signed KES"],
    ...r.lines.map(l=>[/^[=+@-]/.test(r.restaurant)?"'"+r.restaurant:r.restaurant,r.period,String(r.days),r.last_import,"day_totals.csv",l.field,l.cents===null?"Not recorded":(l.cents/100).toFixed(2)])];
  const blob = new Blob([rows.map(row=>row.map(v=>'"'+v.replaceAll('"','""')+'"').join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"});
  const url=URL.createObjectURL(blob);
  const a=document.createElement("a"); a.href=url; a.download="historical-pnl-"+r.period+".csv"; a.click();
  window.setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export default function HistoricalReport({compact=false,children,focus}: {compact?:boolean;children?:ReactNode;focus?:string}) {
  const [selection,select]=useState("");
  const [report,save]=useState<Report|null>(null);
  const [error,setError]=useState(false);
  const [source,setSource]=useState("");
  useEffect(()=>{
    let active=true;
    api.get<Report>(endpoint,{params:selection?{period:selection}:{}}).then(r=>{if(active){save(r.data);setError(false);}})
      .catch(()=>{if(active)setError(true);});
    return ()=>{active=false;};
  },[selection]);
  if(error) return <><p role="alert" className="text-sm">Imported service dates could not be loaded.</p>{children}</>;
  if(!report) return null;
  if(!report.dates.length) return <>{report.last_completed_import && <p className="owner-glass-panel p-4 text-sm">Last completed history pack import {report.last_completed_import.replace("T"," ")} UTC. Original dated report rows are unavailable.</p>}{children}</>;
  const r=report, period=selection||r.period, ready=r.period===period;
  const idx=r.dates.indexOf(period), months=[...new Set(r.dates.map(d=>d.slice(0,7)))];
  const choose=(p:string)=>{select(p);setSource("");};
  function drill(s:string) {setSource(s); requestAnimationFrame(()=>document.getElementById("historical-records")?.scrollIntoView({block:"start"}));}
  const costs=r.lines.filter(l=>l.cents!==null && l.cents<0 && l.source!=="day_totals").sort((a,b)=>Math.abs(b.cents!)-Math.abs(a.cents!));
  return <><section aria-label="Imported service report" className="owner-glass-panel my-3 min-w-0 space-y-3 rounded-2xl p-4 text-sm">
    <header><h2 className="text-lg font-semibold">{r.restaurant} · {compact?"Last imported service":focus?sections[focus][0]:"Historical service report"}</h2>
      <p className="text-zinc-300">{r.dates.length} service days · {r.dates[0]} through {r.dates.at(-1)}</p>
      <p className="text-xs text-zinc-400">{r.pos_bound?"Imported records · POS excluded from this report":"No connected live POS"} · Last material report import {r.last_import.replace("T"," ").slice(0,19)} UTC</p>
      {r.last_completed_import && <p className="text-xs">Last completed history pack import {r.last_completed_import.replace("T"," ")} UTC</p>}
      {r.first_original!==r.dates[0] && <p>Original pack dates {r.first_original} through {r.last_original}</p>}</header>
    {compact ? <><p>Latest service day {r.period} · paid till sales <strong>KES {money(r.lines[0]?.cents??null)}</strong></p>
      <Link className="underline" href="/eleven/reports">Open daily reports and source records</Link></> : <>
      <div className="flex flex-wrap items-end gap-2">
        <label>Imported day<select aria-label="Imported day" className="block rounded-lg bg-zinc-900 p-2" value={idx<0?"":period} onChange={e=>choose(e.target.value)}>
          <option disabled value="">Select day</option>{r.dates.map(d=><option key={d}>{d}</option>)}</select></label>
        <label>Month<select aria-label="Report month" className="block rounded-lg bg-zinc-900 p-2" value={months.includes(period)?period:""} onChange={e=>choose(e.target.value)}>
          <option disabled value="">Select month</option>{months.map(m=><option key={m}>{m}</option>)}</select></label>
        <button className={button} disabled={idx<1} onClick={()=>choose(r.dates[idx-1])}>Previous day</button>
        <button className={button} disabled={idx<0||idx+1>=r.dates.length} onClick={()=>choose(r.dates[idx+1])}>Next day</button>
        <button className={button} onClick={()=>choose(today())}>Today (EAT)</button></div>
      <h3 className="font-semibold">{period} · {ready?r.days+" imported service "+(r.days===1?"day":"days"):"Loading…"}</h3>
      {ready && r.originals.length>0 && !r.originals[0].startsWith(period) && <p>Original source dates {r.originals[0]} through {r.originals.at(-1)}</p>}
      {ready && (!r.days ? <p>No imported service record for this date. Sales and costs are unavailable.</p> : focus ? <div className="space-y-2">
        <p className="text-xs text-zinc-400">Restaurant-wide · {period} · original dated rows</p>
        {r.sections.some(s=>s.source===focus) ? <Records key={[period,focus].join("/")} period={period} source={focus}/> : <p>Source file unavailable for this selection.</p>}
        <Link href="/eleven/reports" className="underline">Open the full service report</Link></div> : <>
        <p className="text-xs text-zinc-400">Restaurant-wide · branch breakdown unavailable · day_totals.csv. Month totals sum each reported day to the cent.</p>
        <table className="w-full text-sm"><thead><tr><th className="text-left">P&amp;L line</th><th className="text-right">Signed KES</th></tr></thead>
        <tbody>{r.lines.map(l=><tr key={l.field} className="border-t border-white/10">
          <th scope="row" className="py-2 pr-2 text-left font-normal"><button className="text-left underline decoration-white/30" onClick={()=>drill(l.source)}>{l.label}</button></th>
          <td className="text-right tabular-nums">{money(l.cents)}</td></tr>)}</tbody></table>
        <p className="text-xs text-zinc-400">The reserve is a demo assumption. Shared overhead includes modeled labour accruals. Shift pay, actual tax and final net profit are unverified. Fractional source amounts can cause cent differences between rounded lines.</p>
        <button className={button} onClick={()=>exportReport(r)}>Download selected P&amp;L CSV</button>
        {costs.length>0 && <details open><summary className="font-medium">Largest operating deductions · KES</summary><ul>{costs.map(l=><li key={l.field} className="my-2">
          <div className="flex justify-between gap-2"><span>{l.label}</span><span className="tabular-nums">{money(l.cents)}</span></div>
          <div aria-hidden="true" className="mt-1 h-1 rounded bg-amber-200/70" style={{width:(100*Math.abs(l.cents!)/Math.abs(costs[0].cents!))+"%"}} /></li>)}</ul></details>}
        <section className="space-y-2"><h3 className="font-semibold">Service, suppliers and stock</h3>
          <p className="text-xs text-zinc-400">Dated service totals · supplier receipts and payments are cash or stock movements outside the modeled P&amp;L.</p>
          <dl>{r.operations.map(o=><div key={o.field} className="flex justify-between gap-2 border-t border-white/10 py-1">
            <dt><button className="text-left underline decoration-white/30" onClick={()=>drill(o.source)}>{o.label}</button></dt>
            <dd className="shrink-0 tabular-nums">{o.hundredths===null?"Not recorded":o.unit==="KES"?"KES "+money(o.hundredths):o.hundredths/100+" units"}</dd></div>)}</dl></section>
        {([["Dish sales",r.dishes,"till_lines"],["Booked expenses by category",r.expense_groups,"expenses"]] as const).map(([title,groups,table])=>groups.length>0 &&
          <details key={table} open><summary className="font-medium">{title} · KES</summary>
            <p className="my-1 text-xs text-zinc-400">{table}.csv · ranked by sum of recorded line amounts, rounded per row. {groups.length} groups.</p>
            <ol>{groups.slice(0,5).map(g=><li key={g.name} className="flex justify-between gap-3 border-t border-white/10 py-1">
              <span>{g.name}</span><span className="shrink-0 tabular-nums">{money(g.cents)}</span></li>)}</ol>
            <button className="mt-2 underline" onClick={()=>drill(table)}>View all source lines</button></details>)}
        <section id="historical-records" className="space-y-3"><h3 className="font-semibold">Source records · {period}</h3>
          <div className="flex flex-wrap gap-2">{Object.entries(sections).map(([key,[label]])=>{
            const part=r.sections.find(s=>s.source===key);
            return <button key={key} className={button} disabled={!part} aria-pressed={source===key} onClick={()=>drill(key)}>{label} · {part?part.rows.toLocaleString():"unavailable"}</button>;
          })}</div>
          {source && (r.sections.some(s=>s.source===source)?<Records key={[period,source].join("/")} period={period} source={source}/>:<p>This source file is unavailable.</p>)}</section>
      </>)}</>}
  </section>{children && <details className="owner-glass-panel p-4"><summary>Entered accounting ledger and month approval</summary>{children}</details>}</>;
}
