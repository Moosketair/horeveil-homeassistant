import {observeSnapshot, watchConnection, dateLabel, remainingLabel, element, forecast, selectSource, sources, translate, visible} from "./model.js";
import "./editor.js";

const css = `
:host {
  display: block;
  min-width: 0;
  container-type: inline-size;
}
ha-card {
  box-sizing: border-box;
  padding: clamp(14px, 5cqi, 24px);
  color: var(--primary-text-color);
  --clock-size: clamp(2.5rem, 27cqi, 5.5rem);
}
header, .identity, .when, .details, .time {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 2px 10px;
}
header, .body, .context, .status {
  min-width: 0;
  overflow-wrap: anywhere;
}
header {
  align-items: center;
  gap: 6px;
  font-size: .875rem;
  font-weight: 600;
  color: var(--secondary-text-color);
}
header > span { flex: 1; min-width: 0; }
ha-icon { --mdc-icon-size: 17px; color: var(--hv-accent, currentColor); }
.body, .context { display: grid; }
.body { margin-top: 10px; gap: 8px; }
.context { gap: 4px; }
.time {
  color: var(--hv-accent, var(--primary-text-color));
  font-size: var(--clock-size);
  line-height: .96;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  letter-spacing: -.055em;
}
.digits { white-space: nowrap; }
.period { font-size: .25em; font-weight: 550; letter-spacing: 0; }
.name { font-size: 1rem; font-weight: 600; }
.when, .secondary, .details, .status {
  color: var(--secondary-text-color);
  font-size: .875rem;
}
.when { font-variant-numeric: tabular-nums; }
.context:empty, .body:empty { display: none; }
.compact { padding: clamp(9px, 4cqi, 13px); --clock-size: clamp(2.125rem, 20cqi, 3.3rem); }
.compact .body { margin-top: 5px; gap: 5px 12px; }
.compact .context { gap: 2px; }
.compact .name, .compact .when, .compact .details, .compact .secondary { font-size: .8125rem; }
.horizontal { --clock-size: clamp(2.5rem, 22cqi, 6rem); }
.horizontal .body { gap: 8px clamp(16px, 5cqi, 36px); }
.horizontal .name { font-size: clamp(1rem, 3.5cqi, 1.25rem); }
.status { margin-top: 8px; }
@container (min-width: 215px) {
  .compact .body:has(.time + .context) {
    grid-template-columns: auto minmax(0, 1fr);
    align-items: center;
  }
}
@container (min-width: 315px) {
  .horizontal .body:has(.time + .context) {
    grid-template-columns: auto minmax(0, 1fr);
    align-items: center;
  }
}
@container (max-width: 155px) {
  ha-card, .compact, .horizontal {
    padding: 8px;
    --clock-size: clamp(1.375rem, 27cqi, 2.5rem);
  }
}
@media (prefers-reduced-motion: no-preference) {
  .motion ha-icon { transition: color .2s ease; }
}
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
      const time = new Intl.DateTimeFormat(locale,{hour:"2-digit",minute:"2-digit",timeZone:zone});
      const body = element("div"), context = element("div"), when = element("div");
      const identity = element("div"), details = element("div");
      body.className = "body"; context.className = "context"; when.className = "when";
      identity.className = "identity"; details.className = "details";
      const field = (parent,key,value,cls) => {
        if (!visible(c,key) || value == null || value === "") return;
        const node = element("div",value); node.title = t(key); node.className = cls || "";
        parent.append(node);
      };
      if (visible(c,"target")) {
        const clock = element("time");
        clock.className = "time";
        clock.dateTime = r.target_at;
        const parts = time.formatToParts(Date.parse(r.target_at));
        const digits = element("span", parts.filter(part => part.type !== "dayPeriod").map(part => part.value).join("").trim());
        digits.className = "digits";
        const period = parts.find(part => part.type === "dayPeriod");
        const marker = period && element("span", period.value);
        if (marker) marker.className = "period";
        if (parts[0]?.type === "dayPeriod") clock.append(marker, digits);
        else if (marker) clock.append(digits, marker);
        else clock.append(digits);
        body.append(clock);
      }
      field(when,"date",dateLabel(Date.parse(r.target_at),now,locale,zone,c.relative !== false));
      field(identity,"name",r.name,"name");
      const category = a.categories?.find(v => v.id === r.category_id);
      field(identity,"category",category?.label,"secondary");
      field(details,"mode",category?.mode_name);
      const minutes = Math.ceil((Date.parse(r.target_at)-now)/60000);
      field(when,"remaining",remainingLabel(minutes,locale));
      if (r.sound_start) {
        field(details,"sound_type",t(Date.parse(r.sound_start)<Date.parse(r.target_at) ? "progressive" : "normal"));
        field(details,"first_sound",t("first_sound")+" · "+time.format(Date.parse(r.sound_start)));
      }
      field(details,"phone",a.phone_name);
      if (a.received_at) field(details,"sync",t("sync")+" · "+dateLabel(Date.parse(a.received_at),now,locale,zone,true)+" "+time.format(Date.parse(a.received_at)));
      for (const group of [when, identity, details]) {
        if (group.childElementCount) context.append(group);
      }
      if (context.childElementCount) body.append(context);
      if (body.childElementCount) card.append(body);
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
