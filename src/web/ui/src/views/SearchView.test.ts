import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { createPinia } from 'pinia'
import SearchView from '@/views/SearchView.vue'

const { search, trending, searchAniList } = vi.hoisted(() => ({
  search: vi.fn(),
  trending: vi.fn(),
  searchAniList: vi.fn((..._args: any[]): Promise<any> => Promise.resolve({ results: [] })),
}))

vi.mock('@/api', () => ({
  authAPI: { searchUsers: vi.fn() },
  mediaAPI: { search, trending, searchAniList },
}))

async function mountView(initialQuery: Record<string, string> = {}) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [{ path: '/search', name: 'search', component: SearchView }],
  })
  await router.push({ path: '/search', query: initialQuery })
  await router.isReady()

  const wrapper = mount(SearchView, {
    global: {
      plugins: [router, createPinia()],
      stubs: {
        MediaCard: { template: '<div class="media-card" />' },
        UserList: true,
        PaginationControls: true,
      },
    },
  })
  await flushPromises()
  return { router, wrapper }
}

describe('SearchView', () => {
  beforeEach(() => {
    search.mockReset()
    trending.mockReset().mockResolvedValue({ results: [{ id: 1 }] })
  })

  it('keeps trending cards visible while drafting a search', async () => {
    const { wrapper } = await mountView()
    const input = wrapper.find('input')

    await input.setValue('batman')
    await flushPromises()

    expect(wrapper.text()).toContain('Trending Right Now')
    expect(wrapper.findAll('.media-card')).toHaveLength(2)
    expect(search).not.toHaveBeenCalled()
  })

  it('loads weekly trending by default and switches to today', async () => {
    const { wrapper } = await mountView()

    expect(trending).toHaveBeenCalledWith('movie', 'week')
    expect(trending).toHaveBeenCalledWith('tv', 'week')
    const today = wrapper.findAll('button').find((button) => button.text() === 'Today')
    expect(today?.attributes('aria-pressed')).toBe('false')

    trending.mockClear()
    await today?.trigger('click')
    await flushPromises()

    expect(trending).toHaveBeenCalledWith('movie', 'day')
    expect(trending).toHaveBeenCalledWith('tv', 'day')
    expect(today?.attributes('aria-pressed')).toBe('true')
  })

  it('disables the trending toggle while loading', async () => {
    const pending: ((value: unknown) => void)[] = []
    const { wrapper } = await mountView()
    trending.mockReset().mockImplementation(() => new Promise((resolve) => { pending.push(resolve) }))

    const buttons = () => wrapper.findAll('button').filter((button) => ['Today', 'This week'].includes(button.text()))
    await buttons()[0]?.trigger('click')

    expect(buttons().every((button) => button.attributes('disabled') !== undefined)).toBe(true)
    await buttons()[1]?.trigger('click')
    expect(trending).toHaveBeenCalledTimes(2)

    pending.forEach((resolve) => resolve({ results: [{ id: 1 }] }))
    await flushPromises()
    expect(buttons().every((button) => button.attributes('disabled') === undefined)).toBe(true)
  })

  it('shows an error state when trending fails to load', async () => {
    trending.mockReset().mockRejectedValue({ detail: 'boom' })
    const { wrapper } = await mountView()

    expect(wrapper.text()).toContain('Trending is unavailable right now.')
    expect(wrapper.findAll('.media-card')).toHaveLength(0)
  })

  it('searches only after submitting the draft query', async () => {
    const { wrapper, router } = await mountView()
    const input = wrapper.find('input')
    search.mockResolvedValue({ results: [], total_pages: 1, total_results: 0, page: 1 })

    await input.setValue('batman')
    expect(search).not.toHaveBeenCalled()

    await input.trigger('keydown.enter')
    await flushPromises()

    expect(search).toHaveBeenCalledWith('batman', 'multi', 1)
    expect(router.currentRoute.value.query.q).toBe('batman')
  })

  it('ignores an older search that finishes after a newer one', async () => {
    const row = (title: string) => ({ anilist_id: 3, media_type: 'anime', format: 'TV', title, subtitle: '', cover_url: '', year: 2004, count: 1, mean_score: null, user_status: null })
    let finishOld: (value: unknown) => void = () => {}
    searchAniList.mockReset()
    searchAniList.mockReturnValueOnce(new Promise((resolve) => { finishOld = resolve }))
    searchAniList.mockResolvedValueOnce({ results: [row('Newer')], page: 1, has_next: false })
    const { wrapper, router } = await mountView()

    await router.push({ query: { q: 'old', scope: 'anime' } })
    await flushPromises()
    await router.push({ query: { q: 'new', scope: 'anime' } })
    await flushPromises()
    finishOld({ results: [row('Older')], page: 1, has_next: false })
    await flushPromises()

    expect(wrapper.text()).toContain('Newer')
    expect(wrapper.text()).not.toContain('Older')
  })

  it.each(['anime', 'manga'] as const)('searches AniList in the %s scope', async (scope) => {
    searchAniList.mockReset().mockImplementation((_query: string, _type: string, page: number) => Promise.resolve({
      results: [{ anilist_id: 3, media_type: scope, format: 'MANGA', title: 'Monster', subtitle: '', cover_url: '', year: 2004, count: 74, mean_score: 90, user_status: null }],
      page,
      has_next: true,
    }))
    const { wrapper } = await mountView({ q: 'monster', scope })

    expect(searchAniList).toHaveBeenCalledWith('monster', scope, 1)
    expect(searchAniList).toHaveBeenCalledTimes(1)
    expect(search).not.toHaveBeenCalled()
    expect(wrapper.find(`a[href="/${scope}/3"]`).exists()).toBe(true)
    expect(wrapper.text()).toContain('Monster')
    expect(wrapper.text()).toContain(`2004 · 74 ${scope === 'anime' ? 'episodes' : 'chapters'}`)
    expect(wrapper.text()).toContain('9.0')

    await wrapper.find('button[aria-label="Go to next page"]').trigger('click')
    await flushPromises()
    expect(searchAniList).toHaveBeenLastCalledWith('monster', scope, 2)
  })

  it('shows the AniList error', async () => {
    searchAniList.mockReset().mockRejectedValue({ status: 503, detail: 'AniList is busy.' })

    const { wrapper } = await mountView({ q: 'monster', scope: 'anime' })

    expect(wrapper.get('[role="alert"]').text()).toBe('AniList is busy.')
  })

  it('shows anime and manga in the All scope and opens their own scope', async () => {
    searchAniList.mockReset().mockImplementation((_query: string, type: string) => Promise.resolve({
      results: [{ anilist_id: type === 'anime' ? 1 : 2, media_type: type, format: '', title: `The ${type}`, subtitle: '', cover_url: '' }],
      page: 1,
      has_next: false,
    }))
    search.mockResolvedValue({ results: [], total_pages: 1, total_results: 0, page: 1 })
    const { wrapper, router } = await mountView({ q: 'monster' })

    expect(wrapper.text()).toContain('The anime')
    expect(wrapper.text()).toContain('The manga')
    expect(wrapper.text()).not.toContain('No results')

    await wrapper.get('[data-testid="view-all-manga"]').trigger('click')
    await flushPromises()
    expect(router.currentRoute.value.query.scope).toBe('manga')
  })

  it('ignores the search in progress once the query is cleared', async () => {
    searchAniList.mockReset().mockResolvedValue({ results: [] })
    let finish: (value: unknown) => void = () => {}
    search.mockReturnValueOnce(new Promise((resolve) => { finish = resolve }))
    const { wrapper, router } = await mountView({ q: 'matrix' })

    await router.push({ query: {} })
    await flushPromises()
    finish({ results: [{ id: 1, media_type: 'movie' }], total_pages: 1, total_results: 1, page: 1 })
    await flushPromises()

    expect(wrapper.text()).toContain('Trending Right Now')
  })

  it('keeps the People hint', async () => {
    const { wrapper } = await mountView({ scope: 'people' })

    expect(wrapper.find('.card.text-muted').exists()).toBe(true)
  })

  it('leaves out a type AniList cannot answer for in the All scope', async () => {
    searchAniList.mockReset().mockRejectedValue({ status: 503 })
    search.mockResolvedValue({ results: [], total_pages: 1, total_results: 0, page: 1 })

    const { wrapper } = await mountView({ q: 'monster' })

    expect(wrapper.text()).toContain('No results for "monster"')
    expect(wrapper.find('[data-testid="view-all-anime"]').exists()).toBe(false)
  })

  it('returns to Discover when the submitted search is cleared', async () => {
    const { wrapper, router } = await mountView({ q: 'batman' })
    await flushPromises()

    await wrapper.find('button[aria-label="Clear search"]').trigger('click')
    await flushPromises()

    expect(router.currentRoute.value.query.q).toBeUndefined()
    expect(wrapper.text()).toContain('Discover')
    expect(wrapper.text()).toContain('Trending Right Now')
  })
})
