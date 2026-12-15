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
import { api } from '@/lib/api'

import type { AboutResponse } from './types'

export async function getAboutContent(): Promise<AboutResponse> {
  // Pages can set a long browser max-age. Revalidate contact details on each
  // fetch while keeping the ETag available for 304 responses.
  const res = await api.get<AboutResponse>('/api/about', {
    headers: { 'Cache-Control': 'no-cache' },
  })
  return res.data
}
