// Deterministic catalogue retrieval and outfit planning. Every product returned here is a real database row;
// the LLM only writes the explanation for the selection made here.
export const SLOT_BY_CATEGORY = {
  "T-shirts": "top", Shirts: "top", Tops: "top", Dresses: "dress",
  Jeans: "bottom", Trousers: "bottom", Jackets: "layer", Footwear: "shoes",
};
const ALIASES = {
  "T-shirts": "\\b(?:t-?shirts?|tees?)\\b", Shirts: "(?<![-\\w])shirts?\\b|\\bblouses?\\b",
  Tops: "\\btops?\\b", Dresses: "\\bdresses?\\b", Jeans: "\\bjeans\\b",
  Trousers: "\\b(?:trousers?|pants?)\\b", Jackets: "\\b(?:jackets?|blazers?|coats?)\\b",
  Footwear: "\\b(?:shoes?|footwear|boots?|sneakers?|loafers?|sandals?)\\b",
};
const SLOT_LABEL = { top: "top", dress: "dress", bottom: "trousers or jeans", layer: "jacket", shoes: "footwear" };
const COLOURS = ["black", "white", "grey", "gray", "navy", "blue", "red", "green", "brown", "beige", "pink", "yellow", "purple", "orange", "maroon", "charcoal", "cream", "indigo", "olive", "stone"];
const NEUTRAL_CATALOGUE_COLOURS = ["charcoal", "cream", "stone"];
const DARK_COLOURS = ["black", "navy", "charcoal", "grey", "gray"];
const UNSUPPORTED = /\b(sarees?|saris?|kurtas?|lehengas?|hats?|caps?|watch(?:es)?|bags?|belts?|ties?|scarf|scarves|sunglasses|jewell?ery|socks|underwear)\b/i;
const ADVICE = /\b(what colou?rs?|colou?rs? (?:go|match|combine|pair)|how (?:do|to|should|can)|tips?|advice)\b/i;
const SEEKING = /\b(suggest|recommend|show|find|looking for|need|want|buy|outfit|wear|get me)\b/i;
const CHEAPER = /\b(cheaper|less expensive|lower[- ]priced?|more affordable|budget[- ]friendly)\b/i;
const ANCHOR = /\bwith (?:it|that|this|them|those)\b|\byou (?:suggested|recommended|showed|picked)\b|\b(?:that|this) (?:one|piece|item)\b/i;

const aliasFor = (name) => ALIASES[name] || `\\b${name.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\b`;
const aliasRegex = (name) => new RegExp(aliasFor(name), "i");
const money = (value) => `₹${Number(value).toLocaleString("en-IN")}`;

const STYLE_RULES = [
  [/smart[ -]casual/i, { Formal: 3, Casual: 2, Evening: 1 }],
  [/\bformal\b/i, { Formal: 3, Evening: 1 }],
  [/street(?:wear)?/i, { Street: 3, Casual: 1 }],
  [/\bminimal(?:ist)?\b/i, { Casual: 2, Formal: 2, Street: 1 }],
  [/\bcasual\b/i, { Casual: 3, Street: 1 }],
  [/\b(?:farewell|party|date|dinner|wedding|cocktail|evening|night out)\b/i, { Evening: 3, Formal: 3, Casual: 1 }],
  [/\b(?:office|interview|work|meeting)\b/i, { Formal: 3 }],
  [/\b(?:college|campus|class|university)\b/i, { Casual: 3, Street: 2 }],
];

export function parsePreferences(message, history = []) {
  const texts = [...history.map((row) => row.message), message];
  const latest = (pattern) => {
    for (let i = texts.length - 1; i >= 0; i--) {
      const match = texts[i].match(pattern);
      if (match) return match;
    }
    return null;
  };
  const budgetMatch = latest(/(?:under|below|less than|budget(?: of)?|up to|within|₹|rs\.?)\s*₹?\s*([\d,]+(?:\.\d+)?)\s*(k\b)?/i);
  const budget = budgetMatch ? Number(budgetMatch[1].replace(/,/g, "")) * (budgetMatch[2] ? 1000 : 1) : null;
  const genderMatch = latest(/\b(women(?:'s)?|woman|female|men(?:'s)?|man|male|unisex)\b/i);
  const gender = genderMatch
    ? /^(women|woman|female)/i.test(genderMatch[1]) ? "women" : /^(men|man|male)/i.test(genderMatch[1]) ? "men" : "unisex"
    : null;
  let weights = {};
  for (let i = texts.length - 1; i >= 0 && !Object.keys(weights).length; i--) {
    const rule = STYLE_RULES.find(([pattern]) => pattern.test(texts[i]));
    if (rule) weights = rule[1];
  }
  return {
    budget: Number.isFinite(budget) && budget > 0 ? budget : null,
    gender, weights,
    layer: /\b(winter|cold|chilly|layer(?:ed|ing)?|jacket)\b/i.test(message),
  };
}

const categoriesIn = (text, names) => names.filter((name) => aliasRegex(name).test(text));

function ownedFrom(message, names) {
  const owned = new Set();
  let colour = null;
  for (const name of names) {
    const match = message.match(new RegExp(`\\b(?:with|using|wearing|have|own|my|got)\\s+(?:an?\\s+|my\\s+|the\\s+|some\\s+)?(?:(${COLOURS.join("|")})\\s+)?(?:${aliasFor(name)})`, "i"));
    if (match) { owned.add(name); colour = colour || match[1]?.toLowerCase() || null; }
  }
  return { owned, colour };
}

function score(product, ctx) {
  let value = ctx.weights[product.style] || 0;
  if (ctx.gender && product.gender === ctx.gender) value += 0.5;
  if (ctx.neutralBonus && NEUTRAL_CATALOGUE_COLOURS.includes(String(product.color).toLowerCase())) value += 1;
  if (ctx.previousIds.has(product.id)) value -= 1.5;
  return value;
}

function candidatesFor(items, ctx) {
  const ranked = items.map((product) => ({ product, score: score(product, ctx) }))
    .sort((a, b) => b.score - a.score || a.product.price - b.product.price || a.product.id - b.product.id);
  const cheapest = [...ranked].sort((a, b) => a.product.price - b.product.price).slice(0, 2);
  return [...new Set([...ranked.slice(0, 4), ...cheapest])];
}

function bestCombo(groups, ctx, budget) {
  let best = null;
  const walk = (index, chosen, total, points) => {
    if (budget != null && total > budget + 1e-9) return;
    if (index === groups.length) {
      if (!best || points > best.points || (points === best.points && total < best.total)) best = { items: chosen.map((c) => c.product), total, points };
      return;
    }
    for (const candidate of candidatesFor(groups[index].items, ctx)) {
      walk(index + 1, [...chosen, candidate], total + candidate.product.price, points + candidate.score);
    }
  };
  walk(0, [], 0, 0);
  return best;
}

export function planRecommendation({ message, history = [], previous = [], pool = [], categories = [] }) {
  const prefs = parsePreferences(message, history);
  const empty = (intent, notes = [], extra = {}) => ({ intent, products: [], notes, brief: null, budget: prefs.budget, budgetMode: "total", expectsProducts: intent !== "advice", ...extra });
  const unsupported = message.match(UNSUPPORTED);
  const unavailableBrief = "The shop does not stock what the customer asked for. Do not recommend specific products; offer brief general styling tips only.";
  if (unsupported) return empty("unavailable", [`The TrendVastra catalogue doesn't include ${unsupported[0].toLowerCase()}.`], { brief: unavailableBrief });

  const previousIds = new Set([...history.flatMap((row) => row.productIds || []), ...previous.map((product) => product.id)]);
  const names = [...new Set([...categories, ...Object.keys(ALIASES)])];
  const ctx = { ...prefs, previousIds, neutralBonus: false };
  const inBudget = (product) => prefs.budget == null || product.price <= prefs.budget;

  if (CHEAPER.test(message) && previous.length) {
    const notes = [];
    const products = [];
    for (const old of previous) {
      const options = pool.filter((p) => p.category === old.category && p.price < old.price && inBudget(p) && !previousIds.has(p.id))
        .map((product) => ({ product, score: score(product, { ...ctx, previousIds: new Set() }) }))
        .sort((a, b) => b.score - a.score || b.product.price - a.product.price);
      if (options.length) products.push(options[0].product);
      else notes.push(`I couldn't find a cheaper ${old.category.toLowerCase()} alternative in the catalogue.`);
    }
    return { ...empty("cheaper", notes, { brief: `The customer wants cheaper alternatives to the previously shown ${previous.map((p) => p.category.toLowerCase()).join(", ")}.` }), products, expectsProducts: true };
  }

  if (ADVICE.test(message) && !SEEKING.test(message)) return empty("advice");

  const fromMessage = ownedFrom(message, names);
  const owned = new Set(fromMessage.owned);
  let ownedColour = fromMessage.colour;
  const explicitAnchors = new Set();
  if (previous.length && ANCHOR.test(message)) {
    const mentioned = categoriesIn(message, names);
    for (const name of mentioned) {
      if (new RegExp(`\\b(?:the|that|this|those)\\s+(?:\\w+\\s+){0,2}?(?:${aliasFor(name)})`, "i").test(message)) explicitAnchors.add(name);
    }
    const anchors = explicitAnchors.size
      ? previous.filter((product) => explicitAnchors.has(product.category))
      : previous.filter((product) => !mentioned.includes(product.category));
    for (const anchor of anchors) {
      owned.add(anchor.category);
      ownedColour = ownedColour || String(anchor.color || "").toLowerCase() || null;
    }
  }
  ctx.neutralBonus = DARK_COLOURS.includes(ownedColour);
  const ownedBrief = owned.size ? `The customer already owns ${ownedColour ? `a ${ownedColour} ` : ""}${[...owned].map((name) => name.toLowerCase()).join(" and ")}; the selected items complement it.` : null;

  const requestedColour = COLOURS.find((colour) => new RegExp(`\\b${colour}\\b`, "i").test(message) && colour !== ownedColour);
  let candidates = pool.filter(inBudget);
  if (requestedColour) {
    const matching = new Set(pool.filter((product) => String(product.color).toLowerCase() === requestedColour));
    if (!matching.size) return empty("unavailable", [`The catalogue has no ${requestedColour} items right now.`], { brief: unavailableBrief });
    candidates = candidates.filter((product) => matching.has(product));
  }

  const requested = categoriesIn(message, names).filter((name) => !owned.has(name) && categories.includes(name));
  if (requested.length) {
    const groups = requested.map((name) => ({ key: name, label: name.toLowerCase(), items: candidates.filter((p) => p.category === name) }));
    const present = groups.filter((group) => group.items.length);
    const notes = groups.filter((group) => !group.items.length).map((group) => {
      const any = pool.filter((p) => p.category === group.key);
      return any.length ? `No ${group.label} fits those requirements; the lowest-priced is ${money(Math.min(...any.map((p) => p.price)))}.` : `No ${group.label} are in stock.`;
    });
    if (present.length === 1) {
      const ranked = candidatesFor(present[0].items, ctx).slice(0, 2).map((entry) => entry.product);
      return { ...empty("items", notes, { brief: ownedBrief }), products: ranked, budgetMode: "each", expectsProducts: true };
    }
    const combo = present.length ? bestCombo(present, ctx, prefs.budget) : null;
    return { ...empty("items", notes, { brief: ownedBrief }), products: combo?.items || [], expectsProducts: true };
  }

  const ownedSlots = new Set([...owned].map((name) => SLOT_BY_CATEGORY[name]).filter(Boolean));
  const variants = [["top", "bottom", "shoes"]];
  if (prefs.gender !== "men" && !ownedSlots.has("top") && !ownedSlots.has("bottom")) variants.push(["dress", "shoes"]);
  const wantLayer = prefs.layer;
  const variantSlots = variants.map((slots) => {
    let list = [...slots, ...(wantLayer ? ["layer"] : [])];
    if (ownedSlots.has("dress")) list = list.filter((slot) => !["top", "bottom", "dress"].includes(slot));
    return list.filter((slot) => !ownedSlots.has(slot));
  }).filter((slots) => slots.length);
  const slotItems = (slot) => candidates.filter((product) => SLOT_BY_CATEGORY[product.category] === slot);
  let chosen = null;
  for (const slots of variantSlots.length ? variantSlots : [["shoes", "layer"]]) {
    for (let count = slots.length; count >= 1; count--) {
      const active = slots.slice(0, count);
      if (active.some((slot) => !slotItems(slot).length)) continue;
      const combo = bestCombo(active.map((slot) => ({ key: slot, items: slotItems(slot) })), ctx, prefs.budget);
      if (combo) {
        // A dress covers both top and bottom, so it counts double when comparing outfit completeness.
        const coverage = active.reduce((sum, slot) => sum + (slot === "dress" ? 2 : 1), 0);
        if (!chosen || coverage > chosen.coverage || (coverage === chosen.coverage && combo.points > chosen.combo.points)) chosen = { count, coverage, combo, slots };
        break;
      }
    }
  }
  if (!chosen) return empty("outfit", [prefs.budget != null ? `Nothing in the catalogue fits within ${money(prefs.budget)} for this request.` : "The catalogue has no suitable in-stock items for this request."]);
  const notes = chosen.slots.slice(chosen.count).map((slot) => {
    const all = pool.filter((product) => SLOT_BY_CATEGORY[product.category] === slot);
    return all.length
      ? `I couldn't complete the outfit with ${SLOT_LABEL[slot]} within the budget; the lowest-priced option is ${money(Math.min(...all.map((p) => p.price)))}.`
      : `The catalogue has no in-stock ${SLOT_LABEL[slot]} for these preferences.`;
  });
  return { ...empty("outfit", notes, { brief: ownedBrief }), products: chosen.combo.items, expectsProducts: true };
}
