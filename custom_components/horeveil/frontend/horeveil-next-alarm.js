import {observeSnapshot, watchConnection, dateLabel, remainingLabel, element, forecast, selectSource, sources, translate, visible} from "./model.js";
import "./editor.js";

const css = `
:host{display:block;height:100%;--hv-accent:color-mix(in srgb,#8178b2 72%,var(--primary-text-color))}
ha-card{height:100%;box-sizing:border-box;padding:clamp(14px,4cqi,24px);color:var(--primary-text-color);container-type:inline-size}
header,.identity,.details{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
header,.identity,.details,.status,.body>*{min-width:0;max-width:100%;overflow-wrap:anywhere}
header>span,.identity>*,.details>*{min-width:0;max-width:100%}
header{font-weight:550;font-size:.92rem}
ha-icon{color:var(--hv-accent);--mdc-icon-size:20px}
.body{margin-top:14px;display:grid;gap:6px;min-width:0}
.time{color:var(--hv-accent);font-size:clamp(2rem,14cqi,3.8rem);line-height:1.04;font-weight:450;letter-spacing:-.055em;font-variant-numeric:tabular-nums}
.secondary,.details,.status{color:var(--secondary-text-color);font-size:.875rem}
.name{font-weight:550;overflow-wrap:anywhere}
.details{gap:4px 14px}.details:empty{display:none}
.compact .body{margin-top:6px;gap:3px}.compact .time{color:var(--hv-accent);font-size:1.9rem}
.horizontal .body{grid-template-columns:auto minmax(0,1fr);column-gap:18px;align-items:center}
.horizontal .clock{grid-row:span 2}.status{margin-top:12px}
@container(max-width:230px){.horizontal .body{grid-template-columns:1fr}}
@media(prefers-reduced-motion:no-preference){.motion ha-icon{transition:color .2s ease}}
`;
class NextAlarm extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({mode:"open"});
    this.onWake = () => this.update();
  }
  static getConfigElement() { return element("horeveil-next-alarm-editor"); }
  static getStubConfig(hass) {
    const list = sources(hass);
    return {type:"custom:horeveil-next-alarm",layout:"standard", ...(list.length === 1 ? {entity:list[0].entity_id} : {})};
  }
  setConfig(config) { this.config = {...config}; this.update(); }
  set hass(value) {
    const previous = this.source;
    const prev = this._hass;
    observeSnapshot(value);
    this._hass = value;
    watchConnection(this);
    this.source = selectSource(value,this.config ?? {});
    const ambiguous = !this.config?.entity && !this.source && sources(value).length > 1;
    const sourceChanged = previous !== this.source || ambiguous !== this.ambiguous;
    this.ambiguous = ambiguous;
    if (!prev || sourceChanged || prev.locale !== value.locale || prev.config !== value.config || prev.language !== value.language) this.update();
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
  getCardSize() { return this.config?.layout === "compact" ? 2 : 3; }
  getGridOptions() { return {columns:this.config?.layout === "horizontal" ? 12 : 6,rows:"auto",min_columns:3}; }
  update() {
    clearTimeout(this.timer);
    if (!this.isConnected || !this.config || !this._hass) return;
    const h = this._hass, c = this.config, now = Date.now();
    const locale = h.locale?.language || h.language || "en";
    const zone = h.locale?.time_zone === "local" ? undefined : h.config?.time_zone;
    const t = key => translate(locale,key);
    const source = this.source = selectSource(h,c);
    const result = forecast(source,c,now);
    const style = element("style",css), card = element("ha-card");
    card.className = [c.layout || "standard",c.motion === false ? "" : "motion"].join(" ");
    if (/^#[0-9a-f]{6}$/i.test(c.accent)) card.style.setProperty("--hv-accent",c.accent);
    const header = element("header"), icon = element("ha-icon");
    icon.setAttribute("icon",c.icon || "mdi:alarm");
    header.append(icon,element("span",c.title ?? t("title")));
    card.append(header);
    if (result.status !== "next") {
      const status = !c.entity && !source && sources(h).length > 1 ? "choose" : result.status;
      let message = t(status);
      if (status === "empty" && source.attributes.forecast_end) {
        const end = new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeStyle:"short",timeZone:zone}).format(Date.parse(source.attributes.forecast_end));
        message += (locale.startsWith("fr") ? " · fin " : " · until ") + end;
      }
      const msg = element("div",message); msg.className = "status"; card.append(msg);
    } else {
      const r = result.row, a = source.attributes;
      const time = stamp => new Intl.DateTimeFormat(locale,{hour:"2-digit",minute:"2-digit",timeZone:zone}).format(Date.parse(stamp));
      const body = element("div"), clock = element("div"), identity = element("div"), details = element("div");
      body.className = "body"; clock.className = "clock"; identity.className = "identity"; details.className = "details";
      const field = (parent,key,value,cls) => {
        if (!visible(c,key) || value == null || value === "") return;
        const node = element("div",value); node.title = t(key); node.className = cls || "";
        parent.append(node);
      };
      field(clock,"target",time(r.target_at),"time");
      field(clock,"date",dateLabel(Date.parse(r.target_at),now,locale,zone,c.relative !== false),"secondary");
      field(identity,"name",r.name,"name");
      const category = a.categories?.find(v => v.id === r.category_id);
      field(identity,"category",category?.label,"secondary");
      field(details,"mode",category?.mode_name);
      const minutes = Math.ceil((Date.parse(r.target_at)-now)/60000);
      field(details,"remaining",remainingLabel(minutes,locale));
      if (r.sound_start) {
        field(details,"sound_type",t(Date.parse(r.sound_start)<Date.parse(r.target_at) ? "progressive" : "normal"));
        field(details,"first_sound",t("first_sound")+" · "+time(r.sound_start));
      }
      field(details,"phone",a.phone_name);
      if (a.received_at) field(details,"sync",t("sync")+" · "+dateLabel(Date.parse(a.received_at),now,locale,zone,true)+" "+time(a.received_at));
      if (clock.childElementCount) body.append(clock);
      body.append(identity,details); card.append(body);
    }
    this.shadowRoot.replaceChildren(style,card);
    if (!document.hidden && source?.state === "valid") {
      const deadlines = [now+60000,Date.parse(source.attributes.forecast_until),Date.parse(source.attributes.generated_at)];
      if (result.row) {
        const target = Date.parse(result.row.target_at);
        deadlines.push(target+1);
        if (visible(c,"remaining")) deadlines.push(now + ((target-now)%60000 || 60000));
      }
      this.timer = setTimeout(this.onWake,Math.min(...deadlines.filter(n => n>now))-now);
    }
  }
}
if (!customElements.get("horeveil-next-alarm")) customElements.define("horeveil-next-alarm",NextAlarm);
window.customCards ??= [];
if (!window.customCards.some(card => card.type === "horeveil-next-alarm")) window.customCards.push({type:"horeveil-next-alarm",name:"Horéveil · Prochain réveil",preview:true});
