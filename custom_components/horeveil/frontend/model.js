export const fields = ["target", "date", "name", "category", "mode", "remaining", "sound_type", "first_sound", "phone", "sync"];
const defaults = new Set(["target", "date", "name", "category", "remaining", "phone"]);
export function visible(config, key) { return config.show?.[key] ?? defaults.has(key); }
const labels = {
  fr: ["Prochain réveil", "Heure cible", "Date", "Nom du réveil", "Catégorie", "Mode sélectionné", "Temps restant", "Début de sonnerie", "Premier son prévu", "Téléphone", "Dernière réception", "Données indisponibles", "Prévision périmée", "Partage des prévisions désactivé", "Aucun réveil prévu sur la période couverte", "Couverture des prévisions inconnue", "Plusieurs sources disponibles · choisissez un téléphone", "Source", "Format", "Compact", "Standard", "Horizontal", "Titre", "Icône", "Couleur d’accent", "Animations", "Réveils", "Date relative", "Début anticipé", "Son à l’heure cible", "Automatique", "Toutes", "Dans"],
  en: ["Next alarm", "Target time", "Date", "Alarm name", "Category", "Selected mode", "Time remaining", "Sound timing", "First expected sound", "Phone", "Last received", "Data unavailable", "Forecast expired", "Forecast sharing is off", "No alarms scheduled in the covered period", "Forecast coverage unknown", "Multiple sources available · choose a phone", "Source", "Layout", "Compact", "Standard", "Horizontal", "Title", "Icon", "Accent colour", "Animations", "Alarms", "Relative date", "Early sound start", "Sound at target time", "Automatic", "All", "In"]
};
const keys = ["title", ...fields, "unavailable", "expired", "not_shared", "empty", "unknown", "choose", "source", "layout", "compact", "standard", "horizontal", "title_field", "icon", "accent", "motion", "alarms", "relative", "progressive", "normal", "auto", "all", "in"];
export function translate(lang, key) { return labels[lang?.startsWith("fr") ? "fr" : "en"][keys.indexOf(key)] ?? key; }
const disconnectedSnapshots = new WeakSet();
export function observeSnapshot(hass, disconnected = false) {
  if (hass?.states && (disconnected || hass.connected === false || hass.connection?.connected === false)) {
    disconnectedSnapshots.add(hass.states);
  }
}
export function snapshotReady(hass) {
  return !!hass?.states && hass.connected !== false && hass.connection?.connected !== false && !disconnectedSnapshots.has(hass.states);
}
export function watchConnection(component) {
  const connection = component.isConnected && component._hass?.connection;
  if (connection === component.watchedConnection) return;
  component.unwatch?.();
  component.watchedConnection = connection;
  if (!connection?.addEventListener) return;
  const lost = () => { observeSnapshot(component._hass,true); component.update(); };
  const ready = () => component.update();
  connection.addEventListener("disconnected",lost);
  connection.addEventListener("ready",ready);
  component.unwatch = () => {
    connection.removeEventListener("disconnected",lost);
    connection.removeEventListener("ready",ready);
    component.unwatch = undefined;
  };
}
export function distinctOptions(options) {
  const counts = new Map();
  for (const {label} of options) counts.set(label, (counts.get(label) || 0) + 1);
  return options.map(option => counts.get(option.label) > 1 ? {...option,label:option.label+" · "+option.value} : option);
}
export function sources(hass) {
  if (!snapshotReady(hass)) return [];
  return Object.values(hass?.states ?? {}).filter(s => s.attributes.horeveil_card_schema === 1).sort((a,b) => a.entity_id.localeCompare(b.entity_id));
}
export function selectSource(hass, config) {
  if (!snapshotReady(hass)) return undefined;
  if (config.entity) {
    const source = hass?.states?.[config.entity];
    return source?.attributes.horeveil_card_schema === 1 ? source : undefined;
  }
  if (config.category || config.alarms?.length) return undefined;
  const options = sources(hass);
  return options.length === 1 ? options[0] : undefined;
}
export function forecastStatus(source, now) {
  if (!source) return "unavailable";
  if (source.state !== "valid") {
    if (source.state === "unknown_coverage") return "unknown";
    return ["expired","not_shared"].includes(source.state) ? source.state : "unavailable";
  }
  const a = source.attributes;
  const until = Date.parse(a.forecast_until), generated = Date.parse(a.generated_at);
  if (!Number.isFinite(until) || !Number.isFinite(generated) || now < generated) return "unavailable";
  return now >= until ? "expired" : "valid";
}

export function forecastDelay(source, now) {
  const {generated_at, forecast_until} = source.attributes;
  const boundaries = [Date.parse(generated_at),Date.parse(forecast_until)];
  return Math.min(60_000,...boundaries.filter(time => time > now).map(time => time-now));
}

export function forecast(source, config, now) {
  const status = forecastStatus(source,now);
  if (status !== "valid") return {status};
  const a = source.attributes;
  let next;
  let nextAt = Infinity;
  for (const o of a.occurrences ?? []) {
    const at = Date.parse(o.target_at);
    if (at < now || !Number.isFinite(at)) continue;
    if (config.category && o.category_id !== config.category) continue;
    if (config.alarms?.length && !config.alarms.includes(o.alarm_id)) continue;
    if (at < nextAt || (at === nextAt && o.id < next.id)) {
      next = o;
      nextAt = at;
    }
  }
  if (next) return {status:"next", row:next};
  const ids = config.category ? [config.category] : (a.categories ?? []).map(c => c.id);
  const coversStart = c => Date.parse(c.complete_from) <= now;
  const scopeCovered = config.category || (a.coverage?.length && a.coverage.every(coversStart));
  const covered = !config.alarms?.length && scopeCovered && ids.every(id => a.coverage?.some(c => c.category_id === id && Date.parse(c.complete_from) <= now));
  return {status:covered ? "empty" : "unknown"};
}
export function element(tag, value) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  return node;
}
export function dateLabel(time, now, locale, zone, relative) {
  const fmt = new Intl.DateTimeFormat("en-US", {year:"numeric",month:"2-digit",day:"2-digit",timeZone:zone});
  const day = value => {
    const parts = Object.fromEntries(fmt.formatToParts(value).map(p => [p.type,p.value]));
    return Date.UTC(+parts.year,+parts.month-1,+parts.day);
  };
  const diff = (day(time)-day(now))/86400000;
  if (relative && Math.abs(diff) <= 1) return new Intl.RelativeTimeFormat(locale,{numeric:"auto"}).format(diff,"day");
  return new Intl.DateTimeFormat(locale,{dateStyle:"medium",timeZone:zone}).format(time);
}


export function remainingLabel(minutes, locale) {
  const relative = new Intl.RelativeTimeFormat(locale);
  if (minutes < 60) return relative.format(minutes, "minute");
  const parts = [];
  const append = (value, unit) => {
    if (value) parts.push(new Intl.NumberFormat(locale,{style:"unit",unit,unitDisplay:"short"}).format(value));
  };
  append(Math.floor(minutes / 1440),"day");
  append(Math.floor(minutes % 1440 / 60),"hour");
  append(minutes % 60,"minute");
  return translate(locale,"in")+" "+parts.join(" ");
}
