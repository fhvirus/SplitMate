// Money stays a string (or bigint of minor units). The API sends decimals as
// strings; converting through Number would round large amounts.

const FRIEND_KEY = "splitmate.friendGroups";

export function friendGroupIds() {
  try {
    const ids = JSON.parse(localStorage.getItem(FRIEND_KEY) || "[]");
    return new Set(Array.isArray(ids) ? ids : []);
  } catch {
    return new Set();
  }
}

export function rememberFriendGroup(groupId) {
  const ids = friendGroupIds();
  ids.add(groupId);
  localStorage.setItem(FRIEND_KEY, JSON.stringify([...ids]));
}

// Two current members: a friend. One member: a friend only if this browser
// created it with Add friend (the other person has not joined yet).
export function isFriendGroup(group, friendIds) {
  if (group.member_count > 2) return false;
  if (group.member_count === 2) return true;
  return friendIds.has(group.group_id);
}

export function today() {
  const d = new Date();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${d.getFullYear()}-${m}-${day}`;
}

export function money(amount) {
  if (amount == null || amount === "") return "—";
  return String(amount);
}

export function isZero(amount) {
  if (amount == null || amount === "") return false;
  return /^-?0+(\.0+)?$/.test(String(amount).trim());
}

export function isNegative(amount) {
  return !isZero(amount) && String(amount).trim().startsWith("-");
}

export function absMoney(amount) {
  const s = String(amount).trim();
  return s.startsWith("-") ? s.slice(1) : s;
}

export function nameOf(members, userId) {
  const m = members.find((x) => x.user_id === userId);
  return m ? m.user_name : `#${userId}`;
}

function pow10(scale) {
  return 10n ** BigInt(scale);
}

export function toMinor(amount, scale) {
  const raw = String(amount).trim();
  const neg = raw.startsWith("-");
  const body = neg ? raw.slice(1) : raw;
  if (!/^\d+(\.\d+)?$/.test(body)) return null;
  const [whole, rawFrac = ""] = body.split(".");
  // "100.00" from the API is a whole number for a 0-decimal currency.
  const frac = rawFrac.replace(/0+$/, "");
  if (frac.length > scale) return null;
  const n = BigInt(whole) * pow10(scale) + BigInt((frac + "0".repeat(scale)).slice(0, scale) || "0");
  return neg ? -n : n;
}

export function fromMinor(n, scale) {
  const neg = n < 0n;
  const v = neg ? -n : n;
  const base = pow10(scale);
  const whole = v / base;
  const frac = (v % base).toString().padStart(scale, "0");
  const s = scale === 0 ? `${whole}` : `${whole}.${frac}`;
  return neg ? `-${s}` : s;
}

// null when the text is empty, zero, negative, or has too many decimal places.
export function parseMoney(text, scale) {
  const minor = toMinor(String(text).trim(), scale);
  if (minor == null || minor <= 0n) return null;
  return { minor, text: fromMinor(minor, scale) };
}

// Positive decimal weight with at most 4 decimal places (matches schemas.Weight).
export function parseWeight(text) {
  const raw = String(text).trim();
  if (!/^\d+(\.\d{1,4})?$/.test(raw)) return null;
  if (isZero(raw)) return null;
  if (Number(raw) >= 1e6) return null;
  return raw;
}
