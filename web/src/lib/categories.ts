import {
  Baby, Briefcase, Clapperboard, Drama, GraduationCap, HeartPulse, Laugh, type LucideIcon, Moon, Music2,
  Palette, PartyPopper, Rocket, Skull, Snowflake, Sparkles, Store, Trees, Trophy, Users, UtensilsCrossed,
} from "lucide-react";

export interface CatMeta { icon: LucideIcon; hue: string; gradient: string }

export const CATEGORY_META: Record<string, CatMeta> = {
  "Fandom & Cons": { icon: Rocket, hue: "text-fuchsia-700 dark:text-fuchsia-300", gradient: "from-fuchsia-500 to-cyan-500" },
  "Scenes & Subcultures": { icon: Skull, hue: "text-zinc-700 dark:text-zinc-300", gradient: "from-zinc-700 to-purple-800" },
  Music: { icon: Music2, hue: "text-violet-700 dark:text-violet-300", gradient: "from-violet-500 to-fuchsia-500" },
  Comedy: { icon: Laugh, hue: "text-amber-700 dark:text-amber-300", gradient: "from-amber-400 to-orange-500" },
  "Theatre & Dance": { icon: Drama, hue: "text-rose-700 dark:text-rose-300", gradient: "from-rose-500 to-pink-500" },
  "Arts & Exhibits": { icon: Palette, hue: "text-sky-700 dark:text-sky-300", gradient: "from-sky-500 to-indigo-500" },
  Film: { icon: Clapperboard, hue: "text-slate-700 dark:text-slate-300", gradient: "from-slate-600 to-slate-800" },
  "Food & Drink": { icon: UtensilsCrossed, hue: "text-orange-700 dark:text-orange-300", gradient: "from-orange-400 to-red-500" },
  Sports: { icon: Trophy, hue: "text-blue-700 dark:text-blue-300", gradient: "from-blue-600 to-cyan-500" },
  "Outdoors & Fitness": { icon: Trees, hue: "text-emerald-700 dark:text-emerald-300", gradient: "from-emerald-500 to-teal-500" },
  "Family & Kids": { icon: Baby, hue: "text-pink-700 dark:text-pink-300", gradient: "from-pink-400 to-rose-400" },
  "Learning & Talks": { icon: GraduationCap, hue: "text-indigo-700 dark:text-indigo-300", gradient: "from-indigo-500 to-blue-500" },
  Community: { icon: Users, hue: "text-teal-700 dark:text-teal-300", gradient: "from-teal-500 to-emerald-600" },
  "Markets & Festivals": { icon: Store, hue: "text-lime-700 dark:text-lime-300", gradient: "from-lime-500 to-green-600" },
  Nightlife: { icon: Moon, hue: "text-purple-700 dark:text-purple-300", gradient: "from-purple-700 to-indigo-900" },
  Holiday: { icon: Snowflake, hue: "text-red-700 dark:text-red-300", gradient: "from-red-500 to-emerald-600" },
  "Tech & Business": { icon: Briefcase, hue: "text-cyan-700 dark:text-cyan-300", gradient: "from-cyan-600 to-blue-700" },
  Wellness: { icon: HeartPulse, hue: "text-green-700 dark:text-green-300", gradient: "from-green-400 to-emerald-500" },
  Other: { icon: Sparkles, hue: "text-stone-700 dark:text-stone-300", gradient: "from-stone-400 to-stone-600" },
};

export const fallbackCat: CatMeta = { icon: PartyPopper, hue: "text-stone-600", gradient: "from-stone-400 to-stone-600" };

export function catMeta(name?: string): CatMeta {
  return (name && CATEGORY_META[name]) || fallbackCat;
}

export const CATEGORY_ORDER = Object.keys(CATEGORY_META).filter((c) => c !== "Other");
