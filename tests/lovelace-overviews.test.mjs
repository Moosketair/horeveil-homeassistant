import test from "node:test";
import assert from "node:assert/strict";
import {alarmRows,civilClock,covered,forecastData,periods,planningRows} from "../custom_components/horeveil/frontend/overview-model.js";
import {forecastDelay} from "../custom_components/horeveil/frontend/model.js";

const start = "2026-03-28T22:00:00Z";
const now = Date.parse("2026-03-28T22:15:00Z");
const end = "2026-04-04T22:00:00Z";
const shared = {id:"a",category_id:"bedroom",name:"Matin"};
const empty = {id:"b",category_id:"bedroom",name:"Matin"};
const row = {id:"row-a",alarm_id:shared.id,category_id:shared.category_id,name:"Matin",
  sound_start:"2026-03-28T22:55:00Z",target_at:"2026-03-28T23:05:00Z"};
const coverage = [{category_id:"bedroom",complete_from:start},{category_id:null,complete_from:start}];

function sensor(attributes = {}, state = "valid") {
  return {state,attributes:{horeveil_card_schema:1,generated_at:start,forecast_until:end,
    forecast_end:end,coverage,categories:[{id:"bedroom"}],alarms:[shared,empty],occurrences:[row],...attributes}};
}

test("Keeps authorized alarm with no occurrence distinct from a homonymous alarm with an occurrence", () => {
  const data = forecastData(sensor(),{},now);
  assert.deepEqual(alarmRows(data,now).map(alarm => [alarm.id,alarm.next?.id]),[["a","row-a"],["b",undefined]]);
  assert.equal(covered(data,{alarms:["b"]},now,Date.parse(end)),true);
  const filtered = forecastData(sensor(),{alarms:["b"]},now);
  assert.deepEqual(alarmRows(filtered,now).map(alarm => alarm.id),["b"]);
});

test("Does not infer an empty selection when a filter no longer refers to an authorized alarm", () => {
  const config = {alarms:["withdrawn"]};
  const data = forecastData(sensor({alarms:[shared]}),config,now);
  assert.equal(data.unknownSelection,true);
  assert.equal(covered(data,config,now,Date.parse(end)),false);
  assert.equal(forecastData(sensor({alarms:null}),{},now).alarms.size,1);
});

test("Requires completeness across matching categories and rejects horizons beyond forecast", () => {
  const config = {alarms:["a"]};
  const moved = {...row,category_id:"other"};
  const incomplete = sensor({
    occurrences:[moved], categories:[{id:"bedroom"},{id:"other"}],
    coverage:[...coverage,{category_id:"other",complete_from:null}],
  });
  const data = forecastData(incomplete,config,now);
  assert.equal(covered(data,config,now,Date.parse(end)),false);
  assert.equal(alarmRows(data,now)[0].next.category_id,"other");
  const oldCategory = {...config,category:"bedroom"};
  const incompatible = forecastData(incomplete,oldCategory,now);
  assert.equal(incompatible.unknownSelection,true);
  assert.equal(covered(incompatible,oldCategory,now,Date.parse(end)),false);
  assert.equal(covered(forecastData(sensor(),{},now),{},now,Date.parse(end)+1),false);
  assert.equal(covered(forecastData(sensor({coverage:null}),{},now),{},now,Date.parse(end)),false);
});

test("Calendar day boundaries follow local time including the 23-hour DST day", () => {
  const clock = civilClock("Europe/Paris");
  const windows = periods(clock,now,0,3);
  assert.equal(windows[0].from,now);
  assert.equal(windows[0].to,Date.parse("2026-03-28T23:00:00Z"));
  assert.equal(windows[1].to-windows[1].from,23*3_600_000);
  const plan = planningRows(forecastData(sensor(),{},now),windows);
  assert.deepEqual(plan.map(day => day.rows.length),[0,1,0]);
});

test("Planning counts targets, including explicit rows beyond coverage, and orders ties by identity", () => {
  const rows = [row,{...row,id:"00"},{...row,id:"last",sound_start:end,target_at:end}];
  const data = forecastData(sensor({occurrences:rows}),{},now);
  assert.deepEqual(planningRows(data,[{day:now,from:now,to:Date.parse(end)+1000}])[0].rows.map(item => item.id),
    ["00","row-a","last"]);
});

test("Unavailable, expired and withdrawn states never yield old alarm metadata", () => {
  for (const [source,status] of [[undefined,"unavailable"],[sensor({},"expired"),"expired"],
                                [sensor({},"not_shared"),"not_shared"]]) {
    assert.deepEqual(forecastData(source,{},now),{status});
  }
  assert.deepEqual(forecastData(sensor({forecast_until:start}),{},now),{status:"expired"});
});

test("Local clock checks resume valid sensor snapshots after either boundary", () => {
  const pending = sensor();
  assert.equal(forecastDelay(pending,Date.parse(start)-15),15);
  assert.equal(forecastDelay(pending,Date.parse(end)-20),20);
  assert.equal(forecastDelay(pending,Date.parse(end)+100_000),60_000);
});
