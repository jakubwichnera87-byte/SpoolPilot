import type { Language } from "../types/domain";
import { en, type I18nKey } from "./en";
import { pl } from "./pl";

const DICTS: Record<Language, Record<I18nKey, string>> = { en, pl };

export function translate(lang: Language, key: I18nKey): string {
  const dict = DICTS[lang] || en;
  return dict[key] ?? en[key] ?? key;
}

export type { I18nKey };
