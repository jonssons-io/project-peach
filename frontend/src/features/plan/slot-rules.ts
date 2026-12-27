import type { NoCookingRule, NoCookingSide } from '@/api/generated/types.gen'
import type { Ingredient, ProteinFamily } from '@/features/ingredients/api'
import type { Recipe } from '@/features/recipes/api'
import { WEEKDAYS } from '@/features/settings/settings'
import { t } from '@/lib/i18n'
import type { NoSuitableOption, SlotRule } from './api'
import { weekdayIndex } from './dates'
import type { CandidateRule } from './days-api'

type Names = {
  ingredients?: Ingredient[]
  proteinFamilies?: ProteinFamily[]
  /**
   * The recipe bank as it is now, to tell why a day had no candidates.
   * Without it, the neutral text is used.
   */
  recipes?: Recipe[]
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

/**
 * What a day without cooking makes that needs cooking (#342), a line each: its
 * main, then its sides. Empty on an empty day.
 */
export function needsCookingLines(
  rule: NoCookingRule,
  recipes: Recipe[] = []
): {
  /** The side, as the rule has it, or none for the main. */
  side?: NoCookingSide
  text: string
}[] {
  return [
    ...(rule.mainCookingMinutes === null
      ? []
      : [
          {
            text: t('plan.slotRules.mainNeedsCooking', {
              minutes: rule.mainCookingMinutes
            })
          }
        ]),
    ...rule.sides.map((side) => ({
      side,
      text: t('plan.slotRules.sideNeedsCooking', {
        side:
          recipes.find((r) => r.id === side.recipeId)?.name ??
          t('planWeeks.unknownSide'),
        minutes: side.cookingMinutes
      })
    }))
  ]
}

/** A short line saying how a rule ruled recipes out on the day. */
export function slotRuleLabel(
  rule: SlotRule,
  date: string,
  { ingredients = [], proteinFamilies = [], recipes = [] }: Names = {}
): string {
  // A side takes too long: one cooked with the main (#362), or one that a
  // leftovers or freezer day makes itself (#341).
  if ('side' in rule && rule.side) {
    const { recipeId, cookingMinutes } = rule.side
    return t('plan.slotRules.sideTime', {
      side:
        recipes.find((r) => r.id === recipeId)?.name ??
        t('planWeeks.unknownSide'),
      minutes: cookingMinutes,
      max: rule.maxMinutes
    })
  }
  switch (rule.rule) {
    case 'noCooking': {
      const lines = needsCookingLines(rule, recipes)
      return lines.length > 0
        ? list(lines.map((line) => line.text))
        : t('plan.slotRules.noCooking')
    }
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

/**
 * The lines explaining an empty day, one per rule. With no rule, the day
 * had no candidates at all: the recipe bank has no main recipes, or (on an
 * ordinary day) only ones with a special tag. Only the first is named, and
 * only when the bank has no mains now (#206).
 */
export function noSuitableOptionLines(
  flag: NoSuitableOption,
  date: string,
  names?: Names
): string[] {
  return flag.reasons.length > 0
    ? flag.reasons.map((rule) => slotRuleLabel(rule, date, names))
    : [
        names?.recipes?.every((recipe) => recipe.isSide)
          ? t('plan.slotRules.noMainRecipes')
          : t('plan.slotRules.noCandidates')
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
