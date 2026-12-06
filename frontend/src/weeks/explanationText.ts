/** An option's explanation in Hebrew. The server decides what is worth saying, from the
 * option's measures alone; this only words it. No model writes any of it.
 */
import type { components } from "../api/schema";

type Fact = components["schemas"]["FactOut"];

const positions = (n: number) => (n === 1 ? "עמדה אחת" : `${n} עמדות`);

const SENTENCE: Record<Fact["kind"], (fact: Fact) => string> = {
  all_filled: ({ total }) =>
    total === 1 ? "העמדה הפנויה מאוישת." : `כל ${total} העמדות הפנויות מאוישות.`,
  missing: ({ count, total }) =>
    count === 1 ? `עמדה אחת מתוך ${total} נשארת חסרה.` : `${count} מתוך ${total} עמדות נשארות חסרות.`,
  missing_could_ask: ({ count }) =>
    `ב${positions(count)} מהחסרות יש מי שפנוי ומתאים אבל כבר הגיע לכמות שביקש, ואפשר לשאול.`,
  out_of_time: ({ count }) => `ל${positions(count)} החישוב לא הגיע בזמן שהוקצב.`,
  all_at_contract: () => "אף אחד לא מתחת לחוזה.",
  below_contract: ({ count }) =>
    count === 1 ? "אדם אחד מתחת לחוזה." : `${count} אנשים מתחת לחוזה.`,
  all_priorities_met: ({ total }) =>
    total === 1 ? "העדיפות השבועית מתקיימת." : `כל ${total} העדיפויות השבועיות מתקיימות.`,
  priorities_met: ({ count, total }) => `מתקיימות ${count} מתוך ${total} עדיפויות שבועיות.`,
  missing_drivers: ({ count }) =>
    count === 1 ? "חסר נהג אחד לרכבים." : `חסרים ${count} נהגים לרכבים.`,
  preferred_days: ({ count }) =>
    count === 1 ? "שיבוץ אחד ביום מועדף." : `${count} שיבוצים בימים מועדפים.`,
  fewest_missing: () => "יש בה פחות עמדות חסרות מבאחרות.",
  fewest_below_contract: () => "יש בה פחות אנשים מתחת לחוזה מבאחרות.",
  most_priorities: () => "מתקיימות בה יותר עדיפויות מבאחרות.",
  fewest_missing_drivers: () => "חסרים בה פחות נהגים מבאחרות.",
  most_preferred_days: () => "יש בה יותר שיבוצים בימים מועדפים מבאחרות.",
  same_measures: () => "כל המדדים זהים לאפשרויות האחרות; ההבדל רק במי משובץ איפה.",
  differs_from_first: ({ count }) =>
    count === 1
      ? "שיבוץ אחד שונה מאפשרות 1."
      : `${count} שיבוצים שונים מאפשרות 1.`,
};

export function explanationText(facts: Fact[]): string {
  return facts.map((fact) => SENTENCE[fact.kind](fact)).join(" ");
}
