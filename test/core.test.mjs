import {test} from 'node:test';import assert from 'node:assert/strict';import {filterRows,score,ageDays,csvCell,safeUrl,priceBands} from '../docs/core.mjs';
const f={search:'',district:'',min:'',max:'',beds:'any',fresh:'any',quota:'any',sort:'recommended'};
const rows=[{id:1,title:'Căn hộ Bình Thạnh',district:'Bình Thạnh',price:150000,beds:2,mode:'buy',ownership:'unknown',lastSeen:'2026-09-12',baseScore:80},{id:2,title:'Studio',district:'Asok',price:500,beds:0,mode:'rent',lastSeen:'2026-07-01',baseScore:95}];const now=new Date('2026-09-12T12:00:00Z');
test('search tolerates accents and filters retain studios',()=>{assert.equal(filterRows(rows,{...f,search:'binh thanh'},now)[0].id,1);assert.equal(filterRows(rows,{...f,beds:'studio'},now)[0].id,2);assert.equal(filterRows(rows,{...f,beds:'2'},now).length,1);});
test('prices, dates and ownership do not imply unknown facts',()=>{assert.equal(filterRows(rows,{...f,min:'600'},now).length,1);assert.equal(filterRows(rows,{...f,fresh:'14'},now).length,1);assert.equal(filterRows(rows.filter(r=>r.mode==='buy'),{...f,quota:'stated'},now).length,0);});
test('freshness reduces old rankings without changing dates or base score',()=>{assert.ok(score(rows[0],now)>score(rows[1],now));assert.equal(rows[1].baseScore,95);assert.equal(ageDays(null,now),null);assert.equal(ageDays('2026-09-13',now),null);});
test('export and source links reject executable input',()=>{assert.equal(csvCell('=HYPERLINK("bad")'),'"\'=HYPERLINK(""bad"")"');assert.equal(safeUrl('javascript:alert(1)'),'');assert.equal(safeUrl('https://user:pass@example.com'),'');assert.equal(safeUrl('https://example.com/1'),'https://example.com/1');});

test('rental categories and verification leads stay separate',()=>{const rows=[{rentalCategory:'office',fitStatus:'match',price:500},{rentalCategory:'house',fitStatus:'match',price:500},{rentalCategory:'modernist_villa',fitStatus:'needs_verification',price:9000}]; const f={search:'',district:'',min:'',max:'',beds:'any',fresh:'any',quota:'any',sort:'recommended',category:'office',fit:'any'};assert.equal(filterRows(rows,f).length,1);assert.equal(filterRows(rows,{...f,category:'modernist_villa',fit:'match'}).length,0);assert.equal(filterRows(rows,{...f,category:'modernist_villa'}).length,1);});

test('nearest sort puts listings without a position last',()=>{const rows=[{price:1,distPvc:2.1},{price:1},{price:1,distPvc:0.3}];const f={search:'',district:'',min:'',max:'',beds:'any',fresh:'any',quota:'any',sort:'near'};assert.deepEqual(filterRows(rows,f).map(r=>r.distPvc),[0.3,2.1,undefined]);});

test('price bands follow the market and Saigon rents filter in million VND',()=>{
 assert.deepEqual(priceBands('bangkok','buy').at(-1),{label:'$300k–$400k',min:'300000',max:'400000'});
 assert.equal(priceBands('saigon','rent').at(-1).label,'Over 17m');
 const r=[{id:1,title:'a',price:385,localPrice:10e6,beds:1,mode:'rent'},{id:2,title:'b',price:654,localPrice:17e6,beds:3,mode:'rent'},{id:3,title:'c',price:300,localPrice:null,beds:1,mode:'rent'}];
 assert.deepEqual(filterRows(r,{...f,vnd:true,min:'8',max:'10'},now).map(x=>x.id),[1]);
 assert.deepEqual(filterRows(r,{...f,max:'400'},now).map(x=>x.id).sort(),[1,3]);});
