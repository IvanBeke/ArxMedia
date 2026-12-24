import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import SearchBar from '@/components/SearchBar.vue'

const api = vi.hoisted(() => ({ search: vi.fn(), searchAniList: vi.fn() }))

vi.mock('@/api', () => ({ authAPI: {}, mediaAPI: api }))

const aniList = (type: string) => ({ anilist_id: type === 'anime' ? 1 : 2, media_type: type, format: '', title: `The ${type}`, subtitle: '', cover_url: '' })

async function typeQuery(scope: 'all' | 'anime') {
  const wrapper = mount(SearchBar, { props: { scope, enablePreview: true } })
  await wrapper.get('input').trigger('focus')
  await wrapper.get('input').setValue('monster')
  return wrapper
}

async function wait(milliseconds: number) {
  vi.advanceTimersByTime(milliseconds)
  await flushPromises()
}

describe('SearchBar preview', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    api.search.mockReset().mockResolvedValue({ results: [{ id: 3, media_type: 'movie', title: 'The movie' }] })
    api.searchAniList.mockReset().mockImplementation((_query: string, type: string) => Promise.resolve({ results: [aniList(type)] }))
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('shows movies first and adds anime and manga after a longer pause', async () => {
    const wrapper = await typeQuery('all')

    await wait(300)
    expect(wrapper.text()).toContain('The movie')
    expect(api.searchAniList).not.toHaveBeenCalled()

    await wait(400)
    expect(api.searchAniList.mock.calls.map((call) => call[1])).toEqual(['anime', 'manga'])
    expect(wrapper.text()).toContain('The anime')
    expect(wrapper.text()).toContain('The manga')
  })

  it('drops a pending AniList answer when the query is cleared', async () => {
    const wrapper = await typeQuery('all')
    await wait(300)

    await wrapper.get('button[aria-label="Clear search"]').trigger('click')
    await wait(400)

    expect(api.searchAniList).not.toHaveBeenCalled()
    expect(wrapper.text()).not.toContain('The anime')
  })

  it('does not ask AniList while the user keeps typing', async () => {
    const wrapper = await typeQuery('anime')

    await wait(600)
    await wrapper.get('input').setValue('monsters')
    await wait(600)
    expect(api.searchAniList).not.toHaveBeenCalled()

    await wait(100)
    expect(api.searchAniList).toHaveBeenCalledTimes(1)
    expect(api.searchAniList).toHaveBeenCalledWith('monsters', 'anime', 1)
  })
})
