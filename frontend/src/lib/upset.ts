/** A resident's or home's upset (0-1) as none (0) or one of four steps, calm to very upset. */
export function upsetStep(v: number): 0 | 1 | 2 | 3 | 4 {
  return v < 0.2 ? 0 : v < 0.4 ? 1 : v < 0.6 ? 2 : v < 0.8 ? 3 : 4;
}
