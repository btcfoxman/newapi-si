/*
Copyright (C) 2023-2026 QuantumNous

This program is free software: you can redistribute it and/or modify
it under the terms of the GNU Affero General Public License as
published by the Free Software Foundation, either version 3 of the
License, or (at your option) any later version.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
GNU Affero General Public License for more details.

You should have received a copy of the GNU Affero General Public License
along with this program. If not, see <https://www.gnu.org/licenses/>.

For commercial licensing, please contact support@quantumnous.com
*/
import type { TFunction } from 'i18next'

import { normalizeInterfaceLanguage } from './languages'
import siteCopy from './site-copy.json'

const copy = new Set(siteCopy)
const docs = 'https://docs.iapi.si'

export function localizedDocsLink(url: string, language: string) {
  const code = normalizeInterfaceLanguage(language)
  if (code === 'en') return url
  const locale =
    ({ zhCN: 'cn', zhTW: 'zh-tw' } as Record<string, string>)[code] ?? code
  if (url === docs || url === `${docs}/`) {
    return `${docs}/api-reference/${locale}/conventions`
  }
  if (url === `${docs}/en/quickstart`) return `${docs}/${locale}/quickstart`
  return url
}

// Only translate the known public copy. Admin-provided URLs, code, markup and
// arbitrary text must never get interpreted as i18next keys.
export function localizeSiteContent(
  content: string,
  t: TFunction,
  language: string
): string {
  if (!content || normalizeInterfaceLanguage(language) === 'en') return content
  const html = content.includes('<')
  return content
    .split(/(<[^>]*>|\r?\n)/)
    .map((part) => {
      if (part.startsWith('<')) {
        return part
          .replace(
            'aria-label="Footer navigation"',
            () => `aria-label="${t('Footer navigation')}"`
          )
          .replaceAll(
            /href="(https:\/\/docs\.iapi\.si(?:\/en\/quickstart)?)"/g,
            (_, url: string) => `href="${localizedDocsLink(url, language)}"`
          )
      }
      const key = part.trim()
      if (!copy.has(key)) return part
      let value = t(key, { keySeparator: false })
      if (html) {
        value = value
          .replaceAll('&', '&amp;')
          .replaceAll('<', '&lt;')
          .replaceAll('>', '&gt;')
      }
      return part.replace(key, () => value)
    })
    .join('')
}

export function localizeSiteItems<T>(
  items: T[],
  t: TFunction,
  language: string
): T[] {
  if (normalizeInterfaceLanguage(language) === 'en') return items
  return items.map((item) => {
    if (!item || typeof item !== 'object') return item
    const row: Record<string, unknown> = Object.fromEntries(
      Object.entries(item)
    )
    for (const field of [
      'question',
      'answer',
      'route',
      'description',
      'content',
      'extra',
    ]) {
      const text = row[field]
      if (typeof text === 'string' && copy.has(text)) {
        row[field] = t(text, { keySeparator: false })
      }
    }
    if (typeof row.url === 'string') {
      row.url = localizedDocsLink(row.url, language)
    }
    return row as T
  })
}
