import { computed } from 'vue'
import { useData } from 'vitepress'

export interface FixedLocaleItem {
  key: string
  text: string
  link: string
  lang?: string
  dir?: string
  isActive: boolean
}

function ensureStartingSlash(path: string): string {
  return path.startsWith('/') ? path : `/${path}`
}

function buildCorrespondingLink(
  localeBase: string,
  addPath: boolean,
  path: string,
  addExt: boolean
): string {
  if (!addPath || !path) {
    return localeBase
  }
  const normalizedPath = ensureStartingSlash(
    path
      .replace(/(^|\/)index\.md$/, '$1')
      .replace(/\.md$/, addExt ? '.html' : '')
  )
  return localeBase.replace(/\/$/, '') + normalizedPath
}

export function useFixedLangs() {
  const { site, localeIndex, page, theme, hash } = useData()

  const currentLang = computed(() => {
    const active = site.value.locales[localeIndex.value]
    return {
      label: active?.label || '',
      link: active?.link || (localeIndex.value === 'root' ? '/' : `/${localeIndex.value}/`),
    }
  })

  const locales = computed<FixedLocaleItem[]>(() => {
    const entries = Object.entries(site.value.locales || {})
    const subPath = page.value.isNotFound
      ? ''
      : page.value.relativePath.slice(currentLang.value.link.length - 1)
    const preservePath = theme.value.i18nRouting !== false
    const addExt = !site.value.cleanUrls

    return entries
      .filter(([, value]) => Boolean(value?.label))
      .map(([key, value]) => {
        const localeBase = value.link || (key === 'root' ? '/' : `/${key}/`)
        return {
          key,
          text: value.label!,
          link:
            buildCorrespondingLink(localeBase, preservePath, subPath, addExt) +
            (page.value.isNotFound ? '' : hash.value),
          lang: value.lang,
          dir: value.dir,
          isActive: key === localeIndex.value,
        }
      })
  })

  return { locales, currentLang }
}
