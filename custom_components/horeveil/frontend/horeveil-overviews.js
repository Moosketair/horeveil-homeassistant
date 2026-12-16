import {NextAlarmEditor} from "./editor.js";
import {dateLabel, element, forecastDelay, observeSnapshot, selectSource, sources, watchConnection} from "./model.js";
import {alarmRows, civilClock, covered, forecastData, overviewLabel, periods, planningRows} from "./overview-model.js";

const css = `
:host { display:block; min-width:0; container-type:inline-size }
ha-card { padding:clamp(10px,4cqi,23px); color:var(--primary-text-color); overflow-wrap:anywhere }
header { display:flex; align-items:center; gap:7px; color:var(--secondary-text-color); font-size:.875rem; font-weight:600 }
header span { min-width:0 }
ha-icon { --mdc-icon-size:17px }
section, ul { margin:8px 0 0; padding:0 }
ul { list-style:none }
li { display:flex; align-items:center; justify-content:space-between; gap:4px 12px; padding:6px 0 }
li + li, section + section { border-top:var(--ha-card-border-width,1px) solid var(--divider-color) }
section + section { padding-top:7px }
.summary { margin-top:12px }
.measure, time { font-variant-numeric:tabular-nums; letter-spacing:-.045em; font-weight:650; line-height:1 }
.measure { display:block; font-size:clamp(2rem,14cqi,3.8rem) }
time { font-size:clamp(1.05rem,6.6cqi,2rem); white-space:nowrap; flex-shrink:0 }
.name { font-weight:600 }
small, .muted, h3 { display:block; font-size:.81rem; color:var(--secondary-text-color); line-height:1.35 }
small, .name { min-width:0 }
h3 { margin:0; font-weight:600 }
p { margin:5px 0 0 }
section ul { margin-top:2px }
button { margin-top:8px; padding:4px 0; border:0; background:none; color:var(--primary-color); font:inherit; cursor:pointer }
@container (max-width:145px) { li { flex-wrap:wrap } }
`;

const cardDefinitions = {
  alarms: {
    tag:"horeveil-my-alarms", icon:"mdi:alarm-multiple", columns:6,
    fields:["category","date","activation","first_sound"], defaults:["category","date"],
  },
  planning: {
    tag:"horeveil-planning", icon:"mdi:calendar-clock", columns:6,
    fields:["category","first_sound"], defaults:[],
    choices:[{name:"horizon",default:"7",choices:["1","3","7","14","30"]}],
  },
  summary: {
    tag:"horeveil-summary", icon:"mdi:chart-box-outline", columns:6,
    fields:["phone","sync","coverage"], defaults:["phone","sync","coverage"],
    choices:[{name:"period",default:"tomorrow",choices:["today","tomorrow","week"]}],
  },
};

const PAGE_SIZE = 50;

function cell(className, text) {
  const node = element("div",text);
  node.className = className;
  return node;
}

function alarmTime(stamp, ctx) {
  const node = element("time",ctx.time.format(Date.parse(stamp)));
  node.dateTime = stamp;
  return node;
}

function firstSound(row, ctx) {
  const sound = Date.parse(row.sound_start), target = Date.parse(row.target_at);
  return ctx.t("first_sound")+" · "+(ctx.clock.day(sound) === ctx.clock.day(target)
    ? ctx.time.format(sound) : ctx.dateTime.format(sound));
}

function addMore(card, context, count) {
  if (count <= context.limit) return;
  const more = element("button",context.t("more"));
  more.type = "button";
  more.addEventListener("click",context.more);
  card.append(more);
}

function renderAlarms(card, data, ctx) {
  const rows = alarmRows(data,ctx.now);
  if (!Array.isArray(data.attrs.alarms)) card.append(cell("muted",ctx.t("list_partial")));
  if (data.unknownSelection) card.append(cell("muted",ctx.t("selection_unknown")));
  if (!rows.length) {
    if (Array.isArray(data.attrs.alarms) && !data.unknownSelection) {
      card.append(cell("muted",ctx.t("no_alarms")));
    }
    return;
  }
  const list = element("ul");
  for (const alarm of rows.slice(0,ctx.limit)) {
    const row = element("li");
    const detail = element("div");
    const sameCategory = !alarm.next || alarm.next.category_id === alarm.category_id;
    detail.append(cell("name",alarm.next?.name || (sameCategory ? alarm.name : null) || ctx.t("unnamed")));
    const category = ctx.categories.get(alarm.next ? alarm.next.category_id : alarm.category_id);
    if (ctx.show("category") && category) detail.append(element("small",category));
    if (alarm.next) {
      if (ctx.show("date")) {
        detail.append(element("small",dateLabel(Date.parse(alarm.next.target_at),ctx.now,ctx.lang,ctx.zone,true)));
      }
      if (ctx.show("first_sound")) {
        detail.append(element("small",firstSound(alarm.next,ctx)));
      }
    } else {
      const scope = {...ctx.config, alarms:[alarm.id]};
      const individual = {...data, unknownSelection:false};
      const complete = covered(individual,scope,ctx.now,Date.parse(data.attrs.forecast_end));
      detail.append(element("small",ctx.t(complete ? "no_occurrence" : "next_unknown")));
    }
    if (ctx.show("activation") || !alarm.next) detail.append(element("small",ctx.t("activation_unknown")));
    row.append(detail);
    if (alarm.next) row.append(alarmTime(alarm.next.target_at,ctx));
    list.append(row);
  }
  card.append(list);
  addMore(card,ctx,rows.length);
}

function renderPlanning(card, data, ctx) {
  const requested = String(ctx.config.horizon);
  const horizon = cardDefinitions.planning.choices[0].choices.includes(requested) ? Number(requested) : 7;
  const days = planningRows(data,periods(ctx.clock,ctx.now,0,horizon));
  if (data.unknownSelection) card.append(cell("muted",ctx.t("selection_unknown")));
  const total = days.reduce((sum,day) => sum + day.rows.length,0);
  let remaining = ctx.limit;
  for (const day of days) {
    if (remaining <= 0 && day.rows.length) break;
    const section = element("section");
    section.append(element("h3",ctx.date.format(day.day)));
    const full = covered(data,ctx.config,day.from,day.to);
    if (!full || !day.rows.length) {
      const outside = day.from >= Date.parse(data.attrs.forecast_end);
      section.append(element("small",ctx.t(full ? "no_day" : outside ? "outside" : "partial_day")));
    }
    const list = element("ul");
    for (const alarm of day.rows.slice(0,Math.max(0,remaining))) {
      const row = element("li");
      const detail = element("div");
      detail.append(cell("name",alarm.name || ctx.t("unnamed")));
      const category = ctx.categories.get(alarm.category_id);
      if (ctx.show("category") && category) detail.append(element("small",category));
      if (ctx.show("first_sound") && alarm.target_at !== alarm.sound_start) {
        detail.append(element("small",firstSound(alarm,ctx)));
      }
      row.append(detail,alarmTime(alarm.target_at,ctx));
      list.append(row);
    }
    remaining -= day.rows.length;
    if (list.childElementCount) section.append(list);
    card.append(section);
  }
  addMore(card,ctx,total);
}

function renderSummary(card, data, ctx) {
  const period = ["today","tomorrow","week"].includes(ctx.config.period) ? ctx.config.period : "tomorrow";
  const windows = periods(ctx.clock,ctx.now,period === "tomorrow" ? 1 : 0,period === "week" ? 7 : 1);
  const {attrs} = data;
  const count = planningRows(data,windows).reduce((sum,day) => sum + day.rows.length,0);
  const complete = windows.length && covered(data,ctx.config,windows[0].from,windows.at(-1).to);
  const section = element("section");
  section.className = "summary";
  section.append(cell("muted",ctx.t(period)));
  if (complete || count > 0) {
    section.append(cell("measure",new Intl.NumberFormat(ctx.lang).format(count)));
    const key = (complete ? "planned" : "known") + (count === 1 ? "_one" : "_many");
    section.append(cell("name",ctx.t(key)));
  }
  if (!complete) section.append(element("small",ctx.t("partial_day")));
  if (data.unknownSelection) section.append(element("small",ctx.t("selection_unknown")));
  card.append(section);
  const metadata = element("section");
  if (ctx.show("phone") && attrs.phone_name) metadata.append(element("small",attrs.phone_name));
  if (ctx.show("sync") && attrs.received_at) {
    metadata.append(element("small",ctx.t("sync")+" · "+ctx.dateTime.format(Date.parse(attrs.received_at))));
  }
  if (ctx.show("coverage")) {
    metadata.append(element("small",ctx.t("valid_until").replace("{date}",ctx.dateTime.format(Date.parse(attrs.forecast_until)))));
    metadata.append(element("small",ctx.t("window_end").replace("{date}",ctx.dateTime.format(Date.parse(attrs.forecast_end)))));
  }
  if (metadata.childElementCount) card.append(metadata);
}

const render = {alarms:renderAlarms,planning:renderPlanning,summary:renderSummary};

for (const [kind, definition] of Object.entries(cardDefinitions)) {
  const editorTag = definition.tag+"-editor";
  class OverviewEditor extends NextAlarmEditor {
    static extended = true;
    static labels = overviewLabel;
    static extraFields = definition.choices ?? [];
    static displayFields = definition.fields;
    static defaultDisplay = definition.defaults;
  }

  class OverviewCard extends HTMLElement {
    constructor() {
      super();
      this.attachShadow({mode:"open"});
      this.styleSheet = element("style",css);
      this.limit = PAGE_SIZE;
      this.onWake = () => this.update();
    }

    static getConfigElement() { return element(editorTag); }
    static getStubConfig(hass) {
      const available = sources(hass);
      return {type:"custom:"+definition.tag,...(available.length === 1 ? {entity:available[0].entity_id} : {})};
    }

    setConfig(config) {
      if (config.alarms != null && (!Array.isArray(config.alarms) || config.alarms.some(id => typeof id !== "string"))) {
        throw new Error("Horéveil: alarms must be a list of alarm IDs");
      }
      this.config = config;
      this.limit = PAGE_SIZE;
      this.update();
    }
    set hass(value) {
      const previous = this._hass;
      observeSnapshot(value);
      this._hass = value;
      watchConnection(this);
      if (this.source !== selectSource(value,this.config ?? {}) || !this.source
          || previous?.locale !== value.locale || previous?.config !== value.config
          || previous?.language !== value.language) this.update();
    }
    connectedCallback() {
      watchConnection(this);
      document.addEventListener("visibilitychange",this.onWake);
      window.addEventListener("pageshow",this.onWake);
      this.update();
    }
    disconnectedCallback() {
      watchConnection(this);
      document.removeEventListener("visibilitychange",this.onWake);
      window.removeEventListener("pageshow",this.onWake);
      clearTimeout(this.timer);
    }
    getCardSize() { return kind === "summary" ? 3 : 4; }
    getGridOptions() { return {columns:definition.columns,rows:"auto",min_columns:3}; }

    update() {
      clearTimeout(this.timer);
      if (!this.isConnected || !this._hass || !this.config) return;
      const config = this.config;
      const now = Date.now();
      const lang = this._hass.locale?.language || this._hass.language || "en";
      const zone = this._hass.locale?.time_zone === "local" ? undefined : this._hass.config?.time_zone;
      const t = key => overviewLabel(lang,key);
      const source = this.source = selectSource(this._hass,config);
      const data = forecastData(source,config,now);
      const card = element("ha-card");
      const heading = element("header");
      const icon = element("ha-icon");
      icon.setAttribute("icon",config.icon || definition.icon);
      heading.append(icon,element("span",config.title || t(kind+"_title")));
      card.append(heading);
      if (data.status !== "valid") {
        const ambiguous = !config.entity && !source && sources(this._hass).length > 1;
        card.append(cell("muted",t(ambiguous ? "choose" : data.status)));
      } else {
        const clock = civilClock(zone);
        const context = {
          config, now, lang, zone, t, clock, limit:this.limit,
          time:new Intl.DateTimeFormat(lang,{timeZone:zone,hour:"2-digit",minute:"2-digit"}),
          date:new Intl.DateTimeFormat(lang,{timeZone:zone,weekday:"long",month:"long",day:"numeric"}),
          dateTime:new Intl.DateTimeFormat(lang,{timeZone:zone,dateStyle:"medium",timeStyle:"short"}),
          categories:new Map((data.attrs.categories ?? []).map(item => [item.id,item.label])),
          show:key => config.show?.[key] ?? definition.defaults.includes(key),
          more:() => { this.limit += PAGE_SIZE; this.update(); },
        };
        render[kind](card,data,context);
        if (!document.hidden) {
          let delay = Math.min(forecastDelay(source,now),clock.start(clock.day(now)+86_400_000)-now);
          for (const row of data.occurrences) {
            const deadline = Date.parse(row.target_at)+1;
            if (deadline > now) delay = Math.min(delay,deadline-now);
          }
          // Max delay also resynchronizes layout after a manual clock change.
          this.timer = setTimeout(this.onWake,delay);
        }
      }
      if (data.status !== "valid" && source?.state === "valid" && !document.hidden) {
        this.timer = setTimeout(this.onWake,forecastDelay(source,now));
      }
      this.shadowRoot.replaceChildren(this.styleSheet,card);
    }
  }

  if (!customElements.get(editorTag)) customElements.define(editorTag,OverviewEditor);
  if (!customElements.get(definition.tag)) customElements.define(definition.tag,OverviewCard);
  window.customCards ??= [];
  if (!window.customCards.some(card => card.type === definition.tag)) {
    window.customCards.push({type:definition.tag,name:"Horéveil · "+overviewLabel("fr",kind+"_title"),preview:true});
  }
}
