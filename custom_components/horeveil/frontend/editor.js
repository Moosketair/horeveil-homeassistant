import {distinctOptions, forecastDelay, forecastStatus, observeSnapshot, snapshotReady, watchConnection, element, fields, selectSource, sources, translate, visible} from "./model.js";

export class NextAlarmEditor extends HTMLElement {
  static extraFields = [];
  static displayFields = fields;
  static defaultDisplay = null;
  static extended = false;
  static labels = translate;

  fieldVisible(config, key) {
    const defaults = this.constructor.defaultDisplay;
    return defaults ? (config.show?.[key] ?? defaults.includes(key)) : visible(config,key);
  }
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.form = element("ha-form");
    // The form can render before Lovelace supplies both config and hass.
    this.form.schema = [];
    this.form.data = {};
    this.form.addEventListener("value-changed",event => this.changed(event.detail.value));
    this.shadowRoot.append(this.form);
    this.onWake = () => this.update();
  }
  setConfig(config) { this.config = {...config}; this.update(); }
  set hass(value) {
    const prev = this._hass;
    observeSnapshot(value);
    this._hass = value;
    watchConnection(this);
    const ready = snapshotReady(value);
    const availabilityChanged = ready !== this.lastReady;
    this.lastReady = ready;
    if (availabilityChanged || prev?.states !== value.states || prev?.language !== value.language || prev?.locale !== value.locale) this.update();
  }
  connectedCallback() {
    watchConnection(this);
    document.addEventListener("visibilitychange",this.onWake);
    window.addEventListener("pageshow",this.onWake);
    this.update();
  }
  disconnectedCallback() {
    watchConnection(this);
    clearTimeout(this.timer);
    document.removeEventListener("visibilitychange",this.onWake);
    window.removeEventListener("pageshow",this.onWake);
  }
  changed(value) {
    const next = {...this.config,...value,show:{...this.config.show}};
    for (const key of this.constructor.displayFields) {
      next.show[key] = value["show_"+key] ?? this.fieldVisible(this.config,key);
      delete next["show_"+key];
    }
    if (next.entity !== (this.config.entity || "") && (this.config.entity || next.entity !== this.filterSource)) {
      delete next.category;
      delete next.alarms;
    }
    if (!next.entity && (next.category || next.alarms?.length)) {
      if (this.filterSource && selectSource(this._hass,{})?.entity_id === this.filterSource) {
        next.entity = this.filterSource;
      } else {
        delete next.category;
        delete next.alarms;
      }
    }
    for (const key of ["entity","category","title","icon","accent"]) if (!next[key]) delete next[key];
    if (this.config.entity && !next.entity) this.autoSource = undefined;
    this.config = next;
    this.update();
    this.dispatchEvent(new CustomEvent("config-changed",{detail:{config:next},bubbles:true,composed:true}));
  }
  update() {
    clearTimeout(this.timer);
    if (!this.config || !this._hass) return;
    const h = this._hass, c = this.config;
    const lang = h.locale?.language || h.language;
    const options = sources(h);
    if (!c.entity && !c.category && !c.alarms?.length && !this.autoSource && options.length === 1) {
      this.autoSource = options[0].entity_id;
    }
    const source = selectSource(h,c.entity || c.category || c.alarms?.length ? c : {entity:this.autoSource});
    this.filterSource = source?.entity_id;
    const definition = this.constructor;
    const t = key => definition.labels(lang,key);
    const data = {...c,entity:c.entity || source?.entity_id || "",category:c.category || "",alarms:c.alarms || []};
    if (!definition.extended) {
      Object.assign(data,{layout:c.layout || "standard",motion:c.motion !== false,relative:c.relative !== false});
    }
    for (const key of definition.displayFields) data["show_"+key] = this.fieldVisible(c,key);
    for (const field of definition.extraFields) data[field.name] ??= field.default;
    const option = (value,label) => ({value,label:label || value});
    const select = (name,options,multiple=false) => ({name,selector:{select:{options,multiple,mode:"dropdown"}}});
    const now = Date.now();
    const sourceOptions = options.map(s => option(s.entity_id,
      forecastStatus(s,now) === "valid" ? s.attributes.phone_name : null));
    if (c.entity && !sourceOptions.some(o => o.value === c.entity)) sourceOptions.push(option(c.entity));
    const a = forecastStatus(source,now) === "valid" ? source.attributes : {};
    const cats = (a.categories || []).map(x => option(x.id,x.label));
    if (c.category && !cats.some(x => x.value === c.category)) cats.push(option(c.category,t("unavailable")));
    const alarms = new Map((a.occurrences || []).filter(r => r.alarm_id && (!c.category || r.category_id === c.category)).map(r => [r.alarm_id,r.name || r.alarm_id]));
    if (definition.extended) {
      for (const alarm of a.alarms || []) {
        if (!c.category || alarm.category_id === c.category) {
          alarms.set(alarm.id, alarm.name || alarms.get(alarm.id) || alarm.id);
        }
      }
    }
    for (const id of c.alarms || []) if (!alarms.has(id)) alarms.set(id,t("unavailable"));
    this.form.hass = h;
    this.form.computeLabel = ({name,title}) => title || t(name.startsWith("show_") ? name.slice(5) : ({entity:"source",title:"title_field"}[name] || name));
    const schema = [
      select("entity",[option("",t("auto")),...distinctOptions(sourceOptions)]),
      select("category",[option("",t("all")),...distinctOptions(cats)]),
      select("alarms",distinctOptions(Array.from(alarms,([id,label]) => option(id,label))),true),
      ...(definition.extended
        ? definition.extraFields.map(field => select(field.name,field.choices.map(value => option(value,t(value)))))
        : [select("layout",["compact","standard","horizontal"].map(v => option(v,t(v))))]),
      {name:"title",selector:{text:{}}},{name:"icon",selector:{icon:{}}},
      ...(!definition.extended ? [{name:"",type:"expandable",title:lang?.startsWith("fr") ? "Apparence" : "Appearance",schema:[
        {name:"accent",selector:{text:{suffix:"#RRGGBB"}}},{name:"motion",selector:{boolean:{}}}
      ]}] : []),
      {name:"",type:"expandable",title:lang?.startsWith("fr") ? "Informations affichées" : "Displayed information",schema:
        [...(definition.extended ? [] : ["relative"]),...definition.displayFields.map(k => "show_"+k)].map(name => ({name,selector:{boolean:{}}}))
      }
    ];
    const signature = JSON.stringify([lang,schema]);
    if (signature !== this.signature) { this.form.schema = schema; this.signature = signature; }
    this.form.data = data;
    if (this.isConnected && !document.hidden && options.some(item => item.state === "valid")) {
      this.timer = setTimeout(this.onWake,Math.min(...options.filter(item => item.state === "valid")
        .map(item => forecastDelay(item,now))));
    }
  }
}
if (!customElements.get("horeveil-next-alarm-editor")) customElements.define("horeveil-next-alarm-editor",NextAlarmEditor);
