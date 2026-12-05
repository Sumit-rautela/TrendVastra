export const COMPARE_LIMIT = 3;

export function sanitizeCompareIds(value, knownIds, limit = COMPARE_LIMIT) {
  if (!Array.isArray(value)) return [];
  const known = knownIds instanceof Set ? knownIds : new Set(knownIds);
  return [...new Set(value.filter((id) => typeof id === "string" && known.has(id)))].slice(0, limit);
}

export function addCompareId(ids, id, knownIds, limit = COMPARE_LIMIT) {
  const known = knownIds instanceof Set ? knownIds : new Set(knownIds);
  if (!known.has(id)) return { ids, result: "invalid" };
  if (ids.includes(id)) return { ids, result: "duplicate" };
  if (ids.length >= limit) return { ids, result: "limit" };
  return { ids: [...ids, id], result: "added" };
}

export function removeCompareId(ids, id) {
  return ids.filter((currentId) => currentId !== id);
}

export function clearCompareIds() {
  return [];
}
