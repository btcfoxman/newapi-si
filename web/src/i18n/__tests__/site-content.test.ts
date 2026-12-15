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
import { readFileSync } from 'node:fs'

import { createInstance } from 'i18next'
import { expect, test, vi } from 'vitest'

import { localizeSiteContent, localizeSiteItems } from '../site-content'

test('starts in English regardless of browser locale and persists an explicit choice', async () => {
  localStorage.removeItem('i18nextLng')
  vi.spyOn(navigator, 'language', 'get').mockReturnValue('zh-CN')
  vi.spyOn(navigator, 'languages', 'get').mockReturnValue(['zh-CN'])
  try {
    const { default: app } = await import('../config')
    expect(app.language).toBe('en')
    await app.changeLanguage('zhTW')
    expect(document.documentElement.lang).toBe('zh-TW')
    expect(localStorage.getItem('i18nextLng')).toBe('zhTW')
    await app.changeLanguage('en')
    expect(document.documentElement.lang).toBe('en')
  } finally {
    vi.restoreAllMocks()
    localStorage.removeItem('i18nextLng')
  }
})

test('localizes public content and docs without modifying custom markup or cached status', async () => {
  const { resources } = await import('../config')
  const app = createInstance()
  await app.init({ resources, fallbackLng: 'en', nsSeparator: false })
  const source =
    '<a href="https://docs.iapi.si/en/quickstart">Quickstart guide</a>'
  const items = [{ id: 1, question: 'Why is my model list empty?' }]
  for (const [lang, path] of Object.entries({
    en: 'en',
    zhCN: 'cn',
    zhTW: 'zh-tw',
    fr: 'fr',
    ja: 'ja',
    ru: 'ru',
    vi: 'vi',
    invalid: 'en',
  })) {
    await app.changeLanguage(lang)
    const text = localizeSiteContent(source, app.t, lang)
    expect(text).toContain(`href="https://docs.iapi.si/${path}/quickstart"`)
    const rows = localizeSiteItems(items, app.t, lang)
    if (path !== 'en') {
      expect(text).not.toContain('Quickstart guide')
      expect(rows[0].question).not.toEqual(items[0].question)
    } else {
      expect(text).toBe(source)
    }
    expect(
      localizeSiteContent('<p>My custom announcement</p>', app.t, lang)
    ).toBe('<p>My custom announcement</p>')
    expect(
      localizeSiteContent('https://docs.iapi.si.example.org', app.t, lang)
    ).toBe('https://docs.iapi.si.example.org')
    expect(items[0].question).toBe('Why is my model list empty?')
  }
})

test('About localizes the FAQ and docs while keeping three support links', async () => {
  const { resources } = await import('../config')
  const app = createInstance()
  await app.init({ resources, fallbackLng: 'en', nsSeparator: false })
  const source = readFileSync('../deploy/site-settings/about.html', 'utf8')
  const snapshot = readFileSync('../deploy/site-settings/options.json', 'utf8')
  const settings = JSON.parse(snapshot)
  expect(settings.About).toBe(source)
  const parser = new DOMParser()
  const home = parser.parseFromString(settings.HomePageContent, 'text/html')
  expect(
    home.querySelector(
      'footer a[href="https://github.com/QuantumNous/new-api"]'
    )?.textContent
  ).toContain('new-api · QuantumNous')
  const english = parser.parseFromString(source, 'text/html')
  const faqText = 'details summary, details p'
  const originals = [...english.querySelectorAll(faqText)]
  expect(
    english.querySelectorAll('details:not([open]) > summary')
  ).toHaveLength(6)
  expect(english.querySelector('footer')).toBeNull()

  for (const [lang, locale] of Object.entries({
    en: '',
    zhCN: 'cn',
    zhTW: 'zh-tw',
    fr: 'fr',
    ja: 'ja',
    ru: 'ru',
    vi: 'vi',
    invalid: '',
  })) {
    await app.changeLanguage(lang)
    const html = localizeSiteContent(source, app.t, lang)
    const page = parser.parseFromString(html, 'text/html')
    const entries = [...page.querySelectorAll(faqText)]
    expect(entries).toHaveLength(12)
    entries.forEach((entry, i) => {
      const key = originals[i].textContent ?? ''
      expect(entry.textContent).toBe(app.t(key, { keySeparator: false }))
      if (locale) expect(entry.textContent).not.toBe(key)
    })
    const links = [...page.querySelectorAll('main a')]
    const docs = locale ? `/api-reference/${locale}/conventions` : ''
    expect(links.map((link) => link.getAttribute('href'))).toEqual([
      'mailto:support@iapi.si',
      'https://t.me/iapi_si',
      `https://docs.iapi.si${docs}`,
    ])
    expect(page.querySelector('h1')?.textContent).toBe(
      app.t('How can we help?')
    )
    expect(links.map((link) => link.textContent)).toEqual([
      app.t('Send an email'),
      app.t('Open Telegram'),
      app.t('Read the docs'),
    ])
    if (locale) expect(html).not.toContain('How can we help?')
    else expect(html).toBe(source)
  }
})
