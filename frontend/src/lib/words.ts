// Plain words for what the backend stores as codes.
import { plainRefs, type CityMap, type DecisionEntry, type ResidentDetail } from '../api';

const ACTION_TEXT: Record<NonNullable<DecisionEntry['action']>, string> = {
  do_nothing: 'does nothing',
  talk_to: 'talks to',
  share_news: 'shares news with',
  move_to: 'goes to',
  avoid: 'avoids',
};

const TRIGGER_TEXT: Record<NonNullable<DecisionEntry['trigger_kind']>, string> = {
  onset: 'a disruption started',
  change: 'a disruption changed',
  ended: 'a disruption ended',
  news: 'hearing news',
  conversation: 'a conversation',
  delay: 'being held up',
  routine: 'their routine',
};

/** "talks to Resident 6", "goes to a shop", "thinks it over". */
export function decisionText(d: DecisionEntry, map: CityMap | null): string {
  if (d.call_kind === 'reflect') return 'thinks it over';
  if (d.action === null) return 'made no decision';
  return d.target ? `${ACTION_TEXT[d.action]} ${plainRefs(d.target, map)}` : ACTION_TEXT[d.action];
}

/** What a resident said in their own words: the utterance, else a reflection's text, else null. */
export function quoteOf(d: DecisionEntry): string | null {
  return d.utterance || (d.call_kind === 'reflect' ? d.rationale || null : null);
}

/** The newest thing a resident said at or before a quarter-day, and when, or null if nothing yet.
 *  A choice made without an utterance still counts by its reason, as the residents panel shows it. */
export function latestQuote(detail: ResidentDetail, now: number): { text: string; tick: number } | null {
  for (let k = detail.decisions.length - 1; k >= 0; k--) {
    const r = detail.decisions[k];
    const q = r.tick <= now ? quoteOf(r.decision) || r.decision.rationale || null : null;
    if (q) return { text: q, tick: r.tick };
  }
  return null;
}

/** "after a disruption started", or null for a reflection. */
export function triggerText(d: DecisionEntry): string | null {
  return d.trigger_kind ? `after ${TRIGGER_TEXT[d.trigger_kind]}` : null;
}

/** The resident's own upset, out of 10, or null when the reply had none. */
export function upsetOutOf10(d: DecisionEntry): number | null {
  if (d.upset_raw === null) return null;
  return Math.round(Math.max(0, Math.min(1, d.upset_raw)) * 10);
}

/** Badges for problems with an AI reply, in plain words. */
export function replyBadges(d: DecisionEntry): string[] {
  const out: string[] = [];
  if (d.outcome === 'requeued') out.push('AI reply failed, tried again next quarter-day');
  if (d.outcome === 'lost') out.push('AI reply lost');
  if (d.outcome === 'applied' && d.attempts > 1) out.push(`AI needed ${d.attempts} tries`);
  if (d.injected) out.push('test reply');
  return out;
}

export const MEMORY_KINDS: Record<string, string> = {
  observation: 'Noticed',
  event: 'Went through',
  conversation: 'Heard in a conversation',
  news: 'Heard as news',
  reflection: 'Concluded',
};

/** A memory's label; the teller's own copy of passed-on news (core/apply.py) says so. */
export function memoryLabel(kind: string, content: string): string {
  if (kind === 'news' && content.includes(': you passed news to ')) return 'Passed on';
  return MEMORY_KINDS[kind] ?? kind;
}

/** Short facts joined by middle dots, kept whole so a line only breaks between facts. */
export function facts(parts: string[]): string {
  return parts.map((p) => p.replace(/ /g, ' ')).join(' · ');
}

/** A disruption index value (0 to 10) as shown: one decimal. */
export const indexText = (v: number) => v.toFixed(1);

/** "mild", "moderate" or "severe" for a 0-1 strength. */
export function strengthWord(v: number): string {
  return v < 0.3 ? 'mild' : v < 0.7 ? 'moderate' : 'severe';
}

/** "3 days", "1 day and 2 quarter-days". */
export function lengthText(ticks: number): string {
  const d = Math.floor(ticks / 4);
  const q = ticks % 4;
  const days = d ? `${d} day${d > 1 ? 's' : ''}` : '';
  const quarters = q ? `${q} quarter-day${q > 1 ? 's' : ''}` : '';
  return [days, quarters].filter(Boolean).join(' and ') || '0 days';
}

/** "about 2 blocks" from a distance in tiles (a block is 5 tiles). */
export function blocksText(tiles: number): string {
  const b = Math.max(1, Math.round(tiles / 5));
  return `about ${b} block${b > 1 ? 's' : ''}`;
}

/** "about 1 min 40 s". */
export function durationText(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  const m = Math.floor(s / 60);
  return m ? `about ${m} min ${s % 60} s` : `about ${s} s`;
}

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/** "18 Nov, 14:02", or "Queued" for a run not started. */
export function madeText(iso: string | null): string {
  if (!iso) return 'Queued';
  const d = new Date(iso);
  return `${d.getDate()} ${MON[d.getMonth()]}, ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}
