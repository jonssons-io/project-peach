import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import { WEEKDAY_LABELS, WEEKDAYS } from '@/features/settings/settings'
import type { NoSuitableOption, SlotRule } from './api'
import { weekdayIndex } from './dates'
import type { CandidateRule } from './slot-picker-api'

type Names = {
  ingredients?: Ingredient[]
  proteinFamilies?: ProteinFamily[]
}

const list = (names: string[]) =>
  new Intl.ListFormat('sv', {
    type: 'conjunction'
  }).format(names)

const lower = (name: string) => name.toLocaleLowerCase('sv')

/** "tisdagar" */
export function weekdayPlural(date: string): string {
  return `${lower(WEEKDAY_LABELS[WEEKDAYS[weekdayIndex(date)]])}ar`
}

/** A short line saying how a rule ruled recipes out on the day. */
export function slotRuleLabel(
  rule: SlotRule,
  date: string,
  { ingredients = [], proteinFamilies = [] }: Names = {}
): string {
  switch (rule.rule) {
    case 'limitedTime':
      return `Tidsgräns: max ${rule.maxMinutes} min`
    case 'weekdayTime':
      return `Max ${rule.maxMinutes} min på ${weekdayPlural(date)}`
    case 'special':
      return `Inget recept har taggen ${rule.tag}`
    case 'proteinGap': {
      const names = rule.ingredientIds.flatMap((id) => {
        const ingredient = ingredients.find((i) => i.id === id)
        return ingredient
          ? [
              lower(ingredient.name)
            ]
          : []
      })
      return names.length > 0
        ? `Samma protein nyligen: ${list(names)}`
        : 'Samma protein nyligen'
    }
    case 'proteinFamilyGap': {
      const names = rule.proteinFamilyIds.flatMap((id) => {
        const family = proteinFamilies.find((f) => f.id === id)
        return family
          ? [
              lower(family.name)
            ]
          : []
      })
      return names.length > 0
        ? `Samma proteinfamilj nyligen: ${list(names)}`
        : 'Samma proteinfamilj nyligen'
    }
    case 'recipeGap':
      return 'Samma recept nyligen'
  }
}

/** The lines explaining an empty day, one per rule. */
export function noSuitableOptionLines(
  flag: NoSuitableOption,
  date: string,
  names?: Names
): string[] {
  return flag.reasons.length > 0
    ? flag.reasons.map((rule) => slotRuleLabel(rule, date, names))
    : [
        'Receptbanken har inga huvudrätter'
      ]
}

/** A short line saying which rule a recipe would break on the day (#65). */
export function candidateRuleLabel(
  rule: CandidateRule,
  date: string,
  names?: Names
): string {
  switch (rule.rule) {
    case 'missingTag':
      return `Saknar taggen ${rule.tag}`
    case 'specialRecipe':
      return `Specialrecept (${list(rule.tags)})`
    default:
      return slotRuleLabel(rule, date, names)
  }
}
