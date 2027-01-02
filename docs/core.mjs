export const fold=value=>String(value??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/g,'d').toLowerCase();
export function ageDays(value,now=new Date()) {const date=Date.parse(value+'T00:00:00Z');const age=Math.floor((Date.UTC(now.getFullYear(),now.getMonth(),now.getDate())-date)/86400000);return Number.isFinite(age)&&age>=0?age:null;}
export function score(row,now=new Date()){const age=ageDays(row.lastSeen,now);return age===null?0:Math.round(Math.max(0,Math.min(row.suspect?50:100,Number(row.baseScore)||0))*2**(-Math.max(0,age-14)/45));}
// Price bands offered as one-tap filters. Saigon rents are read in million VND, everything else in USD.
export const inVnd=(city,mode)=>city==='saigon'&&mode==='rent';
export function priceBands(city,mode){const k=n=>'$'+n/1000+'k',d=n=>'$'+n,m=n=>n+'m';
 const [edges,name,last]=mode==='buy'?[[100000,150000,200000,300000,400000],k,false]:inVnd(city,mode)?[[8,10,12,17],m,true]:[[400,500,600],d,true];
 const out=[{label:'Any price',min:'',max:''}];edges.forEach((e,i)=>out.push({label:i?name(edges[i-1])+'–'+name(e):'Up to '+name(e),min:i?String(edges[i-1]):'',max:String(e)}));
 if(last)out.push({label:'Over '+name(edges.at(-1)),min:String(edges.at(-1)),max:''});return out;}
const priceOf=(r,f)=>f.vnd?(r.localPrice??NaN)/1e6:r.price;
export function filterRows(rows,f,now=new Date()) {return rows.filter(r=>{
 if(f.category&&r.rentalCategory!==f.category)return false;
 if(f.fit&&f.fit!=='any'&&r.fitStatus!==f.fit)return false;
 if(f.search&&!fold([r.title,r.district,r.position].join(' ')).includes(fold(f.search).trim()))return false;
 if(f.district&&r.district!==f.district)return false;
 if(f.min!==''&&!(priceOf(r,f)>=Number(f.min)))return false;if(f.max!==''&&!(priceOf(r,f)<=Number(f.max)))return false;
 if(f.beds==='studio'&&r.beds!==0)return false;if(!['any','studio'].includes(f.beds)&&(r.beds==null||r.beds<Number(f.beds)))return false;
 if(f.fresh!=='any'){const age=ageDays(r.lastSeen,now);if(age===null||age>Number(f.fresh))return false;}
 if(f.quota!=='any'&&r.mode==='buy'&&r.ownership!==f.quota)return false;
 if(f.photo&&!r.image)return false;if(f.watchlist&&!r.watchlist)return false;return true;
 }).sort((a,b)=>f.sort==='price-low'?a.price-b.price:f.sort==='price-high'?b.price-a.price:f.sort==='area'?(b.area||0)-(a.area||0):f.sort==='near'?(a.distPvc??99)-(b.distPvc??99):f.sort==='newest'?(b.lastSeen||'').localeCompare(a.lastSeen||''):score(b,now)-score(a,now)||(b.lastSeen||'').localeCompare(a.lastSeen||''));}
export function csvCell(value){let s=String(value??'');if(/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replaceAll('"','""')+'"';}
export const safeUrl=value=>{try{const u=new URL(value);return ['https:','http:'].includes(u.protocol)&&!u.username&&!u.password?u.href:'';}catch{return '';}};
