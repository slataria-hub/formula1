import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {buildModel,sessionPodium} from '../web/preview/model.mjs';

const source=readFileSync(new URL('../web/preview/app.mjs',import.meta.url),'utf8');
const pure=source.split('// F1010_PURE_BEGIN\n')[1].split('// F1010_PURE_END')[0];
const driverRaceWins=new Function('sessionPodium',`${pure};return driverRaceWins;`)(sessionPodium);
const fixture=()=>{const d=JSON.parse(readFileSync(new URL('../examples/synthetic-dataset.json',import.meta.url)));d.datasetStatus='draft';return d;};

test('driver drilldown lists only final race wins in date order',()=>{
 const d=fixture(),base=d.events[0];
 assert.deepEqual(driverRaceWins(buildModel(d),2026,'test:a').map(e=>e.id),[base.id]);
 const later={...structuredClone(base),id:'test:later',round:3,date:'2026-05-01'};
 const earlier={...structuredClone(base),id:'test:earlier',round:2,date:'2026-03-01'};
 const sprint={...structuredClone(base),id:'test:sprint',date:'2026-02-01',sessions:[{...structuredClone(base.sessions[0]),id:'test:sprint-session',kind:'sprint'}]};
 const provisional={...structuredClone(base),id:'test:provisional',date:'2026-01-01'};provisional.sessions[0].status='provisional';
 d.events.push(later,earlier,sprint,provisional);
 assert.deepEqual(driverRaceWins(buildModel(d),2026,'test:a').map(e=>e.id),[base.id,'test:earlier','test:later']);
 assert.deepEqual(driverRaceWins(buildModel(d),2026,'test:none'),[]);
 assert.deepEqual(driverRaceWins(buildModel(d),2027,'test:a'),[]);
});

test('driver drilldown excludes ambiguous first place',()=>{
 const d=fixture();d.events[0].sessions[0].results[1].position=1;
 assert.deepEqual(driverRaceWins(buildModel(d),2026,'test:a'),[]);
});
