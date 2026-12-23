export function shortName(name: string) {
  const letters = Array.from(name);
  return letters.length <= 42
    ? name
    : letters.slice(0, 26).join("") + "…" + letters.slice(-12).join("");
}
