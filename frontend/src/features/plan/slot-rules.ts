import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import { WEEKDAYS } from '@/features/settings/settings'
import { t } from '@/lib/i18n'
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
  return t(`plan.slotRules.weekdayPlural.${WEEKDAYS[weekdayIndex(date)]}`)
}

/** A short line saying how a rule ruled recipes out on the day. */
export function slotRuleLabel(
  rule: SlotRule,
  date: string,
  { ingredients = [], proteinFamilies = [] }: Names = {}
): string {
  switch (rule.rule) {
    case 'limitedTime':
      return t('plan.slotRules.limitedTime', {
        minutes: rule.maxMinutes
      })
    case 'weekdayTime':
      return t('plan.slotRules.weekdayTime', {
        minutes: rule.maxMinutes,
        weekdays: weekdayPlural(date)
      })
    case 'special':
      return t('plan.slotRules.special', {
        tag: rule.tag
      })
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
        ? t('plan.slotRules.proteinGapNamed', {
            names: list(names)
          })
        : t('plan.slotRules.proteinGap')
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
        ? t('plan.slotRules.proteinFamilyGapNamed', {
            names: list(names)
          })
        : t('plan.slotRules.proteinFamilyGap')
    }
    case 'recipeGap':
      return t('plan.slotRules.recipeGap')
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
        t('plan.slotRules.noMainRecipes')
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
      return t('plan.slotRules.missingTag', {
        tag: rule.tag
      })
    case 'specialRecipe':
      return t('plan.slotRules.specialRecipe', {
        tags: list(rule.tags)
      })
    default:
      return slotRuleLabel(rule, date, names)
  }
}
