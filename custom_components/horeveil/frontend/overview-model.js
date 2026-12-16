import {forecastStatus, translate} from "./model.js";

const copy = {
  fr: {
    alarms_title:"Mes réveils", planning_title:"Planning Horéveil", summary_title:"Synthèse Horéveil",
    unnamed:"Réveil", no_alarms:"Aucun réveil autorisé dans cette sélection",
    list_partial:"Seuls les réveils avec une occurrence partagée sont connus",
    selection_unknown:"Certains réveils sélectionnés ne sont plus vérifiables",
    no_occurrence:"Aucune occurrence sur la période couverte",
    next_unknown:"Prochaine occurrence inconnue", activation_unknown:"Activation individuelle inconnue",
    activation:"Afficher l’état d’activation", horizon:"Horizon", period:"Période", "1":"Aujourd’hui",
    "3":"3 jours", "7":"7 jours", "14":"14 jours", "30":"30 jours",
    today:"Reste de la journée", tomorrow:"Demain", week:"7 prochains jours",
    no_day:"Aucune occurrence", partial_day:"Couverture partielle ou inconnue", outside:"Hors fenêtre de prévision",
    planned_one:"Occurrence prévue", planned_many:"Occurrences prévues",
    known_one:"Occurrence connue", known_many:"Occurrences connues",
    coverage:"Validité", valid_until:"Valide jusqu’au {date}", window_end:"Fin de fenêtre · {date}",
    more:"Afficher la suite", first_sound:"Premier son", target:"Heure cible",
  },
  en: {
    alarms_title:"My alarms", planning_title:"Horéveil schedule", summary_title:"Horéveil overview",
    unnamed:"Alarm", no_alarms:"No shared alarms in this selection",
    list_partial:"Only alarms with shared occurrences are known",
    selection_unknown:"Some selected alarms can no longer be verified",
    no_occurrence:"No occurrences in the covered period",
    next_unknown:"Next occurrence unknown", activation_unknown:"Individual activation unknown",
    activation:"Show activation status", horizon:"Horizon", period:"Period", "1":"Today",
    "3":"3 days", "7":"7 days", "14":"14 days", "30":"30 days",
    today:"Rest of today", tomorrow:"Tomorrow", week:"Next 7 days",
    no_day:"No occurrences", partial_day:"Partial or unknown coverage", outside:"Outside the forecast window",
    planned_one:"Scheduled occurrence", planned_many:"Scheduled occurrences",
    known_one:"Known occurrence", known_many:"Known occurrences",
    coverage:"Validity", valid_until:"Valid until {date}", window_end:"Window ends · {date}",
    more:"Show more", first_sound:"First sound", target:"Target time",
  },
};

export function overviewLabel(lang, key) {
  return copy[lang?.startsWith("fr") ? "fr" : "en"][key] ?? translate(lang,key);
}

const DAY = 86_400_000;

export function civilClock(zone) {
  const format = new Intl.DateTimeFormat("en-US", {
    timeZone:zone, calendar:"gregory", numberingSystem:"latn",
    year:"numeric", month:"numeric", day:"numeric",
  });
  const day = instant => {
    const parts = Object.fromEntries(format.formatToParts(instant).map(part => [part.type,part.value]));
    return Date.UTC(+parts.year,+parts.month-1,+parts.day);
  };
  // Find the first real instant of a civil day even on transitions at midnight.
  const start = civil => {
    let low = civil - 36*3_600_000, high = civil + 36*3_600_000;
    while (high-low > 1) {
      const probe = Math.floor((high+low)/2);
      if (day(probe) < civil) low = probe;
      else high = probe;
    }
    return high;
  };
  return {day,start};
}

export function periods(clock, now, firstDay, length) {
  const first = clock.day(now) + firstDay*DAY;
  const windows = [];
  let begin = clock.start(first);
  for (let offset=1; offset <= length; offset++) {
    const end = clock.start(first + offset*DAY);
    if (end > begin) windows.push({from:Math.max(now,begin),to:end,day:begin});
    begin = end;
  }
  return windows;
}

function matches(item, config, id) {
  return (!config.category || item.category_id === config.category)
    && (!config.alarms?.length || config.alarms.includes(id));
}

export function forecastData(source, config, now) {
  const status = forecastStatus(source,now);
  if (status !== "valid") return {status};
  const attrs = source.attributes;
  const allRows = attrs.occurrences ?? [];
  const occurrences = allRows.filter(row => matches(row,config,row.alarm_id));
  const observed = new Map();
  for (const row of allRows) {
    if (!observed.has(row.alarm_id)) observed.set(row.alarm_id,new Set());
    observed.get(row.alarm_id).add(row.category_id);
  }
  const alarms = new Map((attrs.alarms ?? [])
    .filter(alarm => matches(alarm,config,alarm.id)
      && (!config.category || !observed.has(alarm.id) || observed.get(alarm.id).has(config.category)))
    .map(alarm => [alarm.id,alarm]));
  for (const row of occurrences) {
    if (!alarms.has(row.alarm_id)) {
      alarms.set(row.alarm_id,{id:row.alarm_id,category_id:row.category_id,name:row.name});
    }
  }
  const alarmCategories = new Map([...alarms].map(([id,alarm]) =>
    [id,new Set([alarm.category_id,...(observed.get(id) ?? [])])]));
  const unknownSelection = Boolean(config.alarms?.some(id => !alarms.has(id)));
  return {attrs, occurrences, alarms, alarmCategories, unknownSelection, status:"valid"};
}

export function covered(data, config, from, to) {
  const {attrs, alarmCategories, unknownSelection} = data;
  if (unknownSelection || !Number.isFinite(from) || !(from < to && to <= Date.parse(attrs.forecast_end))) return false;
  const sources = new Map((attrs.coverage ?? []).map(row => [row.category_id,Date.parse(row.complete_from)]));
  const categories = config.alarms?.length ? config.alarms.flatMap(id => [...(alarmCategories.get(id) ?? [])])
    : config.category ? [config.category]
    : [...sources.keys(),...(attrs.categories ?? []).map(item => item.id)];
  return categories.length > 0 && categories.every(id => sources.get(id) <= from);
}

const compareId = (a,b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0;

export function alarmRows(data, now) {
  const next = new Map();
  for (const row of data.occurrences) {
    const at = Date.parse(row.target_at);
    if (at < now) continue;
    const previous = next.get(row.alarm_id);
    if (!previous || at < previous.at || (at === previous.at && compareId(row,previous.row) < 0)) {
      next.set(row.alarm_id,{row,at});
    }
  }
  return [...data.alarms.values()].map(alarm => ({
    ...alarm, next:next.get(alarm.id)?.row,
  })).sort((a,b) => {
    const aNext = a.next ? Date.parse(a.next.target_at) : Infinity;
    const bNext = b.next ? Date.parse(b.next.target_at) : Infinity;
    return aNext-bNext || compareId(a,b);
  });
}

export function planningRows(data, windows) {
  if (!windows.length) return [];
  const first = windows[0].from, last = windows.at(-1).to;
  const rows = data.occurrences.map(row => ({row,at:Date.parse(row.target_at)}))
    .filter(({at}) => at >= first && at < last)
    .sort((a,b) => a.at-b.at || compareId(a.row,b.row));
  let index = 0;
  return windows.map(window => {
    const begin = index;
    while (index < rows.length && rows[index].at < window.to) index++;
    return {...window,rows:rows.slice(begin,index).map(item => item.row)};
  });
}
