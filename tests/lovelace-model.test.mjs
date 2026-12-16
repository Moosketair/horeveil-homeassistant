import test from "node:test";
import assert from "node:assert/strict";
import {observeSnapshot, sources, distinctOptions, watchConnection, forecast, selectSource, dateLabel, translate} from "../custom_components/horeveil/frontend/model.js";

const start = "2026-03-29T00:00:00Z", end = "2026-03-29T08:00:00Z";
const now = Date.parse(start);
const row = {id:"b",alarm_id:"alarm",category_id:"cat",target_at:"2026-03-29T02:00:00Z"};
function source(changes={}) {
  return {entity_id:"sensor.phone",state:"valid",attributes:{horeveil_card_schema:1,
    forecast_until:end,generated_at:start,categories:[{id:"cat"}],coverage:[{category_id:"cat",complete_from:start}],
    occurrences:[row],...changes}};
}
test("installation selection requires one source or its exact configured id",() => {
  const x = source(), y = {...x,entity_id:"sensor.second"};
  const hass = {states:{"sensor.phone":x,"sensor.second":y}};
  assert.equal(selectSource(hass,{}),undefined);
  assert.equal(selectSource(hass,{entity:y.entity_id}),y);
  delete hass.states["sensor.second"];
  assert.equal(selectSource(hass,{entity:y.entity_id}),undefined);
  assert.equal(selectSource(hass,{}),x);
});
test("target order, tie, alarm and category selection",() => {
  const x = source({occurrences:[row,{...row,id:"a",alarm_id:"second"}]});
  assert.equal(forecast(x,{},now).row.id,"a");
  assert.equal(forecast(x,{alarms:["alarm"]},now).row.id,"b");
  assert.equal(forecast(x,{category:"missing"},now).status,"unknown");
});
test("boundary and coverage checks",() => {
  const future = source({forecast_until:"2026-03-29T01:00:00Z"});
  assert.equal(forecast(future,{},now).row.id,"b");
  const x = source({occurrences:[]});
  assert.equal(forecast(x,{},now).status,"empty");
  assert.equal(forecast(x,{alarms:["removed"]},now).status,"unknown");
  assert.equal(forecast(x,{},Date.parse(end)).status,"expired");
  assert.equal(forecast(x,{},now-1).status,"unavailable");
  x.attributes.coverage.push({category_id:null,complete_from:null});
  assert.equal(forecast(x,{},now).status,"unknown");
  assert.equal(forecast(x,{category:"cat"},now).status,"empty");
  x.attributes.coverage = null;
  assert.equal(forecast(x,{},now).status,"unknown");
});
test("sharing loss conceals old data; relative dates follow HA timezone",() => {
  assert.deepEqual(forecast({...source(),state:"not_shared"},{},now),{status:"not_shared"});
  assert.equal(dateLabel(Date.parse("2026-03-29T22:15Z"),now,"fr","Europe/Paris",true),"demain");
  assert.equal(dateLabel(Date.parse("2026-03-29T22:15Z"),now,"en","UTC",true),"today");
  assert.equal(translate("fr","normal"),"Son à l’heure cible");
});


test("reconnection requires fresh state collection even if hass object changes",() => {
  const x = source();
  const states = {[x.entity_id]:x};
  const online = {states,connected:true};
  const config = {entity:x.entity_id};
  assert.equal(selectSource(online,config),x);
  observeSnapshot({...online,connected:false});
  assert.equal(selectSource({...online},config),undefined);
  assert.deepEqual(sources({...online}),[]);
  const fresh = {...online,states:{[x.entity_id]:{...x,state:"not_shared",attributes:{horeveil_card_schema:1}}}};
  assert.equal(forecast(selectSource(fresh,config),config,now).status,"not_shared");
});
test("duplicate labels are distinguishable; filters never migrate to matching IDs on another phone",() => {
  const x = source(), y = {...source(),entity_id:"sensor.second"};
  const hass = {states:{[y.entity_id]:y}};
  const filter = {category:"cat",alarms:["alarm"]};
  assert.equal(selectSource(hass,filter),undefined);
  assert.equal(selectSource(hass,{entity:x.entity_id,...filter}),undefined);
  assert.equal(selectSource(hass,{entity:y.entity_id,...filter}),y);
  const items = [x,y].map(s => ({label:"Phone",value:s.entity_id}));
  assert.deepEqual(distinctOptions(items).map(o=>o.label),["Phone · sensor.phone","Phone · sensor.second"]);
});
test("connection listeners are attached once and removed on detach",() => {
  const callbacks = new Map(), connection = {
    addEventListener(name,fn) { assert.ok(!callbacks.has(name)); callbacks.set(name,fn); },
    removeEventListener(name,fn) { assert.equal(callbacks.get(name),fn);callbacks.delete(name); }
  };
  const x = source();
  const component = {isConnected:true,_hass:{states:{[x.entity_id]:x},connection},update(){}};
  watchConnection(component); watchConnection(component);
  assert.equal(callbacks.size,2);
  callbacks.get("disconnected")();callbacks.get("ready")();
  assert.equal(selectSource(component._hass,{entity:x.entity_id}),undefined);
  component.isConnected=false; watchConnection(component);
  assert.equal(callbacks.size,0);
});
test("editor initializes its form, pins its first filter and conceals old labels",async () => {
  const elements = new Map();
  globalThis.customElements = {get:key=>elements.get(key),define:(key,type)=>elements.set(key,type)};
  globalThis.HTMLElement = class extends EventTarget {
    attachShadow() {
      this.shadowRoot = {append(form) {
        assert.deepEqual(form.schema, []);
        assert.deepEqual(form.data, {});
      }};
    }
  };
  globalThis.document = {createElement:()=>new EventTarget()};
  const originalNow = Date.now;
  let editorNow = Date.parse(start);
  Date.now = () => editorNow;
  try {
    await import("../custom_components/horeveil/frontend/editor.js");
    const editor = new (elements.get("horeveil-next-alarm-editor"))();
    const x = source({phone_name:"Private phone",categories:[{id:"cat",label:"Private category"}]});
    const states = {[x.entity_id]:x};
    editor.setConfig({type:"custom:horeveil-next-alarm"});
    editor.hass = {states,connected:true};
    editor.changed({...editor.form.data,category:"cat"});
    assert.equal(editor.config.entity,x.entity_id);
    assert.equal(editor.config.category,"cat");
    editor.hass = {states,connected:false};
    assert.ok(!JSON.stringify(editor.form.schema).includes("Private"));
    editor.hass = {states,connected:true};
    assert.ok(!JSON.stringify(editor.form.schema).includes("Private"));
    editor.hass = {states:{...states},connected:true};
    assert.ok(JSON.stringify(editor.form.schema).includes("Private category"));
    editorNow = Date.parse(end);
    editor.update();
    assert.ok(!JSON.stringify(editor.form.schema).includes("Private"));
    editorNow = Date.parse(start);
    editor.update();
    assert.ok(JSON.stringify(editor.form.schema).includes("Private category"));
    const y = {...x,entity_id:"sensor.second"};
    editor.hass = {states:{[y.entity_id]:y}};
    const category = editor.form.schema.find(f=>f.name==="category");
    assert.ok(!JSON.stringify(category).includes("Private category"));
  } finally {
    Date.now = originalNow;
    delete globalThis.HTMLElement;
    delete globalThis.customElements;
    delete globalThis.document;
  }
});
