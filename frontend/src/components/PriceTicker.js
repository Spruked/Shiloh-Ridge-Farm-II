import { useEffect, useState } from "react";
import axios from "axios";
import { getApiBaseUrl } from "../lib/backend";

const API = getApiBaseUrl();
const keys = [["sheep","SHEEP / LAMB AUCTION"],["hog","DIRECT HOGS"],["cattle","5-AREA LIVE CATTLE"]];
const number = (value) => value === null || value === undefined || value === "" ? null : Number.isFinite(Number(value)) ? Number(value) : null;
const priceText = value => value.toLocaleString("en-US",{minimumFractionDigits:2,maximumFractionDigits:2});
function normalize(item) {
  const p = number(item?.price);
  return { price: p !== null && p > 0 ? p : null, change: number(item?.change),
    unit: item?.unit || "cwt", source: item?.source || "Unavailable",
    basis: item?.basis || null, asOf: number(item?.as_of), stale: item?.stale !== false, reportDate: item?.report_date || null };
}

export default function PriceTicker() {
  const [data,setData]=useState({});
  const [failed,setFailed]=useState(false);
  useEffect(()=>{
    let active=true;
    const controller=new AbortController();
    async function refresh(){
      try{
        const response=await axios.get(API+"/ticker",{timeout:45000,signal:controller.signal});
        if(!active)return;
        setData(Object.fromEntries(keys.map(([k])=>[k,normalize(response.data?.[k])])));
        setFailed(false);
      }catch{
        if(active)setFailed(true);
      }
    }
    refresh();
    const interval=setInterval(refresh,60000);
    return()=>{active=false;clearInterval(interval);controller.abort();};
  },[]);
  return <div className="bg-[#0f5132] text-white py-3 overflow-hidden" data-testid="price-ticker">
    <div className="ticker-animation flex gap-12 whitespace-nowrap motion-reduce:animate-none">
      {[0,1,2].map(i=><div key={i} className="flex gap-12 items-center" aria-hidden={i>0}>
        {keys.map(([k,label])=>{
          const item=data[k] || normalize(null);
          const date=item.reportDate || (item.asOf && item.asOf>0 ? new Date(item.asOf*1000).toLocaleString("en-US",{timeZone:"America/Chicago",timeZoneName:"short"}) : "");
          const change=item.change;
          return <div className="flex items-center gap-3" data-testid={"ticker-"+k} key={k}>
            <strong>{label}:</strong>
            {item.price===null?<span>Unavailable · No published quote</span>:<>
              <span className="text-lg">${priceText(item.price)}/{item.unit}</span>
              {change!==null&&change!==0&&<span className={change>0?"text-green-300":"text-red-300"}>{change>0?"▲":"▼"} {priceText(Math.abs(change))}</span>}
              <span className="text-xs">{failed||item.stale?"Last published · ":"Latest report · "}{item.source}{item.basis?" · "+item.basis:""}{date?" · "+date:""}</span>
            </>}
          </div>;
        })}
      </div>)}
    </div>
  </div>;
}
